"""Pendant-only nonlinear spatial-template and causal temporal controls."""
from __future__ import annotations

import argparse
import csv
import json
import wave
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from probe import HERE, digest, features, metrics, telemetry, threshold_at_fpr, truth


def causal_mean(score, window):
    sums = np.concatenate([[0.0], np.cumsum(score, dtype=float)])
    end = np.arange(1, len(score) + 1)
    start = np.maximum(0, end - window)
    return (sums[end] - sums[start]) / (end - start)


def load_data(cfg):
    base = (HERE / cfg['captures']).resolve()
    data, provenance = {}, {}
    for cap, mode in cfg['cases'].items():
        wav, csvp = base / f'{cap}.wav', base / f'{cap}.csv'
        with wave.open(str(wav), 'rb') as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 2)
            x = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2).astype(float) / 32768
        f = features(x, cfg)
        n = len(f['broad_ratios'])
        t = telemetry(csvp)
        assert 0 <= len(t) - n <= 1
        t = t[:n]
        assert np.all(t[:, 6] == 0)
        assert np.allclose(t[:, 5], (np.arange(n) + 1) * 50)
        key = base / f'{cap}.frames.marked.csv'
        y = truth(key, mode, n)
        keep = (y >= 0) & (t[:, 4] == 1)
        data[cap] = {'broad': f['broad_ratios'], 'complex': f['complex_spatial'],
                     'y': y, 'keep': keep}
        provenance[cap] = {str(p): digest(p) for p in [wav, csvp] + ([key] if mode == 'marks' else [])}
        print(cap, int(keep.sum()), flush=True)
    return data, provenance


def training(data, captures, representation):
    xs, ys, ws = [], [], []
    for c in captures:
        d = data[c]
        x, y = d[representation][d['keep']], d['y'][d['keep']]
        xs.append(x)
        ys.append(y)
        ws.append(np.full(len(y), 1 / len(y)))
    x, y, weight = np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)
    weight *= len(weight) / weight.sum()
    return x, y, weight


def spatial_bands(x):
    """8 bands x (ILD, Re normalized cross-spectrum, Im cross-spectrum)."""
    return np.stack([x[:, :8], x[:, 8::2], x[:, 9::2]], axis=2)


class SpatialTemplates:
    """Nonlinear likelihood-ratio matcher; no timbre or absolute level input."""
    def __init__(self, cfg):
        self.cfg = cfg

    def fit(self, x, y, weight):
        bands = spatial_bands(x)
        self.scale = bands.std(axis=0)
        self.scale[self.scale < 1e-8] = 1
        self.center = bands.mean(axis=0)
        z = (bands - self.center) / self.scale
        self.templates = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            mu = np.einsum('n,nbd->bd', w, z[mask])
            delta = z[mask] - mu
            cov = np.einsum('n,nbi,nbj->bij', w, delta, delta)
            shrink = self.cfg['covariance_shrinkage']
            cov = (1 - shrink) * cov + shrink * np.eye(3)[None]
            self.templates[label] = (mu, np.linalg.inv(cov), np.linalg.slogdet(cov)[1])
        return self

    def band_scores(self, x):
        z = (spatial_bands(x) - self.center) / self.scale
        density = {}
        for label, (mu, precision, logdet) in self.templates.items():
            delta = z - mu
            density[label] = -0.5 * (np.einsum('nbi,bij,nbj->nb', delta, precision, delta) + logdet)
        limit = self.cfg['band_log_likelihood_clip']
        return np.clip(density[1] - density[0], -limit, limit)


def score_variants(data, train, test, cfg, pcfg):
    result = {}
    for representation in ('broad', 'complex'):
        x, y, weight = training(data, train, representation)
        model = make_pipeline(StandardScaler(), LogisticRegression(
            C=cfg['logistic_C'], class_weight='balanced', max_iter=2000, random_state=0))
        model.fit(x, y, logisticregression__sample_weight=weight)
        result[representation] = model.decision_function(data[test][representation])
    x, y, weight = training(data, train, 'complex')
    model = SpatialTemplates(pcfg).fit(x, y, weight)
    scores = model.band_scores(data[test]['complex'])
    result['template_mean'] = scores.mean(axis=1)
    k = pcfg['glimpse_bands']
    result['template_glimpses'] = np.sort(scores, axis=1)[:, -k:].mean(axis=1)
    return {name + suffix: (causal_mean(values, pcfg['causal_frames']) if suffix else values)
            for name, values in result.items() for suffix in ('', '_causal')}


def run(output, cfg, pcfg):
    data, sources = load_data(cfg)
    results = {}
    prediction_rows = []
    for test in data:
        train = [c for c in data if c != test]
        calibrations = {}
        cal_y = []
        for dev in train:
            inner = [c for c in train if c != dev]
            scores = score_variants(data, inner, dev, cfg, pcfg)
            keep = data[dev]['keep']
            cal_y.extend(data[dev]['y'][keep])
            for arm, s in scores.items():
                calibrations.setdefault(arm, []).extend(s[keep])
        outer_scores = score_variants(data, train, test, cfg, pcfg)
        keep = data[test]['keep']
        y = data[test]['y'][keep]
        for arm, s in outer_scores.items():
            threshold = threshold_at_fpr(np.array(cal_y), np.array(calibrations[arm]), cfg['target_false_owner'])
            r = results.setdefault(arm, {'folds': {}, 'y': [], 'margin': []})
            r['folds'][test] = dict(threshold=threshold, **metrics(y, s[keep], threshold))
            r['y'].extend(y)
            r['margin'].extend(s[keep] - threshold)
            for frame, label, score in zip(np.flatnonzero(keep), y, s[keep]):
                prediction_rows.append([arm, test, int(frame), int(label), float(score), threshold, int(score >= threshold)])
        print('Finished holdout', test, flush=True)
    for arm, r in results.items():
        r['pooled'] = metrics(np.array(r.pop('y')), np.array(r.pop('margin')), 0)
        print(arm, json.dumps(r['pooled']), flush=True)
    doc = {'config': cfg, 'presence_config': pcfg, 'sources_sha256': sources,
           'code_sha256': digest(Path(__file__)), 'helper_sha256': digest(HERE / 'probe.py'),
           'results': results}
    (output / 'results.json').write_text(json.dumps(doc, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    with (output / 'predictions.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['arm', 'capture', 'frame', 'truth', 'score', 'threshold', 'accepted_owner'])
        w.writerows(prediction_rows)
    for p in (Path(__file__), HERE / 'probe.py'):
        (output / p.name).write_text(p.read_text(encoding='utf-8'), encoding='utf-8')
    assert all(digest(Path(p)) == h for files in sources.values() for p, h in files.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(HERE):
        parser.error('Output must stay inside experiment folder')
    out.mkdir(exist_ok=False)
    cfg = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    pcfg = json.loads((HERE / 'presence_config.json').read_text(encoding='utf-8'))
    run(out, cfg, pcfg)


if __name__ == '__main__':
    main()
