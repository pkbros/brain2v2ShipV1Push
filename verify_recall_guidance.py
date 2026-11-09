"""Scripted calling-AI search workflow demonstration, NOT an agent-compliance eval.

No rephrasing/model inside MCP. Queries below are deliberately supplied variants.
"""
import json
import subprocess
import sys
sys.dont_write_bytecode = True
from brain2 import store
from brain2.config import ROOT, runtime
from brain2.artifacts import read, write, digest, sha_file


def verify():
    protected = read(sorted((runtime() / 'verification').glob('phase1_*.json'))[-1])['protected_hashes']
    assert all(sha_file(p) == h for p, h in protected.items())
    calls = {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}

    def index_snapshot():
        db = store.connect()
        try:
            return {table: digest([dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY rowid')])
                    for table in ('recording', 'session', 'segment', 'correction', 'review', 'memories', 'important_now')
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()}
        finally:
            db.close()

    before = index_snapshot()
    count = 0

    def rpc(method, params=None):
        nonlocal count
        count += 1
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'], cwd=ROOT,
            input=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}) + '\n',
            capture_output=True, text=True, encoding='utf-8', check=True, timeout=20)
        result = json.loads(p.stdout)['result']
        assert not result.get('isError'), result
        return result

    def call(name, **args):
        return json.loads(rpc('tools/call', {'name': name, 'arguments': args})['content'][0]['text'])

    initialized = rpc('initialize')
    policy = rpc('resources/read', {'uri': 'brain2://policy'})['contents'][0]['text']
    assert policy == initialized['instructions'] and 'CALLING AI' in policy
    cases = []
    for question, variants, expected_phrase in [
        ('Was there a recording with dogs barking in the background?', ['barking', 'dog', 'dogs'], 'dogs outside the window'),
        ('When was I recording in a quiet room?', ['silent', 'quiet'], 'room is silent'),
        ('Find the test where I spoke over a loud background sound.', ['loud noise', 'noise'], 'this is me talking in the loud noise')]:
        direct = call('search_sessions', query=question, grouped=True)
        hits = {}
        variant_counts = {}
        for variant in variants:
            page = call('search_sessions', query=variant, grouped=True, limit=50)
            assert not page['has_more']  # This finite fixture fits one page; no hidden truncation.
            variant_counts[variant] = page['total']
            for h in page['hits']:
                hits[h['turn_id']] = h
        sessions = {h['session_id']: call('get_session', session_id=h['session_id'], grouped=True) for h in hits.values()}
        supporting = [(s, c) for s in sessions.values() for g in s['segments'] for c in g['candidates']
                      if expected_phrase in c['text'] and c['status'] == 'accepted']
        assert supporting, question
        cases.append({'question': question, 'literal_question_total': direct['total'], 'variant_totals': variant_counts,
                      'matching_session_ids': sorted(sessions), 'support': {
                          'recording_id': supporting[0][0]['recording_id'], 'text': supporting[0][1]['text'],
                          'source_spans': supporting[0][1]['source_spans']}})
    assert cases[0]['literal_question_total'] == 0
    assert 'barking' not in cases[0]['support']['text']
    memories = call('search_memories', query='dogs')
    recordings = call('list_recordings', limit=100)
    assert not recordings['has_more']
    assert all(r['wall_start_ms'] is None for r in recordings['recordings'])
    assert before == index_snapshot()
    assert calls == {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}
    assert all(sha_file(p) == h for p, h in protected.items())
    result = {'version': initialized['serverInfo']['version'], 'scripted_cases': cases,
              'dog_memory_hits': memories['total'], 'dates_unknown': True, 'mcp_subprocess_calls': count,
              'index_content_unchanged': True, 'protected_files_unchanged': len(protected),
              'paid_responses_unchanged': True, 'evaluation_scope': 'scripted variant/context checks, not model adherence or general recall accuracy'}
    path = write(runtime() / 'verification' / ('recall_guidance_' + digest(result) + '.json'), result)
    print(json.dumps(result, indent=2))
    print('Evidence:', path)


if __name__ == '__main__':
    verify()
