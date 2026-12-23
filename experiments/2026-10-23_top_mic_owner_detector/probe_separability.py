"""Probe: is "the wearer is speaking" separable from the TOP mic alone?

The proposal under test (2026-10-23): the FRONT mic carries the audio that gets
transcribed (it already worked), and the TOP mic - the one pointing at the
wearer's mouth - is used only as a binary "the wearer is speaking" detector.

The physical reason this could work at all: the wearer's mouth sits at a FIXED
28-34 cm in a FIXED direction from the top mic. So the wearer's voice always
arrives through the SAME acoustic channel (same distance, same incidence angle,
same chest reflection, same head shadow), while every other voice arrives
through a different and variable one. That fixed channel is a fingerprint a
small model can learn - and unlike the TDoA it does not need the two channels
to be coherent, so a loud background does not destroy it.

This probe measures, per 50 ms frame, only cheap features that need no training
to inspect:
  level      top/front RMS, and their difference
  spectrum   LF / HF ratio, centroid, flatness (top mic)
  channel    the top-minus-front difference PER BAND (the fixed-channel cue)
  attacks    temporal sparsity inside the frame (near-field = sharp attack)

No model is fitted here. The question is only whether the information exists:
if owner and other frames do not separate on these axes, a neural network
cannot invent it.
"""
import csv
import wave
from pathlib import Path

import numpy as np

B = Path(r'D:\projects\brain2v2\captures\field_20261021')
FRAME = 2400            # 2400 samples = 50 ms at 48 kHz
SR = 48000


def read_stereo(path):
    with wave.open(str(path), 'rb') as w:
        n = w.getnframes()
        raw = np.frombuffer(w.readframes(n), dtype=np.int16)
    x = raw.reshape(-1, 2).astype(np.float32) / 32768.0
    return x[:, 0], x[:, 1]          # left = front, right = top


def band_db(P, f, lo, hi):
    m = (f >= lo) & (f < hi)
    return 10.0 * np.log10(P[m].sum() + 1e-12)


def frame_features(front, top):
    n = min(len(front), len(top)) // FRAME
    win = np.hanning(FRAME).astype(np.float32)
    f = np.fft.rfftfreq(FRAME, 1.0 / SR)
    rows = []
    for i in range(n):
        a = front[i * FRAME:(i + 1) * FRAME] * win
        b = top[i * FRAME:(i + 1) * FRAME] * win
        rms_f = 20 * np.log10(np.sqrt(np.mean(a ** 2)) + 1e-9)
        rms_t = 20 * np.log10(np.sqrt(np.mean(b ** 2)) + 1e-9)
        Pf = np.abs(np.fft.rfft(a)) ** 2
        Pt = np.abs(np.fft.rfft(b)) ** 2
        tot = Pt.sum() + 1e-12
        lf = band_db(Pt, f, 80, 300)
        mid = band_db(Pt, f, 300, 2000)
        hf = band_db(Pt, f, 2000, 6000)
        cen = float((f * Pt).sum() / tot)
        eps = 1e-12
        flat = float(np.exp(np.mean(np.log(Pt + eps))) / (np.mean(Pt) + eps))
        # near-field attack cue: energy concentration in time inside the frame
        sub = b.reshape(4, -1)
        e = np.sqrt((sub ** 2).mean(axis=1)) + 1e-9
        sparsity = float(e.max() / e.mean())
        rows.append(dict(
            rms_top=rms_t, rms_front=rms_f,
            diff=rms_t - rms_f,
            lf_ratio=lf - (10 * np.log10(tot)),
            hf_ratio=hf - (10 * np.log10(tot)),
            centroid=cen, flatness=flat, sparsity=sparsity,
            d_lf=band_db(Pt, f, 80, 300) - band_db(Pf, f, 80, 300),
            d_mid=band_db(Pt, f, 300, 2000) - band_db(Pf, f, 300, 2000),
            d_hf=band_db(Pt, f, 2000, 6000) - band_db(Pf, f, 2000, 6000),
        ))
    return rows


def telemetry_act(csv_path):
    act = []
    for line in open(csv_path, encoding='utf-8', errors='replace'):
        if line.startswith('F,'):
            c = line.strip().split(',')
            act.append(int(c[9]))
    return act


