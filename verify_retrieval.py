"""Read-only live-corpus MCP audit; no inference, corrections or paid calls."""
import json
import subprocess
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from brain2 import store
from brain2.artifacts import read, write, digest, sha_file
from brain2.config import ROOT, runtime


def verify():
    previous = sorted((runtime() / 'verification').glob('phase1_*.json'))
    if not previous:
        raise ValueError('Run verify_phase1.py first')
    protected = read(previous[-1])['protected_hashes']
    assert all(sha_file(p) == h for p, h in protected.items())
    calls = {str(p): sha_file(p) for p in (runtime() / 'calls').glob('*.json')}
    before = store.status()['counts']
    request_count = 0

    def call(name, **args):
        nonlocal request_count
        request_count += 1
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'], cwd=ROOT,
            input=json.dumps(message) + '\n', text=True, encoding='utf-8', capture_output=True, timeout=30, check=True)
        result = json.loads(p.stdout)['result']
        assert not result['isError'], result
        return json.loads(result['content'][0]['text'])

    def collect(name, key, **args):
        offset, rows = 0, []
        while True:
            r = call(name, limit=3, offset=offset, **args)
            rows.extend(r[key])
            if r['next_offset'] is None:
                assert len(rows) == r['total']
                return rows
            offset = r['next_offset']

    recordings = collect('list_recordings', 'recordings')
    sessions = collect('list_sessions', 'sessions')
    reviews = collect('list_review', 'segments')
    assert len(recordings) == before['recording'] and len(sessions) == before['session']
    assert len(reviews) == store.review_queue()['count']
    grouped_review = collect('list_review', 'segments', grouped=True)
    assert sum(len(s['candidates']) for s in grouped_review) == len(reviews)
    ids = {}
    for s in sessions:
        r = call('get_session', session_id=s['id'], grouped=True)
        assert len(r['segments']) == r['total_turns']
        assert sum(len(g['candidates']) for g in r['segments']) == r['total_candidate_rows']
        for g in r['segments']:
            ids[g['turn_id']] = g
            assert 'owner_label' not in g
    for sid, g in ids.items():
        c = call('get_source_clip', segment_id=sid)
        assert c['available'] and c['source_spans'] == g['source_spans']
        assert c['sample_rate'] == 48000 and c['channel_count'] == 2 and c['sample_width_bytes'] == 2
        assert all(p['end_ms'] <= c['source_duration_ms'] for p in c['source_spans'])
        assert c['duration_ms'] == sum(p['end_ms'] - p['start_ms'] for p in c['source_spans'])
    hits = collect('search_sessions', 'hits', query='the', include_review=True)
    grouped = collect('search_sessions', 'hits', query='the', include_review=True, grouped=True)
    assert sum(len(g['candidates']) for g in grouped) == len(hits)
    if hits:
        h = hits[0]
        scoped = call('search_sessions', query='the', include_review=True, recording_id=h['recording_id'],
                      session_id=h['session_id'], owner_label=h['owner_label'], status=h['status'],
                      from_ms=h['source_spans'][0]['start_ms'], to_ms=h['source_spans'][0]['end_ms'], limit=50)
        assert any(s['id'] == h['id'] for s in scoped['hits'])
        assert all(s['recording_id'] == h['recording_id'] and s['session_id'] == h['session_id'] and
                   s['owner_label'] == h['owner_label'] and s['status'] == h['status'] for s in scoped['hits'])
    assert call('get_status')['counts'] == before == store.status()['counts']
    assert calls == {str(p): sha_file(p) for p in (runtime() / 'calls').glob('*.json')}
    assert all(sha_file(p) == h for p, h in protected.items())
    result = {'recordings': len(recordings), 'sessions': len(sessions), 'unique_turn_clips': len(ids),
              'review_candidate_rows': len(reviews), 'review_grouped_turns': len(grouped_review),
              'search_candidate_rows_the': len(hits), 'search_grouped_turns_the': len(grouped),
              'mcp_tool_subprocess_calls': request_count, 'protected_files_unchanged': len(protected),
              'paid_before': len(calls), 'paid_after': len(calls), 'index_counts_unchanged': before}
    path = write(runtime() / 'verification' / ('retrieval_' + digest(result) + '.json'), result)
    print(json.dumps(result, indent=2))
    print('Evidence:', path)


if __name__ == '__main__':
    verify()
