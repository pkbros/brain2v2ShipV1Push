"""Read-only import and bounded-memory WAV utilities."""
import wave
from pathlib import Path
from .artifacts import sha_file, stage


def import_recording(source, wall_start_ms=None):
    source = Path(source).resolve(strict=True)
    with wave.open(str(source), 'rb') as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (48000, 2, 2):
            raise ValueError('Need 48 kHz stereo PCM16 (front left, top right)')
        frames = w.getnframes()
        actual = 0
        while block := w.readframes(48000):
            actual += len(block) // 4
        if actual != frames or frames == 0:
            raise ValueError('Empty/truncated WAV: repair a COPY explicitly before import')
    csv = source.with_suffix('.csv')
    health = validate_telemetry(csv, frames) if csv.exists() else {'status': 'missing'}
    inputs = {'source': str(source), 'sha256': sha_file(source),
              'telemetry_sha256': sha_file(csv) if csv.exists() else None}
    if wall_start_ms is not None:
        inputs['wall_start_ms'] = int(wall_start_ms)
    time_source = 'phone_clock' if wall_start_ms is not None else 'unknown'
    return stage('audio.import', inputs, lambda: {
        'recording_id': inputs['sha256'][:20], 'source': str(source),
        'sha256': inputs['sha256'], 'samples': frames, 'duration_ms': frames / 48,
        'sample_rate': 48000, 'channels': ['front', 'top'],
        'wall_start_ms': inputs.get('wall_start_ms'), 'time_source': time_source, 'telemetry': health})


def extract_spans_wav(source, spans):
    """Slice exact source spans from a 48 kHz stereo WAV into a standalone WAV in memory."""
    source = Path(source).resolve(strict=True)
    import io
    out = io.BytesIO()
    with wave.open(str(source), 'rb') as w:
        params = w.getparams()
        framerate = w.getframerate()
        frames_bytes = bytearray()
        for span in spans:
            start_f = max(0, int(round(span['start_ms'] * framerate / 1000.0)))
            end_f = min(w.getnframes(), int(round(span['end_ms'] * framerate / 1000.0)))
            if end_f > start_f:
                w.setpos(start_f)
                frames_bytes.extend(w.readframes(end_f - start_f))
        with wave.open(out, 'wb') as out_w:
            out_w.setparams((params.nchannels, params.sampwidth, params.framerate, 0, 'NONE', 'not compressed'))
            out_w.writeframes(frames_bytes)
    return out.getvalue()


def validate_telemetry(path, samples):
    ends, active = [], []
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        if line.startswith('F,'):
            c = line.split(',')
            if len(c) < 12:
                raise ValueError('Telemetry lacks a_ms/drop; cannot prove alignment')
            if int(c[11]) != 0:
                raise ValueError('Dropped audio reported by firmware; do not silently align')
            ends.append(int(c[10]))
            active.append(int(c[9]) == 1)
    expected = [50 * (i + 1) for i in range(samples // 2400)]
    partial_tail = bool(samples % 2400 and ends == expected + [50 * (len(expected) + 1)])
    if ends != expected and not partial_tail:
        raise ValueError('Telemetry audio-time/count mismatch; manual alignment required')
    return {'status': 'validated_partial_tail' if partial_tail else 'validated',
            'frame_count': len(ends), 'drop': 0,
            'partial_tail_ms': samples % 2400 / 48}


def stereo_blocks(source, frames=2400 * 256):
    import numpy as np
    with wave.open(str(source), 'rb') as w:
        while raw := w.readframes(frames):
            yield np.frombuffer(raw, dtype='<i2').reshape(-1, 2).astype(np.float64) / 32768


def require_source(recording):
    if sha_file(recording['source']) != recording['sha256']:
        raise ValueError('Original source changed after import; import the new revision explicitly')


def features(source):
    import numpy as np
    from .argon import extract_features
    parts = []
    for block in stereo_blocks(source):
        if len(block) >= 2400:
            parts.append(extract_features(block))
    if not parts:
        raise ValueError('Audio shorter than one detector frame (50 ms)')
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def read_front(source, start_ms=0, end_ms=None):
    import numpy as np
    from scipy.signal import resample_poly
    with wave.open(str(source), 'rb') as w:
        w.setpos(round(start_ms * 48))
        count = w.getnframes() - w.tell() if end_ms is None else round((end_ms - start_ms) * 48)
        x = np.frombuffer(w.readframes(count), dtype='<i2').reshape(-1, 2)[:, 0]
    # Anti-alias filter is essential. Decimation by slicing is not acceptable.
    return resample_poly(x.astype(np.float32) / 32768, 1, 3)


def wav_bytes(x):
    import io
    import numpy as np
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        w.writeframes((np.clip(x, -1, 32767 / 32768) * 32768).round().astype('<i2').tobytes())
    return out.getvalue()
