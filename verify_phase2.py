"""Offline Phase 2 live-index proof using an explicitly supplied semantic proposal.

Creates two candidate-specific episodic items grounded in the user's Phase 1
listened/approved turn. No fabricated tasks, no model calls, no correction edits.
"""
import json
import sqlite3
import subprocess
import sys
sys.dont_write_bytecode = True
from brain2 import store, signals, memory_store as ms
from brain2.config import ROOT, runtime
from brain2.artifacts import read, write, sha_file, digest


def verify():
    db = store.connect()
    backup = runtime() / 'backups/pre_phase2.db'
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        dest = sqlite3.connect(backup)
        db.backup(dest)
        dest.close()
    corrections = [tuple(r) for r in db.execute('SELECT * FROM correction ORDER BY id')]
    db.close()
    phase1 = sorted((runtime() / 'verification').glob('phase1_*.json'))[-1]
    protected = read(phase1)['protected_hashes']
    assert all(sha_file(p) == h for p, h in protected.items())
    calls = {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}
    from brain2.mcp_server import CANDIDATES
    session_id, turn_id = '03673e1ba635511a3db3', '2072074d418b762d60f05276'
    source = store.get_session(session_id)
    checked = {s['candidate']: s for s in source['segments'] if s['id'] == turn_id}
    assert checked[CANDIDATES[1]]['status'] == 'accepted' and checked[CANDIDATES[1]]['owner_label'] == 'owner'
    assert checked[CANDIDATES[2]]['status'] == 'needs_review'
    proposal = write(runtime() / 'phase2/live_check/proposals.json', {'items': [{
        'kind': 'episodic', 'subject': 'owner',
        'content': 'During the recording, the owner said they were trying to speak.',
        'evidence': [{'segment_id': turn_id, 'quote': "I'm trying to speak."}]}]})
    items = {}
    for arm, candidate in zip(('A', 'B'), CANDIDATES[1:]):
        artifact = signals.run(session_id, candidate, proposal)
        first = ms.index(artifact)
        assert first == ms.index(artifact)
        items[arm] = first['item_ids'][0]

    def call(name, args):
        request = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'], cwd=ROOT,
            input=json.dumps(request) + '\n', capture_output=True, text=True, encoding='utf-8', check=True, timeout=30)
        result = json.loads(p.stdout)['result']
        assert not result['isError'], result
        return json.loads(result['content'][0]['text'])

    pa = call('get_item_provenance', {'item_id': items['A']})
    pb = call('get_item_provenance', {'item_id': items['B']})
    assert pa['status'] == 'accepted' and pb['status'] == 'needs_review'
    assert pa['evidence'][0]['source_spans'] == [{'start_ms': 5854.0, 'end_ms': 7594.0}]
    for candidate, expected in [(CANDIDATES[1], True), (CANDIDATES[2], False)]:
        result = call('search_memories', {'query': 'trying speak', 'candidate': candidate})
        assert any(i['id'] in items.values() for i in result['items']) == expected
    assert any(i['id'] == items['B'] for i in call('search_memories', {
        'query': 'trying speak', 'candidate': CANDIDATES[2], 'include_review': True})['items'])
    tasks = call('list_open_tasks', {})
    status = call('get_status', {})
    db = store.connect()
    assert corrections == [tuple(r) for r in db.execute('SELECT * FROM correction ORDER BY id')]
    db.close()
    assert all(sha_file(p) == h for p, h in protected.items())
    assert calls == {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}
    result = {'item_ids': items, 'accepted_A': pa['status'], 'review_B': pb['status'],
              'open_tasks': tasks['total'], 'memory_stores': status['memory_stores'],
              'source_recording': pa['recording_id'], 'source_spans': pa['evidence'][0]['source_spans'],
              'human_corrections_preserved': len(corrections), 'protected_files_unchanged': len(protected),
              'saved_transcription_calls': status['saved_paid_responses'],
              'saved_signal_calls': status['saved_signal_responses'],
              'semantic_provider': 'supplied-proposals; live local plumbing test, not Vertex quality evaluation',
              'user_phase2_verified': False}
    path = write(runtime() / 'verification' / ('phase2_' + digest(result) + '.json'), result)
    print(json.dumps(result, indent=2))
    print('Evidence:', path)


if __name__ == '__main__':
    verify()
