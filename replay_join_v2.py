"""Offline-only v1/v2 join comparison. Does not call STT, detectors or the database.

Reads original run manifests, cached probabilities/predictions and versioned human
interpretations. Writes only new review folders and content-addressed join outputs.
"""
from copy import deepcopy
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from brain2.artifacts import read, write, sha_file, digest
from brain2.attribution import run as join
from brain2.comparison import run as compare
from brain2.config import ROOT
from export_review import export, csv_text, save_text

BATCH = ROOT / '.runtime/reviews/batch_six_20261027'
FRIEND = ROOT / '.runtime/reviews/REC_0008_2657_20261027'
BATCH_OUT = BATCH / 'evaluation_v2_20261027'
FRIEND_OUT = FRIEND / 'review_v2_20261027'
FRIEND_SCORE = FRIEND / 'evaluation_003.json'


def segments(path):
    return [s for part in read(path)['sessions'] for s in part['segments']]


def score(rows, truths):
    result = {k: 0 for k in ('scored', 'correct', 'wrong', 'uncertain', 'wearer_total',
                            'wearer_detected', 'other_total', 'false_wearer',
                            'needs_review', 'false_accepted', 'all_turns_needs_review')}
    assert len(rows) == len(truths)
    for s, truth in zip(rows, truths):
        result['all_turns_needs_review'] += s['status'] == 'needs_review'
        if truth not in ('owner', 'other'):
            continue
        result['scored'] += 1
        outcome = 'correct' if s['owner_label'] == truth else 'uncertain' if s['owner_label'] == 'uncertain' else 'wrong'
        result[outcome] += 1
        result['needs_review'] += s['status'] == 'needs_review'
        result['false_accepted'] += outcome == 'wrong' and s['status'] == 'accepted'
        result['wearer_total'] += truth == 'owner'
        result['wearer_detected'] += truth == s['owner_label'] == 'owner'
        result['other_total'] += truth == 'other'
        result['false_wearer'] += truth == 'other' and s['owner_label'] == 'owner'
    return result


def compact(result):
    return ' / '.join(str(result[k]) for k in ('correct', 'wrong', 'uncertain'))


def protected_files(specs):
    paths = set()
    for filename in ('argon.py', 'calibration.py', 'detectors.py'):
        paths.add(ROOT / 'brain2' / filename)
    paths.update((ROOT / '.runtime/models').glob('*.json'))
    paths.update((ROOT / '.runtime/calls').glob('*'))
    db = ROOT / '.runtime/brain2.db'
    if db.exists():
        paths.add(db)
    for base in (BATCH, FRIEND):
        for p in base.rglob('*'):
            if p.is_file() and not p.is_relative_to(BATCH_OUT) and not p.is_relative_to(FRIEND_OUT) and p != FRIEND_SCORE:
                paths.add(p)
    for _, base, _ in specs:
        run = read(base / 'run_manifest.json')
        for key in ('import', 'speech', 'sessions'):
            paths.add(Path(run[key]))
        for key in ('transcripts', 'comparisons'):
            paths.update(Path(p) for p in run[key])
        paths.update(Path(p) for p in run['detectors'].values())
        paths.update(Path(p) for group in run['pipelines'].values() for p in group)
        source = Path(read(run['import'])['data']['source'])
        paths.add(source)
        paths.add(source.with_suffix('.csv'))
    # Includes the original cross-wearer WAV/CSV as well as its explicit copy.
    for item in read(FRIEND / 'source_hashes.json'):
        paths.add(Path(item['source']))
        paths.add(Path(item['copy']))
    return sorted(p for p in paths if p.is_file())


