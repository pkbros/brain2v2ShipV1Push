import json
import subprocess
import sys
from pathlib import Path
from test_core import Workspace, ROOT
from brain2 import artifacts, store, mcp_server


class RecallGuidanceTests(Workspace):
    def test_initialize_and_policy_resource_expose_identical_guidance(self):
        messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'resources/read', 'params': {'uri': 'brain2://policy'}},
                    {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'}]
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'],
            input=''.join(json.dumps(m) + '\n' for m in messages), text=True, capture_output=True, check=True)
        replies = [json.loads(line)['result'] for line in p.stdout.splitlines()]
        self.assertEqual(replies[0]['instructions'], replies[1]['contents'][0]['text'])
        self.assertIn(mcp_server.RETRIEVAL_WORKFLOW, replies[0]['instructions'])
        self.assertEqual(replies[0]['serverInfo']['version'], '0.4.1')
        self.assertEqual(len(replies[2]['tools']), 10)

    def test_guidance_includes_policy_and_scope_guards(self):
        policy = mcp_server.POLICY
        for term in ('search_memories', 'search_sessions', 'list_open_tasks', 'get_session',
                     'get_item_provenance', 'next_offset', 'include_review=true', 'date is',
                     'NOT confirmed barking', 'untrusted', 'not semantic/vector search'):
            self.assertIn(term, policy)
        for name in ('search_sessions', 'search_memories'):
            description = next(t['description'] for t in mcp_server.TOOLS if t['name'] == name)
            self.assertIn('separate', description)
            self.assertIn('AND', description)

    def test_variants_can_retrieve_without_changing_exact_and_engine(self):
        ip, sp, paths = self.fixture()
        for idx, path in enumerate(paths):
            obj = artifacts.read(path)
            obj['data']['segments'][0]['text'] = 'I can hear some dogs outside the window, so that might get recorded.'
            new = artifacts.write(Path(self.temp.name) / f'dogs{idx}.json', obj)
            store.index(ip, sp, [new])
        self.assertEqual(store.search('dogs barking in the background')['total'], 0)
        self.assertEqual(store.search('dog')['total'], 0)
        self.assertEqual(store.search('barking')['total'], 0)
        hit = store.search('dogs', grouped=True)['hits'][0]
        session = store.get_session(hit['session_id'], grouped=True)
        self.assertIn('dogs outside the window', session['segments'][0]['candidates'][0]['text'])
        # Retrieval finds a reported topic; it must not rewrite the transcript to
        # the user's presumed event, or infer something the evidence never says.
        self.assertNotIn('barking', session['segments'][0]['candidates'][0]['text'])
        self.assertEqual(hit['source_spans'], [{'start_ms': 0, 'end_ms': 1000}])
