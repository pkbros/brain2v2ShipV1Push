"""Unit and integration tests for Phase 5 autonomous zero-nag triage and auto-extraction."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_core import Workspace
from brain2 import artifacts, store, triage, signals, memory_store
from brain2.argon import ARMS


class Phase5TriageTests(Workspace):
    def setUp(self):
        super().setUp()
        self.ip, self.sp, self.paths = self.fixture()

    def test_autonomous_resolution_eliminates_review_queue_and_preserves_provenance(self):
        obj = artifacts.read(self.paths[0])
        seg_owner = dict(obj['data']['segments'][0])
        seg_owner.update(
            id='seg_def_owner',
            owner_label='owner',
            status='needs_review',
            flags=['speaker_boundary_or_mixed_presence', 'capture_health_unverified'],
        )
        seg_unc = dict(obj['data']['segments'][0])
        seg_unc.update(
            id='seg_uncertain_hi',
            text='I will send the deck tonight',
            owner_label='uncertain',
            status='needs_review',
            owner_share=0.72,
            cluster_spatial_share=0.68,
            flags=['uncertain_attribution'],
        )
        seg_noise = dict(obj['data']['segments'][0])
        seg_noise.update(
            id='seg_noise',
            text='shhh',
            audibility='noise',
            owner_label='noise',
            status='needs_review',
            flags=['low_vad_noise'],
        )
        obj['data']['segments'] = [seg_owner, seg_unc, seg_noise]
        p = artifacts.write(Path(self.temp.name) / 'session_mixed.json', obj)
        store.index(self.ip, self.sp, [p])

        # Before autonomous triage: all 3 are in review queue
        self.assertEqual(store.review_queue(ARMS[0])['count'], 3)

        # Apply autonomous session triage
        res = triage.apply_session_triage(session_id='session1')
        self.assertEqual(res['updated_segments'], 3)

        # After autonomous triage: 0 pending review!
        self.assertEqual(store.review_queue(ARMS[0])['count'], 0)

        # Verify resolved labels and preserved pre-triage provenance
        sess = store.get_session('session1', ARMS[0])
        by_id = {s['id']: s for s in sess['segments']}
        self.assertEqual(by_id['seg_def_owner']['owner_label'], 'owner')
        self.assertEqual(by_id['seg_def_owner']['status'], 'accepted')

        self.assertEqual(by_id['seg_uncertain_hi']['owner_label'], 'owner')
        self.assertEqual(by_id['seg_uncertain_hi']['status'], 'accepted')

        self.assertEqual(by_id['seg_noise']['owner_label'], 'noise')
        self.assertEqual(by_id['seg_noise']['status'], 'accepted')

        # Immediately searchable via MCP search without manual review!
        hits = store.search('deck', candidate=ARMS[0])
        self.assertEqual(hits['total'], 1)
        self.assertEqual(hits['hits'][0]['id'], 'seg_uncertain_hi')

    def test_on_demand_human_correction_still_overrides_auto_triage(self):
        triage.apply_session_triage(session_id='session1')
        store.correction('seg1', {'owner_label': 'other', 'status': 'accepted'}, ARMS[0])
        sess = store.get_session('session1', ARMS[0])
        seg = sess['segments'][0]
        self.assertEqual(seg['owner_label'], 'other')
        self.assertEqual(seg['decided_by'], 'human_correction')

    def test_auto_extract_session_signals_indexes_tasks_after_triage(self):
        # Put an uncertain segment into session1, triage it, then auto-extract signals
        obj = artifacts.read(self.paths[0])
        obj['data']['segments'][0].update(
            owner_label='uncertain',
            status='needs_review',
            owner_share=0.80,
            flags=['uncertain_attribution'],
        )
        p = artifacts.write(Path(self.temp.name) / 'unc_task.json', obj)
        store.index(self.ip, self.sp, [p])

        # Triage resolves it to accepted owner
        triage.apply_session_triage(session_id='session1')

        # Mock Vertex signal response with a someday_task quoting the turn
        fake_proposal = {
            'items': [{
                'kind': 'someday_task',
                'subject': 'owner',
                'content': 'Call the plumber in the morning',
                'evidence': [{'segment_id': 'seg1', 'quote': 'plumber ko call karna'}],
            }]
        }
        raw_path = artifacts.write(
            Path(self.temp.name) / 'signal_calls' / 'mock_sig.json',
            {'text': json.dumps(fake_proposal), 'request': {'model': 'gemini-3.8-flash'}}
        )
        with patch.object(signals, 'request', return_value=raw_path):
            ext = triage.auto_extract_session_signals('session1', candidates=(ARMS[0],), paid=False)
            self.assertEqual(ext[ARMS[0]]['status'], 'indexed')
            self.assertEqual(ext[ARMS[0]]['count'], 1)

        # Task is immediately accepted and open in list_open_tasks without human clicking!
        tasks = memory_store.list_open_tasks(candidate=ARMS[0])
        self.assertEqual(tasks['total'], 1)
        self.assertEqual(tasks['items'][0]['content'], 'Call the plumber in the morning')
        self.assertEqual(tasks['items'][0]['status'], 'accepted')
