"""Explicit offline fitting; inference NEVER learns from user/evaluation runs.

Nested leave-recording-out calibration reproduces the research screen. Each
known capture uses a content-hash-selected held-out bundle, not the full fit.
"""
import csv
from pathlib import Path
import numpy as np
from . import argon
from .audio import features, validate_telemetry
from .artifacts import digest, sha_file, write
from .config import ROOT, runtime

CASES = {'REC_0001_2618': 'marks', 'REC_0013_36898': 'protocol',
         'REC_0002_229250': 'owner', 'REC_0007_2651': 'owner',
         'REC_0003_430990': 'other', 'REC_0004_2638': 'other',
         'REC_0005_2642': 'other', 'REC_0006_2645': 'other'}


def truth(path, mode, n):
    y = np.full(n, -1, dtype=int)
    if mode in ('owner', 'other'):
        y[:] = int(mode == 'owner')
    elif mode == 'protocol':
        t = (np.arange(n) + .5) * .05
        y[t < 100] = 0
        y[((t >= 35) & (t < 60)) | ((t >= 70) & (t < 85))] = 1
    else:
        with path.open(encoding='utf-8-sig', newline='') as f:
            for raw in csv.DictReader(f):
                r = {k.strip(): (v or '').strip() for k, v in raw.items()}
                if r['pred'] not in ('owner', 'other') or any(
                        r.get(k, '') not in ('', '0') for k in ('Both', 'no_audio')):
                    continue
                i = int(r['frame'])
                if 0 <= i < n:
                    y[i] = int(r['pred'] == 'owner') ^ int(r['wrong'] not in ('', '0'))
    return y


def metrics(y, s, threshold):
    p, pos, neg = s >= threshold, y == 1, y == 0
    tp, fp = int((p & pos).sum()), int((p & neg).sum())
    return {'tp': tp, 'fp': fp, 'owner_n': int(pos.sum()), 'other_n': int(neg.sum()),
            'recall': tp / int(pos.sum()) if pos.any() else None,
            'fpr': fp / int(neg.sum()) if neg.any() else None}


def build_models(capture_dir):
    capture_dir = Path(capture_dir).resolve()
    data, provenance = {}, {}
    for name, mode in CASES.items():
        source = capture_dir / (name + '.wav')
        f = features(source)
        n = len(f['broad'])
        telemetry = source.with_suffix('.csv')
        # Full WAV integrity is checked by import; validate timebase here too.
        import wave
        with wave.open(str(source), 'rb') as w:
            validate_telemetry(telemetry, w.getnframes())
        active = np.array([int(line.split(',')[9]) == 1 for line in
                           telemetry.read_text(encoding='utf-8').splitlines() if line.startswith('F,')])
        marks = source.with_suffix('.frames.marked.csv')
        y = truth(marks, mode, n)
        data[name] = {'f': f, 'y': y, 'keep': (y >= 0) & active[:n]}
        provenance[name] = {'audio_sha256': sha_file(source), 'telemetry_sha256': sha_file(telemetry),
                            'truth_mode': mode, 'marks_sha256': sha_file(marks) if mode == 'marks' else None}
    cache = {}

    def fitted(names):
        key = tuple(sorted(names))
        if key not in cache:
            cache[key] = argon.fit(data, key)
        return cache[key]

    def bundle(names):
        ys, calibration_scores = [], {a: [] for a in argon.ARMS}
        for dev in names:
            scores = argon.scores(data[dev]['f'], fitted([c for c in names if c != dev]))
            keep = data[dev]['keep']
            ys.extend(data[dev]['y'][keep])
            for arm in argon.ARMS:
                calibration_scores[arm].extend(scores[arm][keep])
        ys = np.array(ys)
        thresholds = {}
        for arm, values in calibration_scores.items():
            neg = np.sort(np.array(values)[ys == 0])[::-1]
            thresholds[arm] = float(np.nextafter(neg[int(np.floor(.05 * len(neg)))], np.inf))
        return {'model': fitted(names), 'thresholds': thresholds,
                'training_hashes': [provenance[c]['audio_sha256'] for c in names]}

    folds, pooled = {}, {a: {'y': [], 'margin': []} for a in argon.ARMS}
    held_out = {}
    for test in data:
        b = bundle([c for c in data if c != test])
        held_out[provenance[test]['audio_sha256']] = b
        sc = argon.scores(data[test]['f'], b['model'])
        keep = data[test]['keep']
        folds[test] = {}
        for arm in argon.ARMS:
            y, s = data[test]['y'][keep], sc[arm][keep]
            folds[test][arm] = metrics(y, s, b['thresholds'][arm])
            pooled[arm]['y'].extend(y)
            pooled[arm]['margin'].extend(s - b['thresholds'][arm])
    result = {a: metrics(np.array(p['y']), np.array(p['margin']), 0) for a, p in pooled.items()}
    value = {'schema_version': 1, 'algorithm': 'argon-exp06-frozen-v1',
             'implementation_sha256': sha_file(ROOT / 'brain2' / 'argon.py'),
             'provenance': provenance, 'deployment': bundle(list(data)),
             'held_out': held_out, 'verification': {'pooled': result, 'folds': folds,
             'limitations': 'Selected legacy active-frame labels; no new generalization claim.'}}
    path = runtime() / 'models' / (digest(value) + '.json')
    write(path, value)
    return path
