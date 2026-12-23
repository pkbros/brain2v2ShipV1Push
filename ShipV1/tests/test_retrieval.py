import json
import subprocess
import sys
import wave
from pathlib import Path
from test_core import Workspace, ROOT
from brain2 import store, artifacts, mcp_server
from brain2.argon import ARMS


class RetrievalTests(Workspace):
    def setUp(self):
        super().setUp()
        self.ip, self.sp, self.paths = self.fixture()

    def test_total_offset_and_grouped_candidate_pages(self):
        a = store.search('plumber', limit=1)
        b = store.search('plumber', limit=1, offset=a['next_offset'])
        self.assertEqual(a['total'], 2)
        self.assertTrue(a['has_more'])
        self.assertFalse(b['has_more'])
        self.assertNotEqual(a['hits'][0]['candidate'], b['hits'][0]['candidate'])
        grouped = store.search('plumber', grouped=True, limit=1)
        self.assertEqual(grouped['total'], 1)
        self.assertEqual(len(grouped['hits'][0]['candidates']), 2)
        self.assertNotIn('owner_label', grouped['hits'][0])
        self.assertEqual(store.search('plumber', offset=99)['hits'], [])
        self.assertTrue(store.search('plumber', offset=99)['evidence_found'])

    def test_filters_use_corrected_label_and_review_gate(self):
        self.assertEqual(store.search('plumber', owner_label='owner')['total'], 1)
        self.assertEqual(store.search('plumber', recording_id='not-r1')['total'], 0)
        self.assertEqual(store.search('plumber', session_id='session1')['total'], 2)
        store.correction('seg1', {'owner_label': 'other', 'status': 'needs_review'}, ARMS[0])
        self.assertEqual(store.search('plumber', owner_label='owner', include_review=True)['total'], 0)
        self.assertEqual(store.search('plumber', status='needs_review')['total'], 0)
        self.assertEqual(store.search('plumber', status='needs_review', include_review=True)['total'], 1)
        self.assertEqual(store.list_review(candidate=ARMS[0])['total'], 1)
        self.assertEqual(store.list_review(recording_id='wrong')['total'], 0)

    def test_source_time_is_half_open_and_cannot_match_removed_gap(self):
        obj = artifacts.read(self.paths[0])
        obj['data']['segments'][0]['source_spans'] = [{'start_ms': 0, 'end_ms': 100}, {'start_ms': 900, 'end_ms': 1000}]
        revised = artifacts.write(Path(self.temp.name) / 'gaps.json', obj)
        store.index(self.ip, self.sp, [revised])
        self.assertEqual(store.search('plumber', candidate=ARMS[0], recording_id='r1', from_ms=100, to_ms=900)['total'], 0)
        self.assertEqual(store.search('plumber', candidate=ARMS[0], recording_id='r1', from_ms=900, to_ms=950)['total'], 1)
        with self.assertRaises(ValueError):
            store.search('plumber', from_ms=0)
        with self.assertRaises(ValueError):
            store.search('plumber', recording_id='r1', from_ms=10, to_ms=1)

    def test_empty_search_shape_and_paging_validation(self):
        normal, empty = store.search('not-found'), store.search('')
        self.assertEqual(set(normal), set(empty))
        for limit, offset in [(0, 0), (51, 0), (1, -1), (True, 0)]:
            with self.assertRaises(ValueError):
                store.search('plumber', limit=limit, offset=offset)

    def test_session_and_inventory_pagination(self):
        s = store.get_session('session1', grouped=True)
        self.assertEqual(s['total_candidate_rows'], 2)
        self.assertEqual(s['total_turns'], 1)
        self.assertEqual(len(s['segments']), 1)
        self.assertEqual(store.list_sessions(recording_id='r1')['total'], 1)
        self.assertEqual(store.list_sessions(offset=1)['sessions'], [])
        self.assertEqual(store.list_recordings()['recordings'][0]['session_count'], 1)
        with self.assertRaisesRegex(ValueError, 'list_sessions'):
            store.get_session('not-found')

    def test_clip_metadata_reads_wav_not_fixed_header_offsets(self):
        path = Path(self.temp.name) / 'source.wav'
        with wave.open(str(path), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\0' * 48000 * 4)
        c = store.clip('seg1')
        self.assertEqual(c['channel_count'], 2)
        self.assertEqual(c['sample_rate'], 48000)
        self.assertEqual(c['duration_ms'], 1000)
        self.assertEqual(c['source_duration_ms'], 1000)
        self.assertFalse(c['checksum_verified'])
        path.unlink()
        self.assertFalse(store.clip('seg1')['available'])

    def test_mcp_rejects_unknown_and_invalid_arguments(self):
        for tool, args in [('search_sessions', {'query': 'x', 'bogus': 1}),
                           ('list_review', {'offset': -1}), ('get_status', {'x': 1}),
                           ('search_sessions', {'query': 'x', 'from_ms': float('nan')}),
                           ('get_session', {'session_id': 'x', 'grouped': 1})]:
            with self.assertRaises(ValueError):
                mcp_server.call(tool, args)

    def test_no_hidden_500_match_cap(self):
        obj = artifacts.read(self.paths[0])
        s = obj['data']['segments'][0]
        obj['data']['segments'] = [{**s, 'id': f'turn{i:04d}', 'start_ms': i, 'end_ms': i + 1,
                                   'source_spans': [{'start_ms': i, 'end_ms': i + 1}]} for i in range(510)]
        path = artifacts.write(Path(self.temp.name) / 'many.json', obj)
        store.index(self.ip, self.sp, [path])
        result = store.search('plumber', candidate=ARMS[0], offset=500)
        self.assertEqual(result['total'], 510)
        self.assertEqual(len(result['hits']), 10)

    def test_new_tools_over_real_stdio_without_site_packages(self):
        store.correction('seg1', {'status': 'needs_review'}, ARMS[0])
        messages = [{'jsonrpc': '2.0', 'id': i, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}}
                    for i, (name, args) in enumerate([('list_review', {'grouped': True}),
                        ('list_recordings', {}), ('get_status', {}),
                        ('search_sessions', {'query': 'plumber', 'grouped': True}),
                        ('list_sessions', {'offset': 1}), ('get_source_clip', {'segment_id': 'seg1'})])]
        proc = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'],
            input=''.join(json.dumps(m) + '\n' for m in messages), capture_output=True, text=True, check=True)
        replies = [json.loads(line)['result'] for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), 6)
        self.assertTrue(all(not r['isError'] for r in replies))
        self.assertEqual(json.loads(replies[0]['content'][0]['text'])['total'], 1)
