"""Offline research ablation: frozen V1/V2, additive V3, then registered voice.

No transcriber, detector inference, package installation, downloads or DB indexing.
Wearer evaluation and account-identity evaluation are NEVER silently conflated.
"""
from copy import deepcopy
from pathlib import Path
import sys
sys.dont_write_bytecode = True

from brain2.artifacts import read, write, sha_file
from brain2.config import ROOT
from brain2 import attribution_v3, voiceprint, voiceprint_fusion
from replay_join_v2 import BATCH, FRIEND, protected_files, segments, score, compact
from export_review import export, save_text, csv_text

OUT = BATCH / 'evaluation_v3_voiceprint_20261027'
FOUT = FRIEND / 'review_v3_voiceprint_20261027'
FSCORE = FRIEND / 'evaluation_004.json'
GALLERY = ROOT.parent / 'corpus/gallery.npz'


def as_fused(rows, channel='front'):
    return [{**s, 'owner_label': s['fusion_by_channel'][channel]['fused_owner_label'],
             'status': s['fusion_by_channel'][channel]['fused_status']} for s in rows]


def replay():
    human = read(BATCH / 'evaluation_20261027/human_interpretation.json')['recordings']
    specs = [(name, BATCH / name, value['turn_labels']) for name, value in human.items()]
    ftruth = read(FRIEND / 'human_labels_002.json')['turn_labels']
    specs.append(('REC_0008_2657', FRIEND, [ftruth[str(i)] for i in range(1, 18)]))
    paths = set(protected_files(specs))
    paths.update(p for p in (BATCH / 'evaluation_v2_20261027').rglob('*') if p.is_file())
    paths.update(p for p in (FRIEND / 'review_v2_20261027').rglob('*') if p.is_file())
    paths.add(FRIEND / 'evaluation_003.json')
    paths.update(ROOT / p for p in ('brain2/attribution.py', 'replay_join_v2.py', 'JOIN_V2_REPORT.md'))
    paths.add(GALLERY)
    enrollment = [ROOT.parent / 'corpus' / n for n in ('ENROLL_hindi_3398.wav', 'REC_0001_2749.wav', 'REC_0002_3173.wav', 'REC_0003_469205.wav')]
    paths.update(p for p in enrollment if p.exists())
    # No V3 result is an upstream protected baseline on idempotent replay.
    protected = {str(p): sha_file(p) for p in sorted(paths) if p.is_file() and not p.is_relative_to(OUT)
                 and not p.is_relative_to(FOUT) and p != FSCORE}
    calls = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    inventory = voiceprint.backend_inventory()
    write(OUT / 'backend_inventory.json', inventory)
    records, comparison_rows, cluster_rows = [], [], []
    for name, base, truths in specs:
        print('V3 + offline voice evidence:', name, flush=True)
        original = read(base / 'run_manifest.json')
        target = FOUT if base == FRIEND else OUT / name
        run = deepcopy(original)
        run['pipelines'], run['comparisons'] = {}, []
        # Voice embeddings do not consume either spatial candidate's predictions.
        voices = {t: voiceprint.run(original['import'], t, original['speech'], GALLERY) for t in original['transcripts']}
        for candidate, detector in original['detectors'].items():
            run['pipelines'][candidate] = [str(attribution_v3.run(original['import'], t, detector, original['speech']))
                                          for t in original['transcripts']]
        run['replay'] = {'kind': 'isolated-v3-spatial', 'paid_calls': False, 'indexed': False}
        rp = write(target / 'spatial/run_manifest.json', run)
        export(rp, target / 'spatial')
        fusion = {}
        candidates = list(run['pipelines'])
        # Match short names by algorithm name, not dictionary sorting order.
        from brain2.argon import ARMS
        for arm, candidate in zip(('A', 'B'), ARMS):
            fusion[arm] = [str(voiceprint_fusion.run(joined, voices[t]))
                           for joined, t in zip(run['pipelines'][candidate], original['transcripts'])]
            write(target / (arm + '.fusion.json'), {'sessions': [read(p)['data'] for p in fusion[arm]]})
        write(target / 'voiceprint_evidence.json', {'sessions': [read(p)['data'] for p in voices.values()]})
        item = {'recording': name, 'truth_wearer': truths, 'metrics': {}, 'turns': [],
                'account_truth_status': 'not independently labelled; inverse-wearer conditional analysis only' if base == FRIEND
                    else 'account equals wearer in reported worn setup; REC_0004 excluded'}
        for arm in ('A', 'B'):
            v1 = segments(base / (arm + '.transcript.json'))
            v2base = FRIEND / 'review_v2_20261027' if base == FRIEND else BATCH / 'evaluation_v2_20261027' / name
            v2 = segments(v2base / (arm + '.transcript.json'))
            v3 = segments(target / 'spatial' / (arm + '.transcript.json'))
            fused = segments(target / (arm + '.fusion.json'))
            assert [s['id'] for s in v1] == [s['id'] for s in v2] == [s['id'] for s in v3] == [s['id'] for s in fused]
            item['metrics'][arm] = {'v1_spatial': score(v1, truths), 'v2_spatial': score(v2, truths), 'v3_spatial': score(v3, truths)}
            identity_truth = [('other' if t == 'owner' else 'owner' if t == 'other' else t) for t in truths] if base == FRIEND else truths
            for channel in ('front', 'top'):
                item['metrics'][arm]['fused_' + channel + ('_conditional_account' if base == FRIEND else '_account')] = score(as_fused(fused, channel), identity_truth)
            for i, (old, two, three, f) in enumerate(zip(v1, v2, v3, fused)):
                entry = {'candidate': arm, 'turn': i + 1, 'segment_id': three['id'], 'wearer_truth': truths[i],
                         'conditional_account_truth' if base == FRIEND else 'account_truth': identity_truth[i],
                         'v1': old['owner_label'], 'v2': two['owner_label'], 'v3': three['owner_label'],
                         'v3_status': three['status'], 'v3_flags': three['flags'], 'text': three['text'],
                         'spatial_share': three['owner_share'], 'handover': three['handover_debleed_applied'],
                         'fusion': {k: f[k] for k in ('fused_owner_label', 'voiceprint_label', 'fused_decided_by', 'fused_status', 'fused_flags',
                                                     'cluster_spatial_share', 'cluster_voice_evidence', 'voiceprint_evidence', 'fusion_by_channel')}}
                item['turns'].append(entry)
                cluster = f['cluster_voice_evidence']
                sim = cluster['channels']['front']['similarity'] if cluster else None
                duration = cluster['channels']['front']['voiced_s'] if cluster else 0
                comparison_rows.append([name, i + 1, arm, truths[i] or 'setup_unknown', identity_truth[i] or 'setup_unknown',
                    item['account_truth_status'], three['text'], old['owner_label'], two['owner_label'], three['owner_label'],
                    f['fused_owner_label'], f['voiceprint_label'], sim, duration, f['cluster_spatial_share'],
                    three['status'], f['fused_status'], '|'.join(three['flags']), '|'.join(f['fused_flags'])])
        for path in voices.values():
            obj = read(path)['data']
            for speaker, c in obj['clusters'].items():
                for channel, evidence in c['channels'].items():
                    cluster_rows.append([name, obj['session_id'], speaker, channel, evidence['voiced_s'], evidence['similarity'], evidence['duration_eligible']])
        write(target / 'comparison.json', item)
        # Per-recording human-readable four-column result, with identity caveat.
        lines = ['# ' + name + ' — spatial versus registered-account experiment', '', item['account_truth_status'],
                 'A/B are independent; voice threshold rules are experimental. No automatic winner.', '',
                 '| Turn | A/B | Wearer truth | V1 spatial | V2 spatial | V3 spatial | Fused ACCOUNT hypothesis | Cluster similarity (front) |',
                 '|---|---|---|---|---|---|---|---|']
        for t in item['turns']:
            c = t['fusion']['cluster_voice_evidence']
            similarity = c['channels']['front']['similarity'] if c else None
            lines.append(f'| {t["turn"]} | {t["candidate"]} | {t["wearer_truth"]} | {t["v1"]} | {t["v2"]} | {t["v3"]} | '
                         f'{t["fusion"]["fused_owner_label"]} | {similarity} |')
        save_text(target / 'COMPARISON.md', '\n'.join(lines) + '\n')
        records.append(item)
    # Five-second diagnostic only; no cropped recording is copied/generated.
    original = read(BATCH / 'REC_0015_2710/run_manifest.json')
    probs = read(original['speech'])['data']['probabilities']
    detectors = {a: read(original['detectors'][candidate])['data'] for a, candidate in zip(('A', 'B'), ARMS)}
    source = Path(read(original['import'])['data']['source'])
    telemetry = {}
    for line in source.with_suffix('.csv').read_text(encoding='utf-8').splitlines():
        if line.startswith('F,'):
            row = line.split(',')
            telemetry[int(row[10]) // 50 - 1] = row
    from brain2.attribution import interpolate_vad
    diagnostic = [['frame', 'start_s', 'end_s', 'vad_center', 'A_margin', 'B_margin', 'diff_db', 'coherence']]
    for i in range(950, 1050):
        row = telemetry[i]
        diagnostic.append([i, i * .05, (i + 1) * .05, interpolate_vad((i + .5) * 50, probs),
            detectors['A']['scores'][i] - detectors['A']['threshold'], detectors['B']['scores'][i] - detectors['B']['threshold'], row[4], row[7]])
    save_text(OUT / 'REC_0015_47p50_52p50_diagnostic.csv', csv_text(diagnostic))
    aggregate = {}
    for arm in ('A', 'B'):
        aggregate[arm] = {}
        for scope, subset in [('all_spatial_72', records), ('same_wearer_55', records[:-1]), ('friend_wearer_17', records[-1:])]:
            keys = subset[0]['metrics'][arm].keys()
            aggregate[arm][scope] = {k: {field: sum(r['metrics'][arm][k][field] for r in subset)
                                             for field in subset[0]['metrics'][arm][k]}
                                    for k in keys if all(k in r['metrics'][arm] for r in subset)}
    gates = {}
    for arm in ('A', 'B'):
        m = aggregate[arm]['all_spatial_72']['v3_spatial']
        narration = records[0]['metrics'][arm]['v3_spatial']
        mixed = next(t for r in records if r['recording'] == 'REC_0015_2710' for t in r['turns'] if t['turn'] == 14 and t['candidate'] == arm)
        gates[arm] = {'wrong_accepted_zero': m['false_accepted'] == 0, 'false_wearer_at_most_one': m['false_wearer'] <= 1,
                      'correct_at_least_58': m['correct'] >= 58, 'wrong_at_most_four': m['wrong'] <= 4,
                      'no_wearer_recall_loss': m['wearer_detected'] >= (28 if arm == 'A' else 30),
                      'narration_nine_correct_zero_review': narration['correct'] == 9 and narration['needs_review'] == 0,
                      'mixed_turn_flagged': 'multi_utterance_merged_turn' in mixed['v3_flags'] and mixed['v3_status'] == 'needs_review'}
    unchanged = all(sha_file(p) == h for p, h in protected.items())
    calls_after = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    assert unchanged and calls_after == calls
    report = {'records': records, 'aggregate': aggregate, 'v3_predeclared_gates': gates,
              'backend_inventory': inventory, 'primary_voice_channel': 'front',
              'limitations': ['Thresholds/rules were motivated by this inspected set: development replay, not independent validation.',
                  'Physical wearer metrics and account-identity metrics are different tasks.',
                  'Friend account truth is conditional on exactly two identified human voices; no independently labelled biometric truth was supplied.',
                  'Cluster purity and biometric thresholds are uncalibrated; no competitor superiority/EER claim is verified.',
                  'Existing registered gallery used as-is (three source WAVs); ENROLL_hindi exists but was not silently added/re-enrolled.',
                  'No V3 or fusion outputs indexed into MCP.'],
              'verification': {'protected_count': len(protected), 'protected_hashes': protected,
                               'unchanged': unchanged, 'paid_before': len(calls), 'paid_after': len(calls_after)}}
    write(OUT / 'summary.json', report)
    write(FSCORE, {'kind': 'spatial-v3-and-conditional-account-experiment', 'result': records[-1],
                   'warning': report['limitations'][2]})
    save_text(OUT / 'ALL_COMPARISONS.csv', csv_text([['recording','turn','candidate','wearer_truth','account_or_conditional_truth',
        'account_truth_status','text','v1_spatial','v2_spatial','v3_spatial','fused_account_hypothesis','voiceprint_label',
        'cluster_similarity_front','cluster_voiced_s','cluster_spatial_share','spatial_status','fused_status','spatial_flags','fused_flags'], *comparison_rows]))
    save_text(OUT / 'CLUSTER_SCORES.csv', csv_text([['recording','session','speaker_raw','channel','voiced_s','similarity','duration_eligible'], *cluster_rows]))
    print('V3 spatial:', {a: aggregate[a]['all_spatial_72']['v3_spatial'] for a in ('A','B')})
    print('55 account fusion:', {a: aggregate[a]['same_wearer_55']['fused_front_account'] for a in ('A','B')})
    print('Acceptance:', gates)
    print('Integrity:', len(protected), 'protected, paid', len(calls), '->', len(calls_after))
    return report


if __name__ == '__main__':
    replay()