def replay():
    interpretation = read(BATCH / 'evaluation_20261027/human_interpretation.json')
    for info in read(BATCH / 'evaluation_20261027/summary.json')['sources'].values():
        if sha_file(info['path']) != info['sha256']:
            raise ValueError('Human CSV changed since interpretation; reconcile labels before replay')
    specs = [(name, BATCH / name, info['turn_labels']) for name, info in interpretation['recordings'].items()]
    ftruth = read(FRIEND / 'human_labels_002.json')['turn_labels']
    specs.append(('REC_0008_2657', FRIEND, [ftruth[str(i)] for i in range(1, 18)]))
    protected = {str(p): sha_file(p) for p in protected_files(specs)}
    calls_before = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    records, flat = [], []
    for name, base, truths in specs:
        original = read(base / 'run_manifest.json')
        revised = deepcopy(original)
        target = FRIEND_OUT if base == FRIEND else BATCH_OUT / name
        revised['pipelines'] = {}
        revised['comparisons'] = []
        revised['replay'] = {'kind': 'join-v2-cached-only', 'baseline_manifest': str(base / 'run_manifest.json'),
                             'paid_calls_allowed': False, 'database_indexed': False}
        for candidate, detector in original['detectors'].items():
            revised['pipelines'][candidate] = [str(join(original['import'], t, detector, speech_path=original['speech']))
                                               for t in original['transcripts']]
        candidates = list(revised['pipelines'])
        revised['comparisons'] = [str(compare(a, b)) for a, b in zip(
            revised['pipelines'][candidates[0]], revised['pipelines'][candidates[1]])]
        manifest = write(target / 'run_manifest.json', revised)
        export(manifest, target)
        item = {'recording': name, 'folder': str(target), 'truth': truths,
                'condition': interpretation['recordings'][name]['condition'] if base != FRIEND else 'friend wearer; user walking beside',
                'metrics': {}, 'turns': []}
        maps = {}
        for arm in ('A', 'B'):
            old, new = segments(base / (arm + '.transcript.json')), segments(target / (arm + '.transcript.json'))
            assert [s['id'] for s in old] == [s['id'] for s in new]
            assert len(old) == len(truths)
            # The new weighted calculation must retain the exact old duration share.
            for a, b in zip(old, new):
                assert a['text'] == b['text'] and a['source_spans'] == b['source_spans']
                if a['owner_share'] is not None:
                    assert abs(a['owner_share'] - b['raw_owner_share']) < 1e-12
            item['metrics'][arm] = {'v1': score(old, truths), 'v2': score(new, truths)}
            maps[arm] = (old, new)
        for i, truth in enumerate(truths):
            turn = {'turn': i + 1, 'truth': truth, 'segment_id': maps['A'][0][i]['id'],
                    'text': maps['A'][0][i]['text'], 'source_spans': maps['A'][0][i]['source_spans'], 'candidates': {}}
            for arm, (old, new) in maps.items():
                a, b = old[i], new[i]
                turn['candidates'][arm] = {'v1_label': a['owner_label'], 'v2_label': b['owner_label'],
                    'v1_share': a['owner_share'], 'v2_share': b['owner_share'], 'v1_status': a['status'],
                    'v2_status': b['status'], 'v1_flags': a['flags'], 'v2_flags': b['flags'],
                    'max_vad_probability': b['max_vad_probability'], 'weight_fallback': b['weight_fallback']}
                flat.append([name, i + 1, a['id'], truth or 'setup_unknown', arm, a['text'],
                             a['owner_label'], b['owner_label'], a['owner_share'], b['owner_share'],
                             a['status'], b['status'], ';'.join(a['flags']), ';'.join(b['flags'])])
            item['turns'].append(turn)
        records.append(item)
    totals = {}
    for arm in ('A', 'B'):
        totals[arm] = {}
        for version in ('v1', 'v2'):
            totals[arm][version] = {key: sum(r['metrics'][arm][version][key] for r in records)
                                    for key in records[0]['metrics'][arm][version]}
    assert totals['A']['v1']['correct'] == 45 and totals['B']['v1']['correct'] == 47
    assert all(totals[a]['v1']['scored'] == totals[a]['v2']['scored'] == 72 for a in totals)
    calls_after = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    assert calls_before == calls_after, 'Paid cache changed during offline-only replay'
    changed = [p for p, before in protected.items() if sha_file(p) != before]
    assert not changed, changed
    result = {'join_version': 'vad-weighted-v2', 'records': records, 'totals': totals,
              'notes': ['Same reviewed development recordings; not an independent confirmation test.',
                        'Five setup-unknown, one mixed, two noise turns remain separate from the 72 speech turns.',
                        'VAD is not a target-speaker oracle; acoustic and STT residuals remain.',
                        'New low-VAD noise labels retain original words/evidence and are flagged needs_review.',
                        'No replay results were indexed into the existing MCP database.'],
              'verification': {'paid_responses_before': len(calls_before), 'paid_responses_after': len(calls_after),
                               'paid_cache_hashes': calls_after, 'protected_file_count': len(protected),
                               'protected_hashes': protected, 'all_unchanged': True,
                               'attribution_code_sha256': sha_file(ROOT / 'brain2/attribution.py')}}
    write(BATCH_OUT / 'comparison_summary.json', result)
    friend_record = next(r for r in records if r['recording'] == 'REC_0008_2657')
    write(FRIEND_SCORE, {'evaluation_version': 3, 'kind': 'v2-join-replay-on-existing-human-truth',
                          'truth_source': str(FRIEND / 'human_labels_002.json'), 'result': friend_record})
    save_text(BATCH_OUT / 'V1_VS_V2.csv', csv_text([
        ['recording', 'turn', 'segment_id', 'human_truth', 'candidate', 'transcript', 'v1_label', 'v2_label',
         'v1_raw_share', 'v2_weighted_share', 'v1_status', 'v2_status', 'v1_flags', 'v2_flags'], *flat]))
    lines = ['# V1 versus V2 — offline join replay', '',
             'A = causal detector, B = 150 ms detector. Detectors, STT and human truth are frozen.',
             'Format: correct / wrong / uncertain. No paid calls, database promotion or retraining.', '',
             '| Recording | Scored speech turns | A v1 | A v2 | B v1 | B v2 |', '|---|---:|---|---|---|---|']
    for r in records:
        m = r['metrics']
        lines.append(f'| [{r["recording"]}]({r["recording"]}/RESULTS.md) | {m["A"]["v1"]["scored"]} | '
                     f'{compact(m["A"]["v1"])} | {compact(m["A"]["v2"])} | '
                     f'{compact(m["B"]["v1"])} | {compact(m["B"]["v2"])} |')
    lines.append(f'| **Total** | **72** | **{compact(totals["A"]["v1"])}** | **{compact(totals["A"]["v2"])}** | '
                 f'**{compact(totals["B"]["v1"])}** | **{compact(totals["B"]["v2"])}** |')
    lines += ['', '## Review burden and false accepted speech labels', '',
              '| Recording | A review v1 -> v2 | B review v1 -> v2 | A false accepted v1 -> v2 | B false accepted v1 -> v2 |',
              '|---|---|---|---|---|']
    for r in records:
        m = r['metrics']
        lines.append(f'| {r["recording"]} | {m["A"]["v1"]["needs_review"]} -> {m["A"]["v2"]["needs_review"]} | '
                     f'{m["B"]["v1"]["needs_review"]} -> {m["B"]["v2"]["needs_review"]} | '
                     f'{m["A"]["v1"]["false_accepted"]} -> {m["A"]["v2"]["false_accepted"]} | '
                     f'{m["B"]["v1"]["false_accepted"]} -> {m["B"]["v2"]["false_accepted"]} |')
    lines += ['', '## Special cases (unscored cases retained)', '']
    specials = {'REC_0013_36898': [1], 'REC_0015_2710': [10, 14],
                'REC_0019_2744': list(range(1, 10)), 'REC_0020_2767': list(range(1, 6)),
                'REC_0004_2638': list(range(1, 6))}
    for r in records:
        for t in r['turns']:
            if t['turn'] not in specials.get(r['recording'], []):
                continue
            descriptions = []
            for arm, d in t['candidates'].items():
                descriptions.append(f'{arm}: {d["v1_label"]}/{d["v1_status"]} -> {d["v2_label"]}/{d["v2_status"]}, flags={d["v2_flags"]}')
            lines.append(f'- {r["recording"]} turn {t["turn"]}, truth={t["truth"]}: ' + ' | '.join(descriptions))
    lines += ['', '## Interpretation and provenance', '', *['- ' + n for n in result['notes']],
              '- Score weighting and tapering are new heuristics; there is no new calibrated confidence claim.',
              '- Full machine-readable per-turn evidence/hashes: comparison_summary.json; filterable differences: V1_VS_V2.csv.',
              '- Cross-wearer exports are in the original REC_0008 review directory under review_v2_20261027.',
              '- All original manual CSVs and evaluations stay unchanged; new blank export CSVs are not replacement truth.', '']
    # The cross-wearer files are outside this batch directory; keep its link valid.
    lines = [line.replace('(REC_0008_2657/RESULTS.md)', '(../../REC_0008_2657_20261027/review_v2_20261027/RESULTS.md)')
             if '(REC_0008_2657/RESULTS.md)' in line else line for line in lines]
    save_text(BATCH_OUT / 'SUMMARY.md', '\n'.join(lines))
    print('Speech-turn totals:', totals)
    print('Protected files unchanged:', len(protected), 'Paid responses:', len(calls_before), '->', len(calls_after))
    print('Review summary:', BATCH_OUT / 'SUMMARY.md')
    return result


if __name__ == '__main__':
    replay()
