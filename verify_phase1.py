"""Live local promotion check: real V4 orchestration, SQLite and MCP subprocess.

Uses only seven existing reviewed sources and cached transcription. Writes a new
verification artifact, never research evidence. Does not approve/correct content.
"""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
sys.dont_write_bytecode = True
from brain2.artifacts import read, write, sha_file, digest
from brain2.config import ROOT, runtime
from brain2 import store, orchestrator
from brain2.ingest import default_bundle
from brain2.argon import ARMS


def verify():
    base = runtime() / 'reviews/batch_six_20261027'
    friend = runtime() / 'reviews/REC_0008_2657_20261027'
    summary = read(base / 'evaluation_v4_ecapa_20261027/summary.json')
    protected = {str(p): sha_file(p) for p in (runtime() / 'reviews').rglob('*') if p.is_file()}
    calls = {str(p): sha_file(p) for p in (runtime() / 'calls').glob('*.json')}
    db = store.connect()
    backup = runtime() / 'backups/pre_phase1.db'
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        dest = sqlite3.connect(backup)
        db.backup(dest)
        dest.close()
    corrections = [tuple(r) for r in db.execute('SELECT * FROM correction ORDER BY id')]
    db.close()
    runs = []
    expected = {}
    for rec in summary['records']:
        name = rec['recording']
        old = read((friend if name == 'REC_0008_2657' else base / name) / 'run_manifest.json')
        source = read(old['import'])['data']['source']
        protected[source] = sha_file(source)
        protected[str(Path(source).with_suffix('.csv'))] = sha_file(Path(source).with_suffix('.csv'))
        result = orchestrator.run(source, default_bundle(), paid=False)
        runs.append(result['run_manifest'])
        for candidate, paths in result['pipelines'].items():
            arm = 'A' if candidate == ARMS[0] else 'B'
            baseline = friend / 'review_v4_ecapa_20261027' if name == 'REC_0008_2657' else base / 'evaluation_v4_ecapa_20261027' / name
            rows = [s for session in read(baseline / (arm + '.resolved.json'))['sessions'] for s in session['segments']]
            actual = [s for p in paths for s in read(p)['data']['segments']]
            assert [(s['id'], s['fused_owner_label'], s['fused_status'], s['source_spans']) for s in actual] == [
                (s['id'], s['fused_owner_label'], s['fused_status'], s['source_spans']) for s in rows]
            for p in paths:
                d = read(p)['data']
                expected.setdefault(d['session_id'], {})[candidate] = d['segments']
        print('Live V4 indexed:', name, flush=True)

    def mcp(messages):
        proc = subprocess.run([sys.executable, '-S', '-B', 'main.py', 'mcp'], cwd=ROOT,
            input=''.join(json.dumps({'jsonrpc': '2.0', 'id': i, **m}) + '\n' for i, m in enumerate(messages)),
            text=True, encoding='utf-8', capture_output=True, timeout=30, check=True)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        assert len(replies) == len(messages) and not proc.stderr, proc.stderr
        assert all('error' not in r and not r['result'].get('isError') for r in replies), replies
        return replies

    requests = [{'method': 'initialize', 'params': {'protocolVersion': '2025-11-25'}},
                {'method': 'tools/list'}, {'method': 'tools/call', 'params': {'name': 'list_sessions', 'arguments': {'limit': 100}}}]
    requests += [{'method': 'tools/call', 'params': {'name': 'get_session', 'arguments': {'session_id': sid}}} for sid in expected]
    replies = mcp(requests)
    checked = 0
    for reply, sid in zip(replies[3:], expected):
        data = json.loads(reply['result']['content'][0]['text'])
        for candidate, rows in expected[sid].items():
            got = {s['id']: s for s in data['segments'] if s['candidate'] == candidate}
            for s in rows:
                g = got[s['id']]
                assert g['source_spans'] == s['source_spans']
                assert g['spatial_wearer_label'] == s['owner_label']
                assert g['fused_decided_by'] == s['resolved_by']
                if not g.get('human_corrected_fields'):
                    assert g['owner_label'] == s['fused_owner_label'] and g['status'] == s['fused_status']
                checked += 1
    first = next(iter(expected.values()))[ARMS[0]][0]
    clips = mcp([{'method': 'tools/call', 'params': {'name': 'get_source_clip', 'arguments': {'segment_id': first['id']}}},
                 {'method': 'tools/call', 'params': {'name': 'search_sessions', 'arguments': {'query': 'hai', 'include_review': True}}}])
    assert json.loads(clips[0]['result']['content'][0]['text'])['source_spans'] == first['source_spans']
    hits = json.loads(clips[1]['result']['content'][0]['text'])['hits']
    assert hits and all(s['pipeline_version'] == 'v4-ecapa' for s in hits)
    queue = store.review_queue()
    assert queue['count'] > 0 and all('spatial_wearer_label' in s for s in queue['segments'])
    cli = subprocess.run([sys.executable, '-S', '-B', 'main.py', 'review-queue', '--candidate', 'A'],
                         cwd=ROOT, capture_output=True, text=True, encoding='utf-8', check=True)
    assert json.loads(cli.stdout)['count'] == store.review_queue(ARMS[0])['count']
    counts = store.status()['counts']
    # Re-index the exact promoted artifacts: no duplicate rows or correction loss.
    for run in runs:
        r = read(run)
        store.index(r['import'], r['sessions'], [p for paths in r['pipelines'].values() for p in paths])
    assert store.status()['counts'] == counts
    db = store.connect()
    assert [tuple(r) for r in db.execute('SELECT * FROM correction ORDER BY id')] == corrections
    db.close()
    assert all(sha_file(p) == h for p, h in protected.items())
    assert calls == {str(p): sha_file(p) for p in (runtime() / 'calls').glob('*.json')}
    report = {'runs': runs, 'counts': counts, 'checked_candidate_segments': checked,
              'review_counts': {a: store.review_queue(c)['count'] for a, c in zip(('A', 'B'), ARMS)},
              'paid_before': len(calls), 'paid_after': len(calls), 'protected_files': len(protected),
              'protected_hashes': protected, 'mcp_subprocess_verified': True, 'user_live_verified': False}
    path = write(runtime() / 'verification' / ('phase1_' + digest(report) + '.json'), report)
    print('PASS:', json.dumps({k: v for k, v in report.items() if k not in ('protected_hashes', 'runs')}))
    print('Evidence:', path)


if __name__ == '__main__':
    verify()
