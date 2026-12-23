"""Closed-set ECAPA identification of every captured subject against all enroll galleries.

Reads research_data/ and research_eval/<tag>/galleries/, writes one JSON + markdown.
No stage reruns, no paid calls, no DB writes.
"""
import json
import sys
from pathlib import Path

import numpy as np

TAG = sys.argv[1]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVAL = ROOT / 'research_eval' / TAG
DATA = ROOT / 'research_data'


def epoch_from_name(path):
    for p in path.stem.split('_'):
        if p.isdigit() and len(p) >= 13:
            return int(p)
    return None


def main():
    from brain2.ecapa import Encoder
    import brain2.ecapa as ecapa
    from brain2.voiceprint import read_channels, voiced_intervals
    from brain2.speech import run as vad_run
    from brain2.artifacts import read, stage

    galleries = {}
    for npz in sorted((EVAL / 'galleries').glob('sub_*.npz')):
        with np.load(npz, allow_pickle=False) as g:
            c = np.asarray(g['centroid'], dtype=float)
        galleries[npz.stem] = c / np.linalg.norm(c)

    encoder = Encoder()
    rows = []
    for source in sorted(DATA.glob('sub_0001*/test/*.wav')):
        subject = source.parent.parent.name
        import os
        os.environ['SHIPV1_RUNTIME'] = f'research_eval/{TAG}/{subject}/runtime'
        # Reuse the cached VAD stage if it exists; otherwise run it once.
        from brain2 import audio
        try:
            imported = audio.import_recording(source)
        except ValueError as e:
            print('skip', source.name, e)
            continue
        vad = vad_run(imported)
        probs = read(vad)['data']['probabilities']
        dur_ms = read(imported)['data']['duration_ms']
        intervals = voiced_intervals([{'start_ms': 0, 'end_ms': dur_ms}], probs, .40)
        channels = read_channels(source)
        entry = {'subject': subject, 'file': source.name, 'voiced_s': round(sum(b - a for a, b in intervals) / 1000, 2),
                 'channels': {}}
        for name, sig in channels.items():
            x = ecapa.extract_normalized(sig, intervals)
            v = encoder.embed(x)
            scores = {s: float(v @ g) for s, g in galleries.items()}
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            entry['channels'][name] = {
                'predicted': ranked[0][0], 'correct': ranked[0][0] == subject,
                'rank_of_true': [s for s, _ in ranked].index(subject) + 1,
                'cos_true': round(scores[subject], 4),
                'cos_best': round(ranked[0][1], 4),
                'runner_up': ranked[1][0], 'cos_runner_up': round(ranked[1][1], 4),
                'scores': {k: round(v_, 4) for k, v_ in ranked}}
        rows.append(entry)
        print(subject, 'front', entry['channels']['front']['predicted'],
              'top', entry['channels']['top']['predicted'], flush=True)

    front_ok = sum(1 for r in rows if r['channels']['front']['correct'])
    top_ok = sum(1 for r in rows if r['channels']['top']['correct'])
    both_ok = sum(1 for r in rows if r['channels']['front']['correct'] and r['channels']['top']['correct'])
    out = {'tag': TAG, 'gallery_subjects': sorted(galleries), 'files': rows,
           'accuracy': {'front': f'{front_ok}/{len(rows)}', 'top': f'{top_ok}/{len(rows)}',
                        'both_channels_agree_and_correct': f'{both_ok}/{len(rows)}'},
           'note': 'Closed-set over the enrolled subjects only; a stranger would still be forced to one of them.'}
    (EVAL / 'ecapa_identification.json').write_text(json.dumps(out, indent=2), encoding='utf-8')

    lines = ['# Closed-set ECAPA identification (9 enrolled subjects)', '',
             '| subject | voiced s | front predicted | cos(true) | runner-up | top predicted | cos(true) |',
             '|---|---|---|---|---|---|---|']
    for r in rows:
        f, t = r['channels']['front'], r['channels']['top']
        lines.append(f"| {r['subject']} | {r['voiced_s']} | {f['predicted']} ({'ok' if f['correct'] else 'WRONG'}) | "
                     f"{f['cos_true']:.3f} | {f['runner_up']} {f['cos_runner_up']:.3f} | "
                     f"{t['predicted']} ({'ok' if t['correct'] else 'WRONG'}) | {t['cos_true']:.3f} |")
    lines += ['', f"front {out['accuracy']['front']}, top {out['accuracy']['top']}, "
                  f"both correct {out['accuracy']['both_channels_agree_and_correct']}", '',
              out['note'], '']
    (EVAL / 'ecapa_identification.md').write_text('\n'.join(lines), encoding='utf-8')
    print('accuracy', out['accuracy'])


if __name__ == '__main__':
    main()
