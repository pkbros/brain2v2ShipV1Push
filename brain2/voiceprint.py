"""Standalone offline registered-voice evidence. No wearer decisions or network.

Session-local speaker pooling is a hypothesis: diarization clusters can contain
multiple real people. Duration eligibility is NOT calibrated verification quality.
"""
import importlib.util
import math
import os
from pathlib import Path
import wave
from .artifacts import read, stage, sha_file
from .config import ROOT, runtime, get


def backend_inventory():
    packages = {}
    for name in ('resemblyzer', 'speechbrain', 'pyannote.audio', 'wespeaker', 'torchaudio'):
        try:
            packages[name] = importlib.util.find_spec(name) is not None
        except (ModuleNotFoundError, ValueError):
            packages[name] = False
    cached = {name: str(Path('D:/HuggingFace_models/hub') / name) for name in (
        'models--pyannote--wespeaker-voxceleb-resnet34-LM', 'models--speechbrain--spkrec-ecapa-voxceleb')
        if (Path('D:/HuggingFace_models/hub') / name).exists()}
    return {'packages': packages, 'cached_directories': cached,
            'selected': 'resemblyzer', 'stronger_backends': 'Not runnable without missing backend packages; no installation/download attempted.'}


def union(intervals):
    result = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


def voiced_intervals(spans, probabilities, threshold=.40):
    result = []
    for span in spans:
        for j in range(max(0, math.floor(span['start_ms'] / 32)), min(len(probabilities), math.ceil(span['end_ms'] / 32))):
            if probabilities[j] >= threshold:
                result.append((max(span['start_ms'], j * 32), min(span['end_ms'], (j + 1) * 32)))
    return union(result)


def read_channels(source):
    import numpy as np
    from scipy.signal import resample_poly
    with wave.open(str(source), 'rb') as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (48000, 2, 2):
            raise ValueError('Voiceprint source must be original 48 kHz stereo PCM16')
        x = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2).astype(np.float32) / 32768
    return {name: resample_poly(x[:, i], 1, 3) for i, name in enumerate(('front', 'top'))}


def extract(audio, intervals):
    import numpy as np
    chunks = [audio[round(start * 16):round(end * 16)] for start, end in intervals]
    return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.float32)


class LocalEncoder:
    def __init__(self):
        # Process-local controls only. Explicit local weights; no hub loader.
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        os.environ['TORCH_HOME'] = str(runtime() / 'modelcache/torch')
        os.environ['HF_HOME'] = str(runtime() / 'modelcache/huggingface')
        import torch
        import resemblyzer
        torch.set_num_threads(2)
        torch.manual_seed(0)
        torch.use_deterministic_algorithms(True)
        path = Path(resemblyzer.__file__).parent / 'pretrained.pt'
        if not path.exists():
            raise ValueError('Installed Resemblyzer local checkpoint is missing; no download fallback')
        self.model = resemblyzer.VoiceEncoder(device='cpu', verbose=False, weights_fpath=path)
        self.model.eval()
        self.path = path

    def embed(self, audio):
        import numpy as np
        v = np.asarray(self.model.embed_utterance(audio), dtype=float)
        if not np.isfinite(v).all() or np.linalg.norm(v) < 1e-9:
            raise ValueError('Non-finite/zero voice embedding; cannot manufacture identity evidence')
        return v / np.linalg.norm(v)


