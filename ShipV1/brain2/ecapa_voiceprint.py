"""ECAPA cluster evidence with per-interval gain normalization and explicit scope.

Resolver requests only eligible clusters. A separate all-cluster diagnostic may
be run for the research comparison; those extra scores do not change locked labels.
"""
import numpy as np
from . import ecapa, voiceprint
from .artifacts import read, stage, sha_file


def run(import_path, transcript_path, speech_path, gallery_path, selected_speakers=None, encoder=None):
    imported, transcript, speech = [read(p) for p in (import_path, transcript_path, speech_path)]
    rec = imported['data']
    if any(o['data']['recording_id'] != rec['recording_id'] for o in (transcript, speech)):
        raise ValueError('ECAPA artifact recording mismatch')
    if speech['data']['window_ms'] != 32:
        raise ValueError('ECAPA voice selection needs 32 ms source VAD')
    from .audio import require_source
    require_source(rec)
    with np.load(gallery_path, allow_pickle=False) as g:
        reference = np.asarray(g['centroid'], dtype=float)
    if reference.shape != (192,) or not np.isfinite(reference).all() or np.linalg.norm(reference) < 1e-9:
        raise ValueError('ECAPA requires a valid 192-dim registration')
    reference /= np.linalg.norm(reference)
    selection = sorted(set(selected_speakers)) if selected_speakers is not None else None

    def build():
        probs = speech['data']['probabilities']
        pooled = {}
        for s in transcript['data']['segments']:
            speaker = s['speaker_raw']
            if s['audibility'] == 'noise' or (selection is not None and speaker not in selection):
                continue
            pooled.setdefault(speaker, []).extend(voiceprint.voiced_intervals(s['source_spans'], probs, .40))
        channels = voiceprint.read_channels(rec['source']) if pooled else {}
        enc = encoder
        result = {}
        for speaker, intervals in pooled.items():
            intervals = voiceprint.union(intervals)
            scores = {}
            for name, audio in channels.items():
                x = ecapa.extract_normalized(audio, intervals)
                seconds = len(x) / 16000
                eligible = seconds >= 2.5 and np.any(x)
                if eligible:
                    enc = enc or ecapa.Encoder()
                scores[name] = {'voiced_s': seconds, 'duration_eligible': bool(eligible),
                                'similarity': float(enc.embed(x) @ reference) if eligible else None}
            result[speaker] = {'voiced_intervals_ms': intervals, 'channels': scores}
        return {'recording_id': rec['recording_id'], 'session_id': transcript['data']['session_id'],
                'clusters': result, 'scope': 'diagnostic-all-clusters' if selection is None else 'resolver-requested-clusters-only',
                'selected_speakers': selection, 'backend': 'ecapa-pure-torch',
                'primary_channel': 'top', 'gallery_sha256': sha_file(gallery_path),
                'limitations': 'No calibrated identity probability; gain normalization does not remove interference or recover clipping.'}

    return stage('ecapa_voiceprint.clusters', {'import': imported['id'], 'transcript': transcript['id'],
        'speech': speech['id'], 'gallery': sha_file(gallery_path), 'selection': selection,
        'encoder_code': sha_file(ecapa.__file__), 'selection_code': sha_file(voiceprint.__file__),
        'vad_min': .40, 'min_seconds': 2.5, 'normalization': 'per interval >160 samples then whole-wave RMS; no amplitude gate'}, build)
