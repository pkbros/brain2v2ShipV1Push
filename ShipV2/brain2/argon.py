"""Frozen numerical port of ARGON exp03/04/06 (2026-10-26).

No runtime imports from research. Exact equations; parity tested against exp03.
Scores are evidence, not probabilities. No activity/energy gate at inference.
"""
import numpy as np

FRAME = 2400
ARMS = ('argon_t8_edge_bilateral_0ms', 'argon_anchored_lookahead150ms')


def extract_features(x):
    n = len(x) // FRAME
    blocks = x[:n * FRAME].reshape(n, FRAME, 2)
    windows = np.stack([blocks[:, j:j + 960] for j in range(0, 1441, 480)], axis=1)
    z = np.fft.rfft(windows * np.hanning(960)[None, None, :, None], n=2048, axis=2)
    power = (np.abs(z) ** 2).mean(axis=1)
    cross = (z[:, :, :, 1] * z[:, :, :, 0].conj()).mean(axis=1)
    freq = np.fft.rfftfreq(2048, 1 / 48000)
    eps = 1e-20

    def band(lo, hi):
        m = (freq >= lo) & (freq < hi)
        p, c = power[:, m].sum(axis=1), cross[:, m].sum(axis=1)
        r = 10 * np.log10((p[:, 1] + eps) / (p[:, 0] + eps))
        return np.clip(r, -40, 40), c / np.sqrt((p[:, 0] + eps) * (p[:, 1] + eps))

    broad = np.column_stack([band(lo, hi)[0] for lo, hi in
                             [(100, 6000), (100, 300), (300, 2000), (2000, 6000)]])
    edges8 = [100, 250, 500, 800, 1200, 2000, 3000, 4500, 6000]
    b8 = [band(lo, hi) for lo, hi in zip(edges8[:-1], edges8[1:])]
    complex8 = np.column_stack([np.column_stack([r for r, _ in b8]),
                               np.column_stack([v for _, c in b8 for v in (c.real, c.imag)])])
    edges = [80, 250, 500, 800, 1200, 2000, 3000, 4500, 6000, 9000, 14000]
    b10 = [band(lo, hi) for lo, hi in zip(edges[:-1], edges[1:])]
    ild = np.column_stack([r for r, _ in b10])
    re = np.column_stack([c.real for _, c in b10])
    im = np.column_stack([c.imag for _, c in b10])
    m = (freq >= 250) & (freq <= 2500)
    p = power[:, m, 0] + power[:, m, 1]
    k = max(4, int(.20 * p.shape[1]))
    idx = np.argpartition(p, -k, axis=1)[:, -k:]
    rows = np.arange(n)[:, None]
    p0 = power[:, m, 0][rows, idx].sum(axis=1) + eps
    p1 = power[:, m, 1][rows, idx].sum(axis=1) + eps
    c = cross[:, m][rows, idx].sum(axis=1) / np.sqrt(p0 * p1)
    harm = np.clip(10 * np.log10(p1 / p0), -40, 40)

    def chest(a):
        return .5 * (a[:, 2] + a[:, 4]) - a[:, 3]

    bands12 = np.stack([np.column_stack([ild, harm, chest(ild)]),
                        np.column_stack([re, c.real, chest(re)]),
                        np.column_stack([im, c.imag, chest(im)])], axis=2)
    return {'broad': broad, 'complex8': complex8, 'bands12': bands12}


def bands8(x):
    return np.stack([x[:, :8], x[:, 8::2], x[:, 9::2]], axis=2)


def band_scores(bands, model):
    scale, center = np.array(model['scale']), np.array(model['center'])
    z = (bands - center) / scale
    densities = []
    for mu, precision, logdet in model['templates']:
        delta = z - np.array(mu)
        densities.append(-.5 * (np.einsum('nbi,bij,nbj->nb', delta,
                                        np.array(precision), delta) + np.array(logdet)))
    return np.clip(densities[1] - densities[0], -10., 10.)