def run(import_path, transcript_path, speech_path, gallery_path, encoder=None):
    # Set compiled/audio-library caches before importing the embedding backend.
    os.environ['NUMBA_CACHE_DIR'] = str(runtime() / 'modelcache/numba')
    os.environ['LIBROSA_CACHE_DIR'] = str(runtime() / 'modelcache/librosa')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    import numpy as np
    import importlib.metadata
    imported, transcript, speech = [read(p) for p in (import_path, transcript_path, speech_path)]
    rec = imported['data']
    if any(p['data']['recording_id'] != rec['recording_id'] for p in (transcript, speech)):
        raise ValueError('Voiceprint source/transcript/VAD recording mismatch')
    if speech['data']['window_ms'] != 32:
        raise ValueError('Need source-time 32 ms VAD')
    from .audio import require_source
    require_source(rec)
    gallery_path = Path(gallery_path).resolve(strict=True)
    with np.load(gallery_path, allow_pickle=False) as archive:
        reference = np.asarray(archive['centroid'], dtype=float)
        source_names = sorted(set(str(s) for s in archive['srcs'])) if 'srcs' in archive else []
    if reference.shape != (256,) or not np.isfinite(reference).all() or np.linalg.norm(reference) < 1e-9:
        raise ValueError('Need a nonzero 256-dim Resemblyzer gallery; ECAPA galleries are incompatible')
    reference /= np.linalg.norm(reference)
    enrollment_hashes = {name: sha_file(gallery_path.parent / name) for name in source_names if (gallery_path.parent / name).exists()}
    if rec['sha256'] in enrollment_hashes.values():
        raise ValueError('Enrollment and evaluation source overlap')
    settings = {'vad_threshold': get('VOICE_VAD_THRESHOLD', .40, float),
                'turn_min_s': get('VOICE_TURN_MIN_S', 2., float),
                'cluster_min_s': get('VOICE_CLUSTER_MIN_S', 2.5, float)}
    if not 0 <= settings['vad_threshold'] <= 1 or min(settings['turn_min_s'], settings['cluster_min_s']) <= 0:
        raise ValueError('Invalid voiceprint duration/VAD settings')
    # Inspect checkpoint without loading the network on a completed-stage replay.
    import resemblyzer
    checkpoint = Path(resemblyzer.__file__).parent / 'pretrained.pt'
    key = {'import': imported['id'], 'transcript': transcript['id'], 'speech': speech['id'],
           'gallery_sha256': sha_file(gallery_path), 'checkpoint_sha256': sha_file(checkpoint),
           'package_version': importlib.metadata.version('Resemblyzer'), 'settings': settings,
           'enrollment_hashes': enrollment_hashes}

    def build():
        enc = encoder or LocalEncoder()
        audio = read_channels(rec['source'])
        probs = speech['data']['probabilities']
        turns, clusters = {}, {}
        for s in transcript['data']['segments']:
            intervals = [] if s['audibility'] == 'noise' else voiced_intervals(s['source_spans'], probs, settings['vad_threshold'])
            turns[s['id']] = {'speaker_raw': s['speaker_raw'], 'voiced_intervals_ms': intervals}
            if s['audibility'] != 'noise':
                clusters.setdefault(s['speaker_raw'], []).extend(intervals)

        def similarities(intervals, minimum):
            channels = {}
            for channel, a in audio.items():
                samples = extract(a, intervals)
                duration = len(samples) / 16000
                eligible = duration >= minimum
                channels[channel] = {'voiced_s': duration, 'duration_eligible': eligible,
                    'similarity': float(enc.embed(samples) @ reference) if eligible else None}
            return channels

        for turn in turns.values():
            turn['channels'] = similarities(turn['voiced_intervals_ms'], settings['turn_min_s'])
        pooled = {speaker: {'voiced_intervals_ms': union(intervals),
                            'channels': similarities(union(intervals), settings['cluster_min_s'])}
                  for speaker, intervals in clusters.items()}
        return {'recording_id': rec['recording_id'], 'session_id': transcript['data']['session_id'],
                'backend': 'resemblyzer', 'registration': {'gallery_path': str(gallery_path),
                'gallery_sha256': key['gallery_sha256'], 'checkpoint_sha256': key['checkpoint_sha256'],
                'enrollment_sources': source_names, 'enrollment_source_hashes': enrollment_hashes},
                'turns': turns, 'clusters': pooled, 'primary_channel': 'front',
                'limitations': ['Duration eligibility is not calibrated speaker verification.',
                    'Speaker clusters are session-local and may merge different real people.',
                    'No loudness gating or extra WebRTC trimming/normalization; existing raw-wave gallery protocol retained.',
                    'Top channel is a separate diagnostic, never selected by whichever score is higher.']}

    return stage('voiceprint.evidence', key, build)