def hand_truth(key):
    out = {}
    with open(key, encoding='utf-8-sig', newline='') as fh:
        r = csv.reader(fh)
        hdr = [x.strip() for x in next(r)]
        for line in r:
            if not line:
                continue
            row = {hdr[i]: (line[i].strip() if i < len(line) else '')
                   for i in range(len(hdr))}
            if row['pred'] == 'none':
                continue
            if (row.get('Both', '') or '').strip() not in ('', '0'):
                continue
            wrong = (row.get('wrong', '') or '').strip() not in ('', '0')
            out[int(row['frame'])] = ('other' if row['pred'] == 'owner'
                                      else 'owner') if wrong else row['pred']
    return out


PROTO = {
    'REC_0013_36898': [(0, 5, 'other'), (5, 15, 'other'), (15, 20, 'other'),
                       (20, 30, 'other'), (30, 35, 'other'), (35, 60, 'owner'),
                       (60, 70, 'other'), (70, 85, 'owner'), (85, 100, 'other')],
}
PROTO_FRAME_S = 0.05


def proto_truth(cap):
    out = {}
    for lo, hi, lab in PROTO.get(cap, []):
        for i in range(int(lo / PROTO_FRAME_S), int(hi / PROTO_FRAME_S)):
            out[i] = lab
    return out


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if len(pos) == 0 or len(neg) == 0:
        return float('nan')
    allv = np.concatenate([pos, neg])
    order = allv.argsort()
    ranks = np.empty(len(allv), float)
    ranks[order] = np.arange(1, len(allv) + 1)
    rp = ranks[:len(pos)].sum()
    return float((rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


FEATS = ['rms_top', 'rms_front', 'diff', 'lf_ratio', 'hf_ratio', 'centroid',
         'flatness', 'sparsity', 'd_lf', 'd_mid', 'd_hf']

CASES = [
    ('REC_0001_2618', 'marks'),
    ('REC_0013_36898', 'proto'),
    ('REC_0002_229250', 'owner'),
    ('REC_0007_2651', 'owner'),
    ('REC_0003_430990', 'other'),
    ('REC_0004_2638', 'other'),
    ('REC_0005_2642', 'other'),
    ('REC_0006_2645', 'other'),
]


def main():
    store = {}
    for cap, mode in CASES:
        wav = B / f'{cap}.wav'
        csvp = B / f'{cap}.csv'
        if not wav.exists() or not csvp.exists():
            print(f'skip {cap} (missing)')
            continue
        front, top = read_stereo(wav)
        feats = frame_features(front, top)
        act = telemetry_act(csvp)
        n = min(len(feats), len(act))
        feats, act = feats[:n], act[:n]
        if mode == 'marks':
            truth = hand_truth(B / f'{cap}.frames.marked.csv')
        elif mode == 'proto':
            truth = proto_truth(cap)
        else:
            truth = {i: mode for i in range(n)}
        keep = [(feats[i], truth[i]) for i in range(n)
                if act[i] and i in truth]
        store[cap] = keep
        print(f'{cap}: {len(keep)} active+labelled frames '
              f'({sum(1 for _, t in keep if t == "owner")} owner, '
              f'{sum(1 for _, t in keep if t == "other")} other)')

    print('\n=== within-recording separation (AUC, 0.5 = useless) ===')
    print(f'{"feature":10s} ' + ' '.join(f'{c[:11]:>11s}' for c in store))
    for f in FEATS:
        cells = []
        for cap, keep in store.items():
            pos = [r[f] for r, t in keep if t == 'owner']
            neg = [r[f] for r, t in keep if t == 'other']
            a = auc(pos, neg)
            cells.append('        n/a' if np.isnan(a) else f'{a:11.3f}')
        print(f'{f:10s} ' + ' '.join(cells))

    print('\n=== medians, owner vs other (mixed recordings only) ===')
    for cap, keep in store.items():
        labs = {t for _, t in keep}
        if len(labs) < 2:
            continue
        print(f'-- {cap}')
        for f in FEATS:
            pos = np.array([r[f] for r, t in keep if t == 'owner'])
            neg = np.array([r[f] for r, t in keep if t == 'other'])
            print(f'   {f:10s} owner {np.median(pos):9.2f}   '
                  f'other {np.median(neg):9.2f}   '
                  f'delta {np.median(pos) - np.median(neg):+8.2f}')


if __name__ == '__main__':
    main()
