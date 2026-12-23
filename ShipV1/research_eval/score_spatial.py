"""Physics/spatial vs voiceprint discrimination on the real research set.

No ASR, no paid calls, no network. Writes only under research_eval/<tag>/.

Proxy label per 3 s window: ECAPA closed-set argmax over the 9 enrolled subjects
(own voice vs some other enrolled voice). The ARGON spatial score is then scored
against that proxy with AUC and best-threshold accuracy. The two modalities are
independent signal paths, so this is a discrimination measure, not ground truth:
ECAPA decides identity from spectrum, ARGON decides wearer-ness from TDoA/ILD.

Usage: python -B research_eval/score_spatial.py 2026-11-23
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

TAG = sys.argv[1]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVAL = ROOT / 'research_eval' / TAG
DATA = ROOT / 'research_data'
BUNDLE = ROOT / '.runtime' / 'models' / '9297943e4408a4b11ab0d8e2937521b81776fd7899821f71ab64ec4bf551f06a.json'
ARMS = ('argon_t8_edge_bilateral_0ms', 'argon_anchored_lookahead150ms')
WIN_S, HOP_S = 3.0, 1.5


def auc(positive, negative):
    """P(score_pos > score_neg) with ties counted as half."""
    pos, neg = np.asarray(positive, dtype=float), np.asarray(negative, dtype=float)
    if not len(pos) or not len(neg):
        return None
    diff = pos[:, None] - neg[None, :]
    return float(((diff > 0).sum() + 0.5 * (diff == 0).sum()) / diff.size)


def best_threshold(pos, neg):
    if not len(pos) or not len(neg):
        return None
    cuts = np.unique(np.concatenate([pos, neg]))
    best = (None, -1.0, None)
    for t in cuts:
        acc = ((pos >= t).sum() + (neg < t).sum()) / (len(pos) + len(neg))
        if acc > best[1]:
            best = (float(t), float(acc), None)
    return {'threshold': best[0], 'balanced_accuracy': best[1]}


def main():
    from brain2 import audio, detectors
    from brain2.artifacts import read
    from brain2.ecapa import Encoder
    import brain2.ecapa as ecapa
    from brain2.voiceprint import read_channels

    galleries = {}
    for npz in sorted((EVAL / 'galleries').glob('sub_*.npz')):
        with np.load(npz, allow_pickle=False) as g:
            c = np.asarray(g['centroid'], dtype=float)
        galleries[npz.stem] = c / np.linalg.norm(c)

    encoder = Encoder()
    files = sorted(p for p in DATA.glob('sub_0001*/test/*.wav'))
    rows = []
    for source in files:
        subject = source.parent.parent.name
        if subject not in galleries:
            print(f'skip {subject} (no enroll gallery)', flush=True)
            continue
        os.environ['SHIPV1_RUNTIME'] = f'research_eval/{TAG}/{subject}/runtime'
        print(f'=== {subject} {source.name}', flush=True)
        try:
            imported = audio.import_recording(source)
        except ValueError as e:
            print(f'  skipped: {e}', flush=True)
            continue
        rec = read(imported)['data']
        arm_scores = {arm: read(detectors.run(imported, BUNDLE, arm))['data'] for arm in ARMS}
        channels = read_channels(rec['source'])
        dur = rec['duration_ms'] / 1000

        windows = []
        t = 0.0
        while t + WIN_S <= dur + 1e-9:
            x = {name: ecapa.extract_normalized(sig, [(t * 1000, (t + WIN_S) * 1000)]) for name, sig in channels.items()}
            if all(np.any(v) for v in x.values()):
                emb = {name: encoder.embed(v) for name, v in x.items()}
                windows.append((t, emb))
            t += HOP_S
        if len(windows) < 4:
            print('  too few windows, skipped', flush=True)
            continue

        frame_ms = arm_scores[ARMS[0]]['frame_ms']
        entry = {'subject': subject, 'file': source.name, 'duration_s': round(dur, 2),
                 'windows': len(windows), 'arms': {}, 'channels': {}}
        for name in ('front', 'top'):
            own = np.array([e[name] @ galleries[subject] for _, e in windows])
            others = {s: np.array([e[name] @ g for _, e in windows])
                      for s, g in galleries.items() if s != subject}
            best_other = np.max(np.stack(list(others.values())), axis=0)
            others_best_name = np.array(list(others))[np.argmax(np.stack(list(others.values())), axis=0)]
            is_own = own > best_other
            entry['channels'][name] = {
                'proxy_own_windows': int(is_own.sum()), 'proxy_other_windows': int((~is_own).sum()),
                'mean_cos_own': round(float(own.mean()), 4),
                'mean_cos_best_other': round(float(best_other.mean()), 4),
                'mean_margin': round(float((own - best_other).mean()), 4),
                'top_confused_with': {k: int(v) for k, v in
                                      zip(*np.unique(others_best_name[~is_own], return_counts=True))}}
        entry['_proxy_own'] = {name: [bool(e[name] @ galleries[subject] > max(e[name] @ g for s, g in galleries.items() if s != subject))
                                      for _, e in windows] for name in ('front', 'top')}
        entry['_consensus'] = [f and t for f, t in zip(entry['_proxy_own']['front'], entry['_proxy_own']['top'])]
        entry['consensus_own_windows'] = int(sum(entry['_consensus']))

        for arm in ARMS:
            scores = np.asarray(arm_scores[arm]['scores'], dtype=float)
            per_win = np.array([scores[max(0, int(t * 1000 / frame_ms)):max(1, int((t + WIN_S) * 1000 / frame_ms))].mean()
                                for t, _ in windows])
            entry['arms'][arm] = {'threshold': arm_scores[arm]['threshold']}
            for name in ('front', 'top'):
                mask = np.array(entry['_proxy_own'][name])
                pos, neg = per_win[mask], per_win[~mask]
                entry['arms'][arm][name] = {
                    'auc_own_vs_other': None if auc(pos, neg) is None else round(auc(pos, neg), 4),
                    'mean_score_own': None if not len(pos) else round(float(pos.mean()), 4),
                    'mean_score_other': None if not len(neg) else round(float(neg.mean()), 4),
                    'above_bundle_threshold_own': None if not len(pos) else round(float((pos >= arm_scores[arm]['threshold']).mean()), 4),
                    'above_bundle_threshold_other': None if not len(neg) else round(float((neg >= arm_scores[arm]['threshold']).mean()), 4),
                    **({'best_threshold': best_threshold(pos, neg)} if len(pos) and len(neg) else {})}
        entry['_per_win'] = {arm: [round(float(v), 4) for v in
                                   [np.asarray(arm_scores[arm]['scores'], dtype=float)[
                                       max(0, int(t * 1000 / frame_ms)):max(1, int((t + WIN_S) * 1000 / frame_ms))].mean()
                                    for t, _ in windows]] for arm in ARMS}
        rows.append(entry)
        print('  windows', len(windows), 'own(front)', entry['channels']['front']['proxy_own_windows'],
              'AUC A', entry['arms'][ARMS[0]]['front']['auc_own_vs_other'],
              'B', entry['arms'][ARMS[1]]['front']['auc_own_vs_other'], flush=True)

    pooled = {}
    for arm in ARMS:
        for name in ('front', 'top'):
            pos, neg = [], []
            for r in rows:
                mask = np.array(r['_proxy_own'][name])
                scores = np.array(r['_per_win'][arm])
                pos.extend(scores[mask].tolist())
                neg.extend(scores[~mask].tolist())
            pooled[f'{arm}|proxy_{name}'] = {
                'windows_own': len(pos), 'windows_other': len(neg),
                'auc': None if auc(pos, neg) is None else round(auc(pos, neg), 4),
                'mean_score_own': round(float(np.mean(pos)), 4) if pos else None,
                'mean_score_other': round(float(np.mean(neg)), 4) if neg else None,
                **({'best_threshold': best_threshold(pos, neg)} if pos and neg else {})}

    # Consensus proxy: a window counts as the wearer only when BOTH channels pick
    # the enrolled subject, so a wrong single-channel argmax cannot inflate it.
    consensus = {}
    for arm in ARMS:
        pos, neg = [], []
        for r in rows:
            mask = np.array(r['_consensus'])
            per_win = np.array(r['_per_win'][arm])
            pos.extend(per_win[mask].tolist())
            neg.extend(per_win[~mask].tolist())
        consensus[f'{arm}'] = {
            'windows_own': len(pos), 'windows_other': len(neg),
            'auc': None if auc(pos, neg) is None else round(auc(pos, neg), 4),
            'mean_score_own': round(float(np.mean(pos)), 4) if pos else None,
            'mean_score_other': round(float(np.mean(neg)), 4) if neg else None,
            **({'best_threshold': best_threshold(pos, neg)} if pos and neg else {})}
    for r in rows:
        r.pop('_proxy_own', None)
        r.pop('_per_win', None)
    out = {'windows': {'length_s': WIN_S, 'hop_s': HOP_S},
           'proxy_label': 'ECAPA closed-set argmax over 9 enrolled subjects (not ground truth)',
           'files': rows, 'pooled': pooled, 'pooled_consensus': consensus,
           'caveat': 'AUC here measures whether the spatial score ranks proxy-own windows above proxy-other '
                     'windows. The proxy can be wrong when the recording is dominated by one other speaker.'}
    (EVAL / 'spatial_vs_voiceprint.json').write_text(json.dumps(out, indent=2), encoding='utf-8')

    lines = ['# Spatial physics vs ECAPA on the real research set', '',
             f'3 s windows, 1.5 s hop. Files: {len(rows)}. Proxy label = ECAPA closed-set argmax '
             'over the 9 enrolled subjects (a proxy, not ground truth).', '',
             'The ARGON score is ONE stereo-fused stream per arm (TDoA + ILD), so the two columns below '
             'differ only in which microphone supplied the ECAPA proxy label, not in the spatial score.', '',
             '| subject | dur s | windows | proxy own (front) | AUC A, proxy=front | AUC A, proxy=top | '
             'AUC B, proxy=front | AUC B, proxy=top |',
             '|---|---|---|---|---|---|---|---|']
    for r in rows:
        a, b = ARMS
        lines.append(f"| {r['subject']} | {r['duration_s']} | {r['windows']} | "
                     f"{r['channels']['front']['proxy_own_windows']}/{r['windows']} | "
                     f"{r['arms'][a]['front']['auc_own_vs_other']} | {r['arms'][a]['top']['auc_own_vs_other']} | "
                     f"{r['arms'][b]['front']['auc_own_vs_other']} | {r['arms'][b]['top']['auc_own_vs_other']} |")
    lines += ['', '## Pooled', '', '| arm | proxy from | own windows | other windows | AUC |', '|---|---|---|---|---|']
    for key, v in pooled.items():
        arm, ch = key.split('|')
        lines.append(f"| {arm} | {ch.replace('proxy_', '')} | {v['windows_own']} | {v['windows_other']} | {v['auc']} |")
    lines += ['', '## Pooled, consensus proxy (front and top both pick the wearer)', '',
              '| arm | own windows | other windows | AUC |', '|---|---|---|---|']
    for key, v in consensus.items():
        lines.append(f"| {key} | {v['windows_own']} | {v['windows_other']} | {v['auc']} |")
    lines += ['', out['caveat'], '']
    (EVAL / 'spatial_vs_voiceprint.md').write_text('\n'.join(lines), encoding='utf-8')
    print('written', EVAL / 'spatial_vs_voiceprint.md', flush=True)


if __name__ == '__main__':
    main()
