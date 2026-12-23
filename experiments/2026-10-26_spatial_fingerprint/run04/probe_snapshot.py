"""Offline spatial-feature screen. Writes only to a new output directory here."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
import wave
from pathlib import Path

import numpy as np
import scipy
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spectra(x, cfg):
    """Independent 50 ms frames, averaged overlapping 20 ms Hann spectra."""
    size = cfg['frame_samples']
    n = len(x) // size
    blocks = x[:n * size].reshape(n, size, 2)
    sub, hop = cfg['subwindow_samples'], cfg['subwindow_hop']
    windows = np.stack([blocks[:, j:j + sub] for j in range(0, size - sub + 1, hop)], axis=1)
    z = np.fft.rfft(windows * np.hanning(sub)[None, None, :, None],
                    n=cfg['fft_samples'], axis=2)
    power = (np.abs(z) ** 2).mean(axis=1)
    cross = (z[:, :, :, 1] * z[:, :, :, 0].conj()).mean(axis=1)
    freq = np.fft.rfftfreq(cfg['fft_samples'], 1 / cfg['sample_rate'])
    return power, cross, freq


def features(x, cfg):
    power, cross, freq = spectra(x, cfg)
    eps = 1e-20

    def band(lo, hi):
        mask = (freq >= lo) & (freq < hi)
        p = power[:, mask].sum(axis=1)
        c = cross[:, mask].sum(axis=1)
        ratio = 10 * np.log10((p[:, 1] + eps) / (p[:, 0] + eps))
        coh = c / np.sqrt((p[:, 0] + eps) * (p[:, 1] + eps))
        return np.clip(ratio, -40, 40), coh

    broad = np.column_stack([band(lo, hi)[0] for lo, hi in
                             [(100, 6000), (100, 300), (300, 2000), (2000, 6000)]])
    edges = cfg['band_edges_hz']
    fine = [band(lo, hi) for lo, hi in zip(edges[:-1], edges[1:])]
    ild = np.column_stack([r for r, _ in fine])
    phase = np.column_stack([v for _, c in fine for v in (c.real, c.imag)])
    shape = ild - ild.mean(axis=1, keepdims=True)
    return {'broad_ratios': broad, 'fine_ratios': ild,
            'complex_spatial': np.column_stack([ild, phase]),
            'shape_phase': np.column_stack([shape, phase])}


def telemetry(path):
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('F,'):
            c = line.split(',')
            rows.append([float(c[k]) for k in [4, 5, 7, 6, 9, 10, 11]])
    return np.array(rows)


def noise_corrected_features(x, active, cfg):
    power, _, freq = spectra(x, cfg)
    bands = [(100, 6000), (100, 300), (300, 2000), (2000, 6000)]
    energy = np.stack([power[:, (freq >= lo) & (freq < hi)].sum(axis=1)
                       for lo, hi in bands], axis=1)
    return causal_subtract(energy, active, cfg)


def causal_subtract(energy, active, cfg):
    history, rows = [], []
    for e, act in zip(energy, active):
        noise = (np.percentile(np.array(history), cfg['noise_percentile'], axis=0)
                 if history else np.zeros_like(e))
        # Floor relative to each channel's CURRENT energy bounds cancellation.
        clean = np.maximum(e - noise, cfg['subtraction_floor_fraction'] * e) + 1e-20
        rows.append(10 * np.log10(clean[:, 1] / clean[:, 0]))
        if not act:
            history.append(e)
            history = history[-cfg['noise_history_frames']:]
    return np.array(rows)


def truth(path, mode, n):
    y = np.full(n, -1, dtype=int)
    if mode in ('owner', 'other'):
        y[:] = int(mode == 'owner')
    elif mode == 'protocol':
        # Inherited protocol: owner at 35-60 and 70-85 s, other/noise elsewhere.
        t = (np.arange(n) + 0.5) * 0.05
        y[t < 100] = 0
        y[((t >= 35) & (t < 60)) | ((t >= 70) & (t < 85))] = 1
    else:
        with path.open(encoding='utf-8-sig', newline='') as fh:
            for raw in csv.DictReader(fh):
                r = {k.strip(): (v or '').strip() for k, v in raw.items()}
                if r['pred'] not in ('owner', 'other'):
                    continue
                if any(r.get(k, '') not in ('', '0') for k in ['Both', 'no_audio']):
                    continue
                i = int(r['frame'])
                if 0 <= i < n:
                    y[i] = int(r['pred'] == 'owner') ^ int(r['wrong'] not in ('', '0'))
    return y


def load(cfg):
    base = (HERE / cfg['captures']).resolve()
    data, sources = {}, {}
    for cap, mode in cfg['cases'].items():
        wav, tele = base / f'{cap}.wav', base / f'{cap}.csv'
        with wave.open(str(wav), 'rb') as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 2)
            x = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2).astype(float) / 32768
        f = features(x, cfg)
        t = telemetry(tele)
        n = len(f['broad_ratios'])
        # A power-cut file may log its last frame before it reaches the WAV.
        # Permit only one trailing telemetry frame, never truncate interior gaps.
        assert 0 <= len(t) - n <= 1, (cap, len(t), n)
        tail = len(t) - n
        t = t[:n]
        assert np.all(t[:, 6] == 0), f'{cap}: drops invalidate frame alignment'
        assert np.allclose(t[:, 5], (np.arange(n) + 1) * 50), f'{cap}: audio time mismatch'
        corrected = noise_corrected_features(x, t[:, 4], cfg)
        f['noise_subtracted'] = corrected
        f['raw_plus_subtracted'] = np.column_stack([f['broad_ratios'], corrected])
        key = base / f'{cap}.frames.marked.csv'
        y = truth(key, mode, n)
        keep = (t[:, 4] == 1) & (y >= 0)
        f['telemetry_model'] = t[:, :4]
        data[cap] = {'x': {k: v[keep] for k, v in f.items()}, 'y': y[keep],
                     'frames': np.flatnonzero(keep), 'total_frames': n,
                     'active_frames': int((t[:, 4] == 1).sum()), 'telemetry_tail_excluded': tail}
        paths = [wav, tele] + ([key] if mode == 'marks' else [])
        sources[cap] = {str(p): digest(p) for p in paths}
        print(f'{cap}: {keep.sum()}/{n} scored, owner={(y[keep] == 1).sum()}', flush=True)
    return data, sources


def model_scores(data, train, test, arm, cfg):
    x = np.concatenate([data[c]['x'][arm] for c in train])
    y = np.concatenate([data[c]['y'] for c in train])
    # Each recording contributes equal total fitting weight before class balance.
    weights = np.concatenate([np.full(len(data[c]['y']), 1 / len(data[c]['y'])) for c in train])
    weights *= len(weights) / weights.sum()
    model = make_pipeline(StandardScaler(), LogisticRegression(
        C=cfg['logistic_C'], class_weight='balanced', max_iter=2000, random_state=0))
    model.fit(x, y, logisticregression__sample_weight=weights)
    return model.decision_function(data[test]['x'][arm])


def threshold_at_fpr(y, score, target):
    """Lowest threshold meeting empirical negative acceptance budget, tie-safe."""
    neg = np.sort(score[y == 0])[::-1]
    if not len(neg):
        raise ValueError('Calibration requires negatives')
    allowed = int(np.floor(target * len(neg)))
    return float(np.nextafter(neg[allowed], np.inf))


def metrics(y, score, threshold):
    pred = score >= threshold
    pos, neg = y == 1, y == 0
    tp, fp = int((pred & pos).sum()), int((pred & neg).sum())
    return {'n': len(y), 'owner_n': int(pos.sum()), 'other_n': int(neg.sum()),
            'tp': tp, 'fp': fp, 'fn': int(pos.sum()) - tp,
            'recall': tp / int(pos.sum()) if pos.any() else None,
            'false_owner': fp / int(neg.sum()) if neg.any() else None,
            'owner_precision': tp / (tp + fp) if tp + fp else None,
            'accepted_fraction': float(pred.mean()),
            'auc': float(roc_auc_score(y, score)) if pos.any() and neg.any() else None}


def run(cfg, output):
    (output / 'probe_snapshot.py').write_text(Path(__file__).read_text(encoding='utf-8'), encoding='utf-8')
    data, sources = load(cfg)
    results, prediction_rows = {}, []
    for arm in next(iter(data.values()))['x']:
        folds = {}
        all_y, all_margin = [], []
        for held in data:
            train = [c for c in data if c != held]
            cal_y, cal_score = [], []
            for dev in train:
                inner = [c for c in train if c != dev]
                cal_y.extend(data[dev]['y'])
                cal_score.extend(model_scores(data, inner, dev, arm, cfg))
            th = threshold_at_fpr(np.array(cal_y), np.array(cal_score), cfg['target_false_owner'])
            scores = model_scores(data, train, held, arm, cfg)
            y = data[held]['y']
            folds[held] = dict(threshold=th, **metrics(y, scores, th))
            all_y.extend(y)
            all_margin.extend(scores - th)
            for frame, label, score in zip(data[held]['frames'], y, scores):
                prediction_rows.append([arm, held, int(frame), int(label), float(score), th, int(score >= th)])
        results[arm] = {'folds': folds, 'pooled': metrics(np.array(all_y), np.array(all_margin), 0)}
        print(arm, json.dumps(results[arm]['pooled']), flush=True)
    report = {'config': cfg, 'sources_sha256': sources,
              'code_sha256': digest(Path(__file__)),
              'parent_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=HERE, text=True).strip(),
              'versions': {'python': platform.python_version(), 'numpy': np.__version__,
                           'scipy': scipy.__version__, 'sklearn': sklearn.__version__},
              'coverage': {c: {k: d[k] for k in ['total_frames', 'active_frames', 'telemetry_tail_excluded']} for c, d in data.items()},
              'results': results}
    (output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    with (output / 'predictions.csv').open('w', encoding='utf-8', newline='') as fh:
        writer = csv.writer(fh)
        writer.writerow(['arm', 'capture', 'frame', 'truth', 'score', 'threshold', 'accepted_owner'])
        writer.writerows(prediction_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New output directory inside experiment folder')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(HERE):
        parser.error('Outputs must stay inside experiment folder')
    output.mkdir(exist_ok=False)
    cfg = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    run(cfg, output)


if __name__ == '__main__':
    main()
