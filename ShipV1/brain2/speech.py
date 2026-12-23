"""Recall-first Silero spans on source time; no energy or owner filtering."""
from .artifacts import read, stage
from .config import get


def spans_from_probabilities(probs, duration_ms, settings):
    # Retain low-confidence speech too. Never discard short turns/backchannels.
    active = False
    spans = []
    for i, p in enumerate(probs):
        active = p >= (settings['exit'] if active else settings['enter'])
        if not active and p < settings['low']:
            continue
        start, end = i * 32, min(duration_ms, (i + 1) * 32)
        if end <= start:
            continue
        tier = 'confident' if active else 'uncertain'
        if spans and spans[-1]['tier'] == tier and spans[-1]['end_ms'] == start:
            spans[-1]['end_ms'] = end
        else:
            spans.append({'start_ms': start, 'end_ms': end, 'tier': tier})
    padded = []
    for span in spans:
        start = max(0, span['start_ms'] - settings['pad_ms'])
        end = min(duration_ms, span['end_ms'] + settings['pad_ms'])
        if padded and start - padded[-1]['end_ms'] <= settings['merge_ms']:
            padded[-1]['end_ms'] = max(end, padded[-1]['end_ms'])
            if span['tier'] == 'uncertain':
                padded[-1]['tier'] = 'uncertain'
        else:
            padded.append({'start_ms': start, 'end_ms': end, 'tier': span['tier']})
    return padded


def run(import_path):
    import importlib.metadata
    recording = read(import_path)['data']
    from .audio import require_source
    require_source(recording)
    settings = {k: get('VAD_' + k.upper(), default, cast) for k, default, cast in [
        ('enter', .5, float), ('exit', .2, float), ('low', .15, float),
        ('pad_ms', 300, int), ('merge_ms', 1000, int)]}
    if not 0 <= settings['low'] <= settings['exit'] <= settings['enter'] <= 1:
        raise ValueError('Invalid VAD threshold ordering')

    def build():
        import numpy as np
        import torch
        from silero_vad import load_silero_vad
        from .audio import read_front
        torch.set_num_threads(2)
        model = load_silero_vad()
        model.reset_states()
        probs = []
        with torch.no_grad():
            for start in range(0, int(recording['duration_ms'] + .999), 32768):
                x = read_front(recording['source'], start,
                               min(recording['duration_ms'], start + 32768))
                for offset in range(0, len(x), 512):
                    window = x[offset:offset + 512]
                    if len(window) < 512:
                        window = np.pad(window, (0, 512 - len(window)))
                    probs.append(float(model(torch.from_numpy(window.copy()), 16000).item()))
        return {'recording_id': recording['recording_id'], 'duration_ms': recording['duration_ms'],
                'spans': spans_from_probabilities(probs, recording['duration_ms'], settings),
                'probabilities': probs, 'window_ms': 32, 'policy': 'recall-first; originals retained'}

    return stage('speech.vad', {'import': read(import_path)['id'], 'settings': settings,
                 'silero_version': importlib.metadata.version('silero-vad')}, build)
