"""Versioned, local-only ECAPA registration from four fixed enrollment sources."""
import io
from pathlib import Path
import wave
import numpy as np
from .artifacts import read, write, stage, sha_file
from .config import ROOT, runtime
from .ecapa import Encoder, CHECKPOINT

NAMES = ('ENROLL_hindi_3398.wav', 'REC_0001_2749.wav', 'REC_0002_3173.wav', 'REC_0003_469205.wav')


def waveform(path):
    with wave.open(str(path), 'rb') as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise ValueError('Enrollment must be 16 kHz mono PCM16')
        return np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').astype(np.float32) / 32768


def selected_windows(audio, mask):
    for off in range(0, len(audio) - 48000 + 1, 24000):
        if mask is not None and not any(s['start_s'] <= off / 16000 < s['end_s'] for s in mask):
            continue
        x = audio[off:off + 48000]
        if np.any(x):  # Exact digital-zero validity, not a loudness threshold.
            yield off, x


def _existing_gallery():
    """Return the registered gallery if it still matches this frontend/checkpoint.

    The Docker/Cloud Run image ships the gallery .npz/.json plus the staged
    artifact but not the enrollment corpus under ROOT.parent/corpus, so the
    content hashes in build() below could not even be computed there. When the
    recorded frontend_code/checkpoint SHAs match the current code and files,
    the existing registration is by definition the stage-cache result; reuse it
    without touching the corpus. Any mismatch falls through to the full build.
    """
    import brain2.ecapa as implementation
    path = runtime() / 'models/ecapa_owner_gallery.npz'
    meta = path.with_suffix('.json')
    if not (path.exists() and meta.exists()) or not Path(CHECKPOINT).exists():
        return None
    try:
        meta_data = read(meta)
        inputs = meta_data.get('inputs') or {}
        if inputs.get('frontend_code') != sha_file(implementation.__file__):
            return None
        if inputs.get('checkpoint') != sha_file(CHECKPOINT):
            return None
        candidates = []
        if meta_data.get('artifact_id'):
            candidates.append(runtime() / 'artifacts' / 'ecapa_enrollment.gallery' / f"{meta_data['artifact_id']}.json")
        if meta_data.get('artifact'):
            candidates.append(Path(meta_data['artifact']))
        for candidate in candidates:
            if candidate.exists():
                return path, candidate
    except Exception:
        return None
    return None


def build(encoder=None):
    existing = _existing_gallery()
    if existing is not None:
        return existing
    import brain2.ecapa as implementation
    source = ROOT.parent / 'corpus'
    if not source.exists():
        source = ROOT.parent.parent / 'corpus'
    legacy = source / 'gallery_ecapa2.npz'
    inputs = {'sources': {n: sha_file(source / n) for n in NAMES},
              'masks': {n: sha_file((source / n).with_suffix('.silero.json'))
                        if (source / n).with_suffix('.silero.json').exists() else None for n in NAMES},
              'checkpoint': sha_file(CHECKPOINT), 'frontend_code': sha_file(implementation.__file__),
              'legacy_gallery': sha_file(legacy), 'window_s': 3., 'hop_s': 1.5,
              'mask_rule': '3s window start inside supplied mask interval; no new energy gate'}

    def fit_registration():
        enc = encoder or Encoder()
        embeds, names, offsets, notes, counts = [], [], [], {}, {}
        for name in NAMES:
            a = waveform(source / name)
            mp = (source / name).with_suffix('.silero.json')
            mask_data = read(mp) if mp.exists() else None
            mask = mask_data['segments'] if mask_data else None
            notes[name] = {'mask_present': bool(mask_data),
                           'historical_mask_energy_floor': mask_data.get('energy_floor') if mask_data else None}
            count = 0
            for off, x in selected_windows(a, mask):
                embeds.append(enc.embed(x).tolist())
                names.append(name)
                offsets.append(off / 16000)
                count += 1
            counts[name] = count
            print('ECAPA registration:', name, count, 'windows', flush=True)
        matrix = np.array(embeds)
        centroid = matrix.mean(axis=0)
        centroid /= np.linalg.norm(centroid)
        old = np.load(legacy, allow_pickle=False)
        old_centroid = np.array(old['centroid'], dtype=float)
        old_centroid /= np.linalg.norm(old_centroid)
        three = matrix[np.array(names) != NAMES[0]].mean(axis=0)
        three /= np.linalg.norm(three)
        # An independently cached embedding at the first legacy enrollment window.
        first_name = str(old['srcs'][0])
        first_audio = waveform(source / first_name)
        first_mask = read((source / first_name).with_suffix('.silero.json'))['segments']
        # Historical gallery used RMS>=.005 as well; only reproduce that for this
        # parity probe, not for the new registration or any inference gating.
        off, probe = next((off, x) for off, x in selected_windows(first_audio, first_mask)
                          if np.sqrt(np.mean(x ** 2)) >= .005)
        ref = np.asarray(old['embs'][0], dtype=float)
        ref /= np.linalg.norm(ref)
        v = enc.embed(probe)
        low, high = enc.embed(probe * .1), enc.embed(probe * 5.)
        return {'centroid': centroid.tolist(), 'embs': embeds, 'srcs': names, 'offset_s': offsets,
                'window_counts': counts, 'mask_notes': notes, 'model': enc.metadata,
                'controls': {'legacy_three_source_centroid_cosine': float(three @ old_centroid),
                    'new_four_source_centroid_cosine_to_old': float(centroid @ old_centroid),
                    'first_cached_embedding_cosine': float(v @ ref), 'first_probe_source': first_name,
                    'first_probe_offset_s': off / 16000, 'scale_0p1_max_abs': float(np.max(abs(v - low))),
                    'scale_5_max_abs': float(np.max(abs(v - high)))},
                'limitations': 'New backend/frontend/normalization/enrollment changes are confounded; not proof of amplitude as sole old failure cause.'}

    artifact = stage('ecapa_enrollment.gallery', inputs, fit_registration)
    data = read(artifact)['data']
    path = runtime() / 'models/ecapa_owner_gallery.npz'
    meta = path.with_suffix('.json')
    # Refuse to replace a previous registration under this convenient alias.
    write(meta, {'artifact': str(artifact), 'artifact_id': read(artifact)['id'], 'inputs': inputs,
                 'controls': data['controls'], 'window_counts': data['window_counts']})
    if path.exists():
        with np.load(path, allow_pickle=False) as f:
            if not np.array_equal(f['centroid'], np.array(data['centroid'])):
                raise ValueError('Refusing to overwrite different ECAPA registration')
    else:
        buffer = io.BytesIO()
        np.savez(buffer, centroid=np.array(data['centroid']), embs=np.array(data['embs']),
                 srcs=np.array(data['srcs']), backend=np.array(['ecapa-pure-torch']))
        with path.open('xb') as f:
            f.write(buffer.getvalue())
    return path, artifact