def fit_template(bands, y, weight, fisher=False):
    scale = bands.std(axis=0)
    scale[scale < 1e-8] = 1.
    center = bands.mean(axis=0)
    z = (bands - center) / scale
    templates = []
    for label in (0, 1):
        mask = y == label
        w = weight[mask] / weight[mask].sum()
        mu = np.einsum('n,nbd->bd', w, z[mask])
        d = z[mask] - mu
        cov = .8 * np.einsum('n,nbi,nbj->bij', w, d, d) + .2 * np.eye(3)[None]
        templates.append([mu.tolist(), np.linalg.inv(cov).tolist(),
                          np.linalg.slogdet(cov)[1].tolist()])
    model = {'scale': scale.tolist(), 'center': center.tolist(), 'templates': templates}
    if fisher:
        llr = band_scores(bands, model)
        w0, w1 = weight[y == 0], weight[y == 1]
        w0, w1 = w0 / w0.sum(), w1 / w1.sum()
        m0 = (llr[y == 0] * w0[:, None]).sum(axis=0)
        m1 = (llr[y == 1] * w1[:, None]).sum(axis=0)
        v0 = ((llr[y == 0] - m0) ** 2 * w0[:, None]).sum(axis=0)
        v1 = ((llr[y == 1] - m1) ** 2 * w1[:, None]).sum(axis=0)
        reliability = np.sqrt(np.maximum(.05, (m1 - m0) / np.sqrt(.5 * (v0 + v1) + 1e-6)))
        model['band_weights'] = (reliability / reliability.sum()).tolist()
    return model


def fit(data, names):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    y = np.concatenate([data[c]['y'][data[c]['keep']] for c in names])
    w = np.concatenate([np.full(int(data[c]['keep'].sum()),
                               1 / int(data[c]['keep'].sum())) for c in names])
    w *= len(w) / w.sum()
    x = {key: np.concatenate([data[c]['f'][key][data[c]['keep']] for c in names])
         for key in ('broad', 'complex8', 'bands12')}
    broad = make_pipeline(StandardScaler(), LogisticRegression(C=.1, class_weight='balanced',
                         max_iter=2000, random_state=0))
    broad.fit(x['broad'], y, logisticregression__sample_weight=w)
    return {'t8': fit_template(bands8(x['complex8']), y, w),
            'a12': fit_template(x['bands12'], y, w, True),
            'broad': {'mean': broad[0].mean_.tolist(), 'scale': broad[0].scale_.tolist(),
                      'coef': broad[1].coef_[0].tolist(), 'intercept': float(broad[1].intercept_[0])}}


def smooth(score, lookahead=False):
    out = np.zeros(len(score), dtype=float)
    for i in range(len(score)):
        if lookahead:
            s = score[max(0, i - 7):min(len(score), i + 4)]
            center = float(np.median(score[max(0, i - 1):min(len(score), i + 2)]))
            w = np.exp(-.5 * ((s - center) / 1.5) ** 2)
        else:
            s = score[max(0, i - 9):i + 1]
            center = .55 * float(score[i]) + .45 * float(np.median(score[max(0, i - 2):i + 1]))
            w = np.exp(-.5 * ((s - center) / 1.2) ** 2) * np.where(s * center >= 0, 1., .35)
        out[i] = float(np.sum(s * w) / np.sum(w))
    return out


def scores(f, model):
    t8 = band_scores(bands8(f['complex8']), model['t8']).mean(axis=1)
    w12 = band_scores(f['bands12'], model['a12']) @ np.array(model['a12']['band_weights'])
    b = model['broad']
    broad = ((f['broad'] - np.array(b['mean'])) / np.array(b['scale'])) @ np.array(b['coef']) + b['intercept']
    return {ARMS[0]: smooth(t8), ARMS[1]: smooth(.94 * (.5 * t8 + .5 * w12) + .06 * broad, True)}
