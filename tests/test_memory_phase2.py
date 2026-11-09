import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from test_core import Workspace, ROOT
from brain2 import signals, memory_store as ms, store, artifacts
from brain2.argon import ARMS


class MemoryTests(Workspace):
    def setUp(self):
        super().setUp()
        self.ip, self.sp, self.paths = self.fixture()

    def extract(self, arm=0, kind='someday_task', subject='owner', content='Call the plumber', **extra):
        proposal = {'items': [{'kind': kind, 'subject': subject, 'content': content,
                               'evidence': [{'segment_id': 'seg1', 'quote': 'plumber ko call karna'}], **extra}]}
        path = artifacts.write(Path(self.temp.name) / (artifacts.digest(proposal) + '.json'), proposal)
        return signals.run('session1', ARMS[arm], path)

    def test_accepted_owner_task_and_provenance(self):
        item = ms.index(self.extract())['item_ids'][0]
        self.assertEqual(ms.list_open_tasks()['total'], 1)
        p = ms.get_item_provenance(item)
        self.assertEqual(p['status'], 'accepted')
        self.assertEqual(p['evidence'][0]['source_spans'], [{'start_ms': 0, 'end_ms': 1000}])
        self.assertEqual(p['source_turns'][0]['text'], 'kal subah plumber ko call karna')
        self.assertIsNone(p['due_date'])

    def test_trust_gate_blocks_review_uncertain_noise_and_rejected(self):
        for patch_value in ({'status': 'needs_review'}, {'owner_label': 'uncertain'},
                            {'owner_label': 'noise'}, {'status': 'rejected'}):
            store.correction('seg1', patch_value, ARMS[0])
            ms.index(self.extract())
            self.assertEqual(ms.list_open_tasks()['total'], 0)
            r = ms.list_open_tasks(include_review=True)['items']
            self.assertTrue(all(i['status'] == 'needs_review' for i in r))

    def test_noise_audibility_blocks_even_accepted_owner(self):
        obj = artifacts.read(self.paths[0])
        obj['data']['segments'][0]['audibility'] = 'noise'
        path = artifacts.write(Path(self.temp.name) / 'noise.json', obj)
        store.index(self.ip, self.sp, [path])
        ms.index(self.extract())
        self.assertEqual(ms.list_open_tasks()['total'], 0)

    def test_candidate_b_other_cannot_become_owner_task(self):
        ms.index(self.extract(arm=1))
        self.assertEqual(ms.list_open_tasks(candidate=ARMS[0], include_review=True)['total'], 0)
        self.assertEqual(ms.list_open_tasks(candidate=ARMS[1])['total'], 0)
        self.assertIn('subject_not_supported_by_speaker', ms.list_open_tasks(include_review=True)['items'][0]['trust_reasons'])

    def test_followup_requires_accepted_other_evidence(self):
        ms.index(self.extract(arm=1, kind='followup'))
        self.assertEqual(ms.list_open_tasks(candidate=ARMS[1])['total'], 1)
        ms.index(self.extract(kind='followup'))
        self.assertEqual(ms.list_open_tasks(candidate=ARMS[0])['total'], 0)

    def test_correction_immediately_hides_stale_accepted_item(self):
        item = ms.index(self.extract())['item_ids'][0]
        store.correction('seg1', {'text': 'do not call the plumber'}, ARMS[0])
        self.assertEqual(ms.list_open_tasks()['total'], 0)
        p = ms.get_item_provenance(item)
        self.assertEqual(p['status'], 'needs_review')
        self.assertIn('stale_evidence_reextract_required', p['trust_reasons'])

    def test_approval_requires_reextract_before_promotion(self):
        store.correction('seg1', {'status': 'needs_review'}, ARMS[0])
        ms.index(self.extract())
        store.correction('seg1', {'status': 'accepted'}, ARMS[0])
        self.assertEqual(ms.list_open_tasks()['total'], 0)
        ms.index(self.extract())
        self.assertEqual(ms.list_open_tasks()['total'], 1)

    def test_missing_source_after_reindex_is_not_trusted(self):
        ms.index(self.extract())
        db = store.connect()
        with db:
            db.execute('DELETE FROM segment WHERE candidate=?', (ARMS[0],))
        db.close()
        self.assertEqual(ms.list_open_tasks()['total'], 0)

    def test_idempotence_lifecycle_and_reindex_do_not_reset_done(self):
        artifact = self.extract()
        item = ms.index(artifact)['item_ids'][0]
        self.assertEqual(ms.index(artifact)['item_ids'], [item])
        self.assertEqual(ms.list_open_tasks()['total'], 1)
        ms.transition(item, 'done')
        ms.transition(item, 'done')
        ms.index(artifact)
        self.assertEqual(ms.list_open_tasks()['total'], 0)
        p = ms.get_item_provenance(item)
        self.assertEqual(p['lifecycle'], 'done')
        self.assertEqual(len(p['lifecycle_events']), 1)
        with self.assertRaises(ValueError):
            ms.transition(item, 'dismissed')

    def test_memory_search_and_candidate_separation(self):
        ms.index(self.extract(kind='semantic', content='Plumber phone plan'))
        self.assertEqual(ms.search_memories('plumber plan')['total'], 1)
        self.assertEqual(ms.search_memories('plan', candidate=ARMS[1])['total'], 0)
        self.assertEqual(ms.search_memories('')['total'], 0)
        self.assertEqual(ms.list_open_tasks()['total'], 0)

    def test_due_dates_are_never_invented(self):
        with self.assertRaises(ValueError):
            self.extract(kind='dated_task', due_date='2026-10-29', date_text='kal subah')
        # date_text must be in the QUOTED evidence, not somewhere else in the turn.
        with self.assertRaises(ValueError):
            self.extract(kind='dated_task', date_text='kal subah')
        self.assertEqual(ms.list_open_tasks(due_before='2026-11-01')['total'], 0)

    def test_bad_provenance_and_invalid_shapes_refused(self):
        source = signals.snapshot('session1', ARMS[0])
        for evidence in ([{'segment_id': 'wrong', 'quote': 'x'}], [{'segment_id': 'seg1', 'quote': 'invented'}]):
            with self.assertRaises(ValueError):
                signals.validate({'items': [{'kind': 'semantic', 'subject': 'owner', 'content': 'x', 'evidence': evidence}]}, source)
        with self.assertRaises(ValueError):
            signals.snapshot('session1', 'both')

    def test_cache_miss_does_not_call_model(self):
        with self.assertRaisesRegex(RuntimeError, 'cache miss'):
            signals.run('session1', ARMS[0])
        self.assertFalse((Path(self.temp.name) / 'signal_calls').exists())

    def test_one_review_reference_blocks_multi_turn_signal(self):
        obj = artifacts.read(self.paths[0])
        obj['data']['segments'].append({**obj['data']['segments'][0], 'id': 'seg2', 'status': 'needs_review'})
        path = artifacts.write(Path(self.temp.name) / 'multi.json', obj)
        store.index(self.ip, self.sp, [path])
        proposal = artifacts.write(Path(self.temp.name) / 'multi-proposal.json', {'items': [{
            'kind': 'someday_task', 'subject': 'owner', 'content': 'Call the plumber',
            'evidence': [{'segment_id': sid, 'quote': 'plumber ko call karna'} for sid in ('seg1', 'seg2')]}]})
        ms.index(signals.run('session1', ARMS[0], proposal))
        self.assertEqual(ms.list_open_tasks()['total'], 0)

    def test_literal_date_and_relative_date_remain_distinct(self):
        obj = artifacts.read(self.paths[0])
        obj['data']['segments'][0]['text'] = 'Call plumber tomorrow, 2026-10-29.'
        p = artifacts.write(Path(self.temp.name) / 'dated.json', obj)
        store.index(self.ip, self.sp, [p])
        source = signals.snapshot('session1', ARMS[0])
        items = signals.validate({'items': [{'kind': 'dated_task', 'subject': 'owner', 'content': 'Call plumber',
            'evidence': [{'segment_id': 'seg1', 'quote': 'Call plumber tomorrow, 2026-10-29.'}],
            'date_text': 'tomorrow', 'due_date': '2026-10-29'}]}, source)
        self.assertEqual(items[0]['due_date'], '2026-10-29')

    def test_cached_malformed_model_output_is_preserved(self):
        raw = artifacts.write(Path(self.temp.name) / 'signal_calls/raw.json', {'text': 'not-json', 'request': {'model': 'test'}})
        with patch.object(signals, 'request', return_value=raw):
            with self.assertRaises(json.JSONDecodeError):
                signals.run('session1', ARMS[0])
        self.assertEqual(artifacts.read(raw)['text'], 'not-json')

    def test_empty_extraction_has_no_fabricated_items(self):
        p = artifacts.write(Path(self.temp.name) / 'empty.json', {'items': []})
        result = ms.index(signals.run('session1', ARMS[0], p))
        self.assertEqual(result, {'item_ids': [], 'count': 0})

    def test_mcp_memory_tools_without_site_packages(self):
        item = ms.index(self.extract())['item_ids'][0]
        requests = [{'jsonrpc': '2.0', 'id': i, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}
                    for i, (name, args) in enumerate([('list_open_tasks', {}), ('search_memories', {'query': 'plumber'}),
                                                     ('get_item_provenance', {'item_id': item})])]
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'], text=True,
            input=''.join(json.dumps(r) + '\n' for r in requests), capture_output=True, check=True)
        rows = [json.loads(line)['result'] for line in p.stdout.splitlines()]
        self.assertTrue(all(not r['isError'] for r in rows))
        self.assertEqual(json.loads(rows[0]['content'][0]['text'])['total'], 1)