def build_subject(subject, encoder=None):
    """Registration for one research participant, from their own enrollment recording.

    Same window policy as build(), but one participant instead of the account owner.
    This is what a research recording must be compared against: comparing a participant
    to the account owner would mark every one of their clusters `other`.
    """
    from .research import enroll_wav
    import brain2.ecapa as implementation
    wav = enroll_wav(subject)
    if wav is None:
        raise ValueError(f'Research subject {subject} has no enrollment recording; '
                         'refusing to compare them against the account owner')
    inputs = {'subject': subject, 'source': sha_file(wav), 'checkpoint': sha_file(CHECKPOINT),
              'frontend_code': sha_file(implementation.__file__), 'window_s': 3., 'hop_s': 1.5,
              'mask_rule': 'none: enrollment is one close-talk sentence, no VAD mask supplied'}

    def fit_registration():
        enc = encoder or Encoder()
        audio = waveform(wav)
        embeds, offsets = [], []
        for off, x in selected_windows(audio, None):
            embeds.append(enc.embed(x).tolist())
            offsets.append(off / 16000)
        if not embeds:
            raise ValueError(f'Enrollment for {subject} is shorter than one 3 s window')
        matrix = np.array(embeds)
        centroid = matrix.mean(axis=0)
        centroid /= np.linalg.norm(centroid)
        return {'subject': subject, 'centroid': centroid.tolist(), 'embs': embeds,
                'srcs': [wav.name] * len(embeds), 'offset_s': offsets,
                'window_counts': {wav.name: len(embeds)}, 'model': enc.metadata,
                'limitations': 'One close-talk enrollment sentence. Closed set of one: no stranger rejection, '
                                'and no calibrated probability.'}

    artifact = stage('ecapa_enrollment.subject_gallery', inputs, fit_registration)
    data = read(artifact)['data']
    path = runtime() / 'models' / 'ecapa_subjects' / f'{subject}-{inputs["source"][:12]}.npz'
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with np.load(path, allow_pickle=False) as f:
            if not np.array_equal(f['centroid'], np.array(data['centroid'])):
                raise ValueError('Refusing to overwrite a different ECAPA subject registration')
    else:
        buffer = io.BytesIO()
        np.savez(buffer, centroid=np.array(data['centroid']), embs=np.array(data['embs']),
                 srcs=np.array(data['srcs']), backend=np.array(['ecapa-pure-torch']))
        with path.open('xb') as f:
            f.write(buffer.getvalue())
    return path, artifact
