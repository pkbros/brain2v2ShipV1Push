"""V4 offline uncertain-only ECAPA experiment, with separate all-cluster diagnostics.

No V1/V2/V3 outputs are modified and no cloud/default-pipeline/MCP path is invoked.
"""
from copy import deepcopy
from pathlib import Path
import sys
sys.dont_write_bytecode = True
from brain2.artifacts import read, write, sha_file
from brain2.config import ROOT
from brain2 import attribution_v4, ecapa_enrollment, ecapa_voiceprint, ecapa_resolution
from brain2.ecapa import Encoder, CHECKPOINT
from replay_join_v2 import BATCH, FRIEND, segments, score, compact
from export_review import export, save_text, csv_text

OUT = BATCH / 'evaluation_v4_ecapa_20261027'
FOUT = FRIEND / 'review_v4_ecapa_20261027'
FSCORE = FRIEND / 'evaluation_005.json'
V3 = BATCH / 'evaluation_v3_voiceprint_20261027'
V3F = FRIEND / 'review_v3_voiceprint_20261027'


def resolved_rows(rows):
    return [{**s, 'owner_label': s['fused_owner_label'], 'status': s['fused_status']} for s in rows]


def replay():
    # Build only if absent; content-addressed cached registration is otherwise reused.
    gallery, gallery_artifact = ecapa_enrollment.build()
    prior = read(V3 / 'summary.json')
    protected = dict(prior['verification']['protected_hashes'])
    for base in (V3, V3F):
        protected.update({str(p): sha_file(p) for p in base.rglob('*') if p.is_file()})
    for p in [FRIEND / 'evaluation_004.json', CHECKPOINT, gallery, gallery.with_suffix('.json'),
              gallery_artifact, ROOT / 'brain2/attribution_v3.py', ROOT / 'brain2/voiceprint.py',
              ROOT / 'brain2/voiceprint_fusion.py', ROOT / 'replay_join_v3_voiceprint.py',
              ROOT / 'JOIN_V3_VOICEPRINT_REPORT.md', ROOT.parent / 'corpus/gallery_ecapa2.npz']:
        protected[str(p)] = sha_file(p)
    for n in ecapa_enrollment.NAMES:
        mask = (ROOT.parent / 'corpus' / n).with_suffix('.silero.json')
        if mask.exists():
            protected[str(mask)] = sha_file(mask)
    assert all(sha_file(p) == h for p, h in protected.items())
    calls = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    model = Encoder()
    records, comparisons, clusters = [], [], []
    from brain2.argon import ARMS
    for previous in prior['records']:
        name = previous['recording']
        friend = name == 'REC_0008_2657'
        base = FRIEND if friend else BATCH / name
        source_v3 = V3F if friend else V3 / name
        target = FOUT if friend else OUT / name
        original = read(base / 'run_manifest.json')
        v3run = read(source_v3 / 'spatial/run_manifest.json')
        newrun = deepcopy(v3run)
        newrun['pipelines'], newrun['comparisons'] = {}, []
        for candidate, paths in v3run['pipelines'].items():
            newrun['pipelines'][candidate] = [str(attribution_v4.run(p)) for p in paths]
        newrun['replay'] = {'kind': 'v4-pause-guard-only', 'indexed': False, 'paid_calls': False}
        rp = write(target / 'spatial/run_manifest.json', newrun)
        export(rp, target / 'spatial')
        diagnostics = {}
        # Operational path requests only speakers needed for eligible, unblocked
        # decisions. No scores are consumed for locked owner or long-other labels.
        resolved = {}
        request_counts = {}
        for arm, candidate in zip(('A', 'B'), ARMS):
            resolved[arm] = []
            request_counts[arm] = 0
            for joined, t in zip(newrun['pipelines'][candidate], original['transcripts']):
                data = read(joined)['data']
                selected = {s['speaker_raw'] for s in data['segments'] if ecapa_resolution.eligible(s)
                            and 'overlapping_segment_timestamp' not in s['flags']}
                vp = ecapa_voiceprint.run(original['import'], t, original['speech'], gallery, selected, model)
                request_counts[arm] += len(selected)
                resolved[arm].append(str(ecapa_resolution.run(joined, vp)))
            write(target / (arm + '.resolved.json'), {'sessions': [read(p)['data'] for p in resolved[arm]]})
        # Separate requested research control: all clusters, including locked ones,
        # for backend comparison. Not passed back to the resolver.
        for t in original['transcripts']:
            vp = ecapa_voiceprint.run(original['import'], t, original['speech'], gallery, None, model)
            diagnostic = read(vp)['data']
            diagnostics[diagnostic['session_id']] = diagnostic
        write(target / 'all_cluster_diagnostics.json', {'scope': 'research-only; not consumed for locked decisions',
                                                       'sessions': list(diagnostics.values())})
        truths = previous['truth_wearer']
        account_truth = [('other' if x == 'owner' else 'owner' if x == 'other' else x) for x in truths] if friend else truths
        item = {'recording': name, 'truth_wearer': truths, 'metrics': {}, 'turns': [],
                'account_scope': 'conditional two-speaker identity mapping, not independently labelled' if friend else
                    'wearer=registered account user in reported setup; REC_0004 excluded',
                'operational_cluster_requests': request_counts}
        for arm in ('A', 'B'):
            v3 = segments(source_v3 / 'spatial' / (arm + '.transcript.json'))
            v4 = segments(target / 'spatial' / (arm + '.transcript.json'))
            rows = segments(target / (arm + '.resolved.json'))
            assert [s['id'] for s in v3] == [s['id'] for s in v4] == [s['id'] for s in rows]
            assert [s['owner_label'] for s in v3] == [s['owner_label'] for s in v4]
            for s in rows:
                if not ecapa_resolution.eligible(s):
                    assert s['fused_owner_label'] == s['owner_label'] and s['ecapa_cluster_evidence'] is None
            item['metrics'][arm] = {'v3_spatial': score(v3, truths), 'v4_spatial_pause': score(v4, truths),
                                    'resolved_vs_wearer_descriptive': score(resolved_rows(rows), truths),
                                    'resolved_account_conditional' if friend else 'resolved_account': score(resolved_rows(rows), account_truth)}
            for idx, (old, spatial, row) in enumerate(zip(v3, v4, rows)):
                d = row['ecapa_cluster_evidence']
                top = d['channels']['top']['similarity'] if d else None
                front = d['channels']['front']['similarity'] if d else None
                turn = {'candidate': arm, 'turn': idx + 1, 'segment_id': row['id'],
                        'wearer_truth': truths[idx], 'account_or_conditional_truth': account_truth[idx],
                        'spatial_v3': old['owner_label'], 'spatial_v4': spatial['owner_label'],
                        'resolved_label': row['fused_owner_label'], 'resolution_eligible': row['resolution_eligible'],
                        'resolved_by': row['resolved_by'], 'top': top, 'front': front,
                        'spatial_flags_v3': old['flags'], 'spatial_flags_v4': spatial['flags'],
                        'resolved_flags': row['fused_flags'], 'status': row['fused_status'], 'text': row['text']}
                item['turns'].append(turn)
                comparisons.append([name, idx + 1, arm, truths[idx] or 'setup_unknown', account_truth[idx] or 'setup_unknown',
                    item['account_scope'], row['text'], old['owner_label'], spatial['owner_label'], row['fused_owner_label'],
                    row['resolution_eligible'], row['resolved_by'], top, front, spatial['status'], row['fused_status'], '|'.join(row['fused_flags'])])
        old_voice = {s['session_id']: s for s in read(source_v3 / 'voiceprint_evidence.json')['sessions']}
        for sid, data in diagnostics.items():
            for speaker, c in data['clusters'].items():
                old = old_voice[sid]['clusters'].get(speaker)
                clusters.append([name, sid, speaker, c['channels']['top']['voiced_s'],
                    old['channels']['front']['similarity'] if old else None, old['channels']['top']['similarity'] if old else None,
                    c['channels']['front']['similarity'], c['channels']['top']['similarity'], 'offline diagnostic, not locked-label inference'])
        write(target / 'comparison.json', item)
        lines = ['# ' + name + ' — uncertain-only ECAPA resolution', '', item['account_scope'],
                 'Locked spatial labels are not biometric verification. All-cluster diagnostics are separate.', '',
                 '| Turn | A/B | Wearer truth | V3 spatial | V4 pause guard | Resolver label (wearer=account assumption) | Applied rule |',
                 '|---|---|---|---|---|---|---|']
        for t in item['turns']:
            lines.append(f'| {t["turn"]} | {t["candidate"]} | {t["wearer_truth"]} | {t["spatial_v3"]} | '
                         f'{t["spatial_v4"]} | {t["resolved_label"]} | {t["resolved_by"]} |')
        save_text(target / 'COMPARISON.md', '\n'.join(lines) + '\n')
        records.append(item)
        print('V4 completed:', name, flush=True)
    aggregate = {}
    for arm in ('A', 'B'):
        aggregate[arm] = {}
        for scope, subset in [('all_spatial_72', records), ('same_wearer_55', records[:-1]), ('friend_17', records[-1:])]:
            aggregate[arm][scope] = {key: {field: sum(r['metrics'][arm][key][field] for r in subset)
                                                  for field in subset[0]['metrics'][arm][key]}
                                     for key in subset[0]['metrics'][arm] if all(key in r['metrics'][arm] for r in subset)}
    after = {p.name: sha_file(p) for p in (ROOT / '.runtime/calls').glob('*') if p.is_file()}
    assert after == calls and all(sha_file(p) == h for p, h in protected.items())
    report = {'records': records, 'aggregate': aggregate, 'registration': read(gallery_artifact)['data'],
              'gallery_path': str(gallery), 'gallery_sha256': sha_file(gallery),
              'limitations': ['Retrospective development experiment; thresholds were chosen after inspecting these recordings.',
                  'Backend, normalization, enrollment, channel and fusion policy change together; causal attribution to volume alone is unsupported.',
                  'Only eligible cluster requests feed decisions. All-cluster scores are a separately labelled offline comparison.',
                  'Unchanged confident physical-wearer labels are not registered-account identity on a borrowed pendant.',
                  'Gain invariance tests use unclipped waveform multiplication, not added noise, real distance changes or clipping recovery.'],
              'verification': {'protected_count': len(protected), 'protected_hashes': protected, 'all_unchanged': True,
                               'paid_before': len(calls), 'paid_after': len(after), 'checkpoint': model.metadata}}
    write(OUT / 'summary.json', report)
    write(FSCORE, {'kind': 'v4-uncertain-only-ecapa', 'result': records[-1], 'warning': records[-1]['account_scope']})
    save_text(OUT / 'ALL_COMPARISONS.csv', csv_text([['recording','turn','candidate','wearer_truth','account_or_conditional_truth',
        'account_scope','text','spatial_v3','spatial_v4_pause','resolved_assuming_account_wearer','eligible','rule',
        'operational_top_similarity','operational_front_similarity','spatial_status','resolved_status','resolved_flags'], *comparisons]))
    save_text(OUT / 'CLUSTER_SIMILARITIES.csv', csv_text([['recording','session','speaker','voiced_s',
        'resemblyzer_front','resemblyzer_top','ecapa_front','ecapa_top','scope'], *clusters]))
    print('Same-wearer resolution:', {a: aggregate[a]['same_wearer_55']['resolved_account'] for a in ('A','B')})
    print('Friend conditional account:', {a: aggregate[a]['friend_17']['resolved_account_conditional'] for a in ('A','B')})
    print('Protected:', len(protected), 'Paid:', len(calls), '->', len(after))
    return report


if __name__ == '__main__':
    replay()
