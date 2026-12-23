"""Probe 2: does the top-mic owner cue TRANSFER across rooms and voices?

Probe 1 found that within a recording the best cue is the band-limited
top-minus-front level ratio in the mid band (300-2000 Hz), AUC 0.91-0.92 -
and that the ABSOLUTE top-mic level is useless (AUC 0.51), which is good:
it means the cue is a ratio between the two mics, not a loudness gate.

This probe asks the only question that matters before training anything:
if a recording was made in a room the model has never seen, with a speaker it
has never seen, does the cue still separate?

Setup: recordings that contain ONE kind of speaker only are used as
"owner-only" and "other-only" groups, so a separation between the groups is a
separation that crosses rooms, microphones positions and voices.
"""
import csv
import json
from pathlib import Path

import numpy as np

from probe_separability import (B, FRAME, SR, read_stereo, frame_features,
                                auc, hand_truth, proto_truth)

OWNER_ONLY = ['REC_0002_229250', 'REC_0007_2651']
OTHER_ONLY = ['REC_0003_430990', 'REC_0004_2638', 'REC_0005_2642',
              'REC_0006_2645']
MIXED = ['REC_0001_2618', 'REC_0013_36898']
UNLABELLED = ['REC_0008_2657', 'REC_0015_2710', 'REC_0016_2718',
              'REC_0017_2726', 'REC_0019_2744', 'REC_0020_2767']
FEATS = ['diff', 'd_lf', 'd_mid', 'd_hf', 'lf_ratio', 'centroid']


def act_flags(csv_path):
    out = []
    for line in open(csv_path, encoding='utf-8', errors='replace'):
        if line.startswith('F,'):
            out.append(int(line.strip().split(',')[9]))
    return out


def features_for(cap):
    front, top = read_stereo(B / f'{cap}.wav')
    feats = frame_features(front, top)
    act = act_flags(B / f'{cap}.csv')
    n = min(len(feats), len(act))
    return [feats[i] for i in range(n) if act[i]]


def main():
    data = {}
    for cap in OWNER_ONLY + OTHER_ONLY + MIXED + UNLABELLED:
        if not (B / f'{cap}.wav').exists():
            continue
        data[cap] = features_for(cap)
        print(f'{cap}: {len(data[cap])} active frames')

    print('\n=== per-recording medians (and the owner-rate at a fixed gate) ===')
    print(f'{"recording":17s} {"kind":10s} {".  d_mid":>9s} {"diff":>7s} '
          f'{"d_lf":>7s} {"d_hf":>7s}  rate(d_mid>+0.5)')
    for cap in OWNER_ONLY + OTHER_ONLY + MIXED + UNLABELLED:
        if cap not in data:
            continue
        kind = ('owner' if cap in OWNER_ONLY else 'other' if cap in OTHER_ONLY
                else 'mixed' if cap in MIXED else 'unlabelled')
        rows = data[cap]
        d = np.array([r['d_mid'] for r in rows])
        print(f'{cap:17s} {kind:10s} {np.median(d):+9.2f} '
              f'{np.median([r["diff"] for r in rows]):+7.2f} '
              f'{np.median([r["d_lf"] for r in rows]):+7.2f} '
              f'{np.median([r["d_hf"] for r in rows]):+7.2f}  '
              f'{100 * (d > 0.5).mean():5.0f}%')

    print('\n=== transfer: owner-only recordings vs other-only recordings ===')
    for f in FEATS:
        p = np.concatenate([[r[f] for r in data[c]] for c in OWNER_ONLY
                            if c in data])
        n = np.concatenate([[r[f] for r in data[c]] for c in OTHER_ONLY
                            if c in data])
        print(f'  {f:9s} pooled AUC = {auc(p, n):.3f}   '
              f'(owner median {np.median(p):+7.2f}, other median {np.median(n):+7.2f})')

    print('\n=== the hard negative: a friend 15-20 cm away (REC_0006) ===')
    if 'REC_0006_2645' in data:
        d = np.array([r['d_mid'] for r in data['REC_0006_2645']])
        print(f'  d_mid median {np.median(d):+.2f} dB, p90 {np.percentile(d, 90):+.2f} dB, '
              f'rate>+0.5 {100 * (d > 0.5).mean():.0f}%')
    for cap in OWNER_ONLY:
        if cap in data:
            d = np.array([r['d_mid'] for r in data[cap]])
            print(f'  {cap} (owner) d_mid median {np.median(d):+.2f} dB, '
                  f'p10 {np.percentile(d, 10):+.2f} dB, rate>+0.5 {100 * (d > 0.5).mean():.0f}%')


if __name__ == '__main__':
    main()
