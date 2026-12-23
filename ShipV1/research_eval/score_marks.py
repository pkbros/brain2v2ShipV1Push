"""Apply human ground-truth marks to the full-pipeline output and score the variants.

Marks come from the owner reading the line tables by ear. Only lines where the owner
could actually resolve who spoke are marked; everything else stays blank and is treated
as "not a scored error" (the owner's words: the rest are either correct or too mixed to
resolve with current tech).

Variants scored:
  V1  the pipeline as it ships: ARGON, with owner-only ECAPA resolving uncertain lines
  V2  owner-only ECAPA applied to every line, but respecting its 2.5 s eligibility gate
  V3  owner-only ECAPA applied to every line with no duration gate (experiment)

ECAPA is compared against the participant's own enrollment only. No other participant
is ever involved, so `other` simply means "not this wearer".

Usage: python -B research_eval/score_marks.py
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'research_eval' / '2026-11-23-full'

# 1-based line numbers exactly as printed in each lines.md.
MARKS = {
    'sub_00012': {'owner': [10, 13], 'other': [1, 9, 14]},
    'sub_00014': {'owner': [7, 18]},
    'sub_00018': {'owner': [5, 6, 9]},
}

# Same thresholds as brain2/ecapa_resolution.py.
OWNER_TOP, OWNER_FRONT, OWNER_SHARE, OTHER_TOP = .55, .45, .40, .40
VARIANTS = ('V1_A', 'V1_B', 'V2_A', 'V2_B', 'V3_A', 'V3_B', 'V4_A', 'V4_B')


def truth_map(subject):
    m = {}
    for label, lines in MARKS.get(subject, {}).items():
        for n in lines:
            m[n] = label
    return m


def gated_verdict(row, arm):
    """What ecapa_resolution would say, already stored in the row."""
    return row[f'ecapa_owner_verdict_{arm}']


def ungated_verdict(row):
    """Owner-only test without the 2.5 s duration gate. Experiment, not the pipeline."""
    ts, fs = row['ecapa_owner_sim_top'], row['ecapa_owner_sim_front']
    if ts is None:
        return 'insufficient_evidence'
    share = row['A_owner_share']
    if ts >= OWNER_TOP and fs is not None and fs >= OWNER_FRONT and share is not None and share >= OWNER_SHARE:
        return 'owner'
    if ts < OTHER_TOP:
        return 'other'
    return 'uncertain'


def apply_variant(base, verdict):
    """ECAPA decides when it commits; otherwise the pipeline label stands."""
    if verdict in ('owner', 'other'):
        return verdict
    return base


def score(label, truth):
    """Bucket one line. Unmarked lines are assumed acceptable."""
    if label == 'uncertain':
        return 'abstained'
    if truth is None or label == truth:
        return 'correct'
    return 'wrong'


def main():
    clusters = json.loads((EVAL / 'ecapa_clusters.json').read_text(encoding='utf-8'))
    cluster_verdict = {s: {r['speaker_raw']: r['verdict'] for r in d['clusters']}
                       for s, d in clusters.items()}
    rows = []
    for subject in ('sub_00012', 'sub_00014', 'sub_00018'):
        data = json.loads((EVAL / subject / 'lines.json').read_text(encoding='utf-8'))
        tm = truth_map(subject)
        for i, r in enumerate(data['lines'], 1):
            truth = tm.get(i)
            cv = cluster_verdict.get(subject, {}).get(r['speaker_raw'], 'insufficient_evidence')
            out = {'subject': subject, 'line': i, 'start_s': r['start_s'], 'end_s': r['end_s'],
                   'speaker_raw': r['speaker_raw'], 'text': r['text'],
                   'ground_truth': truth or '',
                   'A_label': r['A_owner_label'], 'A_final': r['A_fused'],
                   'B_label': r['B_owner_label'], 'B_final': r['B_fused'],
                   'A_resolved_by': r['A_resolved_by'], 'B_resolved_by': r['B_resolved_by'],
                   'ecapa_voiced_s': r['ecapa_voiced_s'],
                   'ecapa_owner_sim_front': r['ecapa_owner_sim_front'],
                   'ecapa_owner_sim_top': r['ecapa_owner_sim_top'],
                   'ecapa_verdict_gated': r['ecapa_owner_verdict_A'],
                   'ecapa_verdict_ungated': ungated_verdict(r),
                   'ecapa_verdict_cluster': cv}
            out['V1_A'] = r['A_fused']
            out['V1_B'] = r['B_fused']
            out['V2_A'] = apply_variant(r['A_fused'], out['ecapa_verdict_gated'])
            out['V2_B'] = apply_variant(r['B_fused'], r['ecapa_owner_verdict_B'])
            out['V3_A'] = apply_variant(r['A_fused'], out['ecapa_verdict_ungated'])
            out['V3_B'] = apply_variant(r['B_fused'], out['ecapa_verdict_ungated'])
            out['V4_A'] = apply_variant(r['A_fused'], cv)
            out['V4_B'] = apply_variant(r['B_fused'], cv)
            for v in VARIANTS:
                out[f'{v}_bucket'] = score(out[v], truth)
            rows.append(out)

    with (EVAL / 'scored.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    def tally(variant, scope):
        t = {'lines': len(scope), 'correct': 0, 'wrong': 0, 'abstained': 0}
        for r in scope:
            t[r[f'{variant}_bucket']] += 1
        t['decided'] = t['lines'] - t['abstained']
        return t

    variants = VARIANTS
    report = {'policy': 'unmarked lines are not counted as errors',
              'variants': {'V1': 'pipeline as shipped (ARGON + ECAPA on uncertain only)',
                           'V2': 'owner-only ECAPA on every line, 2.5 s gate kept',
                           'V3': 'owner-only ECAPA on every line, no duration gate (experiment)',
                           'V4': 'owner-only ECAPA per speaker cluster, applied to every line of the cluster'},
              'marks': MARKS, 'per_subject': {}, 'overall': {}}
    for subject in ('sub_00012', 'sub_00014', 'sub_00018'):
        sub = [r for r in rows if r['subject'] == subject]
        report['per_subject'][subject] = {v: tally(v, sub) for v in variants}
    for v in variants:
        t = tally(v, rows)
        t['accuracy_all_lines'] = round(t['correct'] / t['lines'], 4)
        t['accuracy_decided'] = round(t['correct'] / t['decided'], 4) if t['decided'] else None
        report['overall'][v] = t
    (EVAL / 'scoring.json').write_text(json.dumps(report, indent=2), encoding='utf-8')

    lines = ['# Scoring of the marked lines', '',
             'Ground truth supplied by the owner after listening. Unmarked lines are the ones the',
             'owner left as "either correct or too mixed to resolve"; they are **not** counted as',
             'errors. `decided` accuracy ignores every `uncertain` output.', '',
             '| variant | what it is |', '|---|---|',
             '| V1 | pipeline as shipped: ARGON, owner-only ECAPA on uncertain lines only |',
             '| V2 | owner-only ECAPA on every line, 2.5 s eligibility gate kept |',
             '| V3 | owner-only ECAPA on every line, no duration gate (experiment) |',
             '| V4 | owner-only ECAPA per speaker cluster, applied to every line of that cluster |', '',
             '| subject | variant | lines | correct | wrong | abstained | accuracy (all) | accuracy (decided) |',
             '|---|---|---|---|---|---|---|---|']
    for subject in ('sub_00012', 'sub_00014', 'sub_00018'):
        for v in variants:
            t = report['per_subject'][subject][v]
            dec = t['correct'] / t['decided'] if t['decided'] else None
            lines.append(f"| {subject} | {v} | {t['lines']} | {t['correct']} | {t['wrong']} | "
                         f"{t['abstained']} | {t['correct'] / t['lines']:.1%} | "
                         f"{'n/a' if dec is None else f'{dec:.1%}'} |")
    for v in variants:
        t = report['overall'][v]
        lines.append(f"| **all** | **{v}** | {t['lines']} | {t['correct']} | {t['wrong']} | "
                     f"{t['abstained']} | **{t['accuracy_all_lines']:.1%}** | "
                     f"**{t['accuracy_decided']:.1%}** |")

    lines += ['', '## Marked lines only (the 10 lines where truth is known)', '',
              'The aggregate table above counts unmarked lines as acceptable, so a variant that fills',
              'them in looks better than it is. This table uses only the lines the owner actually',
              'resolved.', '',
              '| variant | correct | wrong | abstained |', '|---|---|---|---|']
    marked = [r for r in rows if r['ground_truth']]
    for v in variants:
        t = tally(v, marked)
        lines.append(f"| {v} | {t['correct']} | {t['wrong']} | {t['abstained']} |")

    lines += ['', '## Every line the owner marked', '',
              '`sim top` is the cosine to this participant\'s own enrollment. `gate` = the line had',
              'enough voiced audio for the pipeline rule. `cluster` is the verdict for its whole',
              'diarized speaker, which is what the shipped pipeline scores.', '',
              '| subject | # | start | spk | text | truth | sim top | gate | cluster | V1 A | V4 | V1 bucket |',
              '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        if not r['ground_truth']:
            continue
        text = (r['text'] or '').replace('|', '/')
        sim = '' if r['ecapa_owner_sim_top'] is None else f"{r['ecapa_owner_sim_top']:.3f}"
        gate = 'yes' if r['ecapa_verdict_gated'] != 'insufficient_evidence' else 'no'
        lines.append(f"| {r['subject']} | {r['line']} | {r['start_s']:.1f} | {r['speaker_raw']} | {text} | "
                     f"{r['ground_truth']} | {sim} | {gate} | {r['ecapa_verdict_cluster']} | {r['V1_A']} | "
                     f"{r['V4_A']} | {r['V1_A_bucket']} |")
    lines += ['', 'A "wrong" on both arms is one shared error, not two. "abstained" means the system',
              'said `uncertain` where the owner could still name the speaker.', '']
    (EVAL / 'SCORING.md').write_text('\n'.join(lines), encoding='utf-8')

    for v in variants:
        t = report['overall'][v]
        print(f"{v}: {t['correct']} correct, {t['wrong']} wrong, {t['abstained']} abstained "
              f"-> all {t['accuracy_all_lines']:.1%}, decided {t['accuracy_decided']:.1%}")
    print('wrote', EVAL / 'SCORING.md', 'and', EVAL / 'scored.csv')


if __name__ == '__main__':
    main()
