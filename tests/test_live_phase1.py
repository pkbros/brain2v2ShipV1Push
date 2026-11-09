import json
from pathlib import Path
from unittest.mock import patch
from test_core import Workspace
from brain2 import artifacts, store, transcribe
from brain2.argon import ARMS


class LiveProjectionTests(Workspace):
    def test_resolved_projection_corrections_and_queue(self):
        ip, sp, paths = self.fixture()
        obj = artifacts.read(paths[0])
        s = obj['data']['segments'][0]
        s.update(owner_label='uncertain', fused_owner_label='owner', fused_status='needs_review',
                 fused_flags=['experimental_ecapa_resolution'], resolved_by='uncertain_resolved_by_ecapa_owner')
        path = artifacts.write(Path(self.temp.name) / 'v4.json', obj)
        store.index(ip, sp, [path])
        got = store.get_session('session1', ARMS[0])['segments'][0]
        self.assertEqual(got['owner_label'], 'owner')
        self.assertEqual(got['spatial_wearer_label'], 'uncertain')
        self.assertEqual(got['flags'], ['experimental_ecapa_resolution'])
        self.assertFalse(store.search('plumber', ARMS[0])['evidence_found'])
        self.assertEqual(store.review_queue(ARMS[0])['count'], 1)
        self.assertIn('--candidate A', store.review_queue(ARMS[0])['segments'][0]['approve_command'])
        store.correction('seg1', {'status': 'accepted', 'owner_label': 'other'}, ARMS[0])
        store.index(ip, sp, [path])
        self.assertEqual(store.review_queue(ARMS[0])['count'], 0)
        got = store.search('plumber', ARMS[0])['hits'][0]
        self.assertEqual(got['owner_label'], 'other')
        self.assertEqual(got['model_owner_label'], 'owner')
        self.assertEqual(got['spatial_wearer_label'], 'uncertain')
        self.assertEqual(store.clip('seg1')['source_spans'], s['source_spans'])
        self.assertIn('candidate_summary', store.list_sessions()['sessions'][0])
        self.assertIn('candidate_views', store.list_sessions(verbose=True)['sessions'][0])
        self.assertEqual(artifacts.read(path)['data']['segments'][0]['owner_label'], 'uncertain')

    def test_review_cli_and_correction_work_without_numerical_packages(self):
        import subprocess
        import sys
        self.fixture()
        store.correction('seg1', {'status': 'needs_review'}, ARMS[0])
        command = [sys.executable, '-S', '-B', 'main.py']
        result = subprocess.run(command + ['review-queue', '--candidate', 'A'], capture_output=True,
                                text=True, encoding='utf-8', check=True)
        self.assertEqual(json.loads(result.stdout)['count'], 1)
        subprocess.run(command + ['correct', 'seg1', '--label', 'other', '--status', 'accepted', '--candidate', 'A'],
                       capture_output=True, text=True, check=True)
        self.assertEqual(store.review_queue(ARMS[0])['count'], 0)

    def test_cache_only_miss_refuses_before_network_or_lock(self):
        with self.assertRaisesRegex(RuntimeError, 'cache miss'):
            transcribe.request(b'audio', 'test', paid=False)
        self.assertFalse((Path(self.temp.name) / 'calls').exists())

    def test_cached_response_reused_without_paid_permission(self):
        from brain2.artifacts import digest
        from brain2.config import get
        import hashlib
        spec = {'provider': 'vertex', 'model': get('GEMINI_MODEL', 'gemini-3.8-flash'),
                'project': get('GCP_PROJECT', 'brain2-vertex-2026'), 'location': get('GCP_LOCATION', 'global'),
                'audio_sha256': hashlib.sha256(b'audio').hexdigest(), 'prompt': 'test',
                'schema': transcribe.SCHEMA, 'temperature': 0, 'max_output_tokens': get('MAX_OUTPUT_TOKENS', 12000, int)}
        path = artifacts.write(Path(self.temp.name) / 'calls' / (digest(spec) + '.json'), {'text': 'saved'})
        self.assertEqual(transcribe.request(b'audio', 'test', paid=False), path)

    def test_directory_idempotence_and_candidate_selection(self):
        from brain2 import ingest
        folder = Path(self.temp.name)
        (folder / 'REC_test.wav').write_bytes(b'wav')
        (folder / 'REC_test.csv').write_text('csv')
        bundle = folder / 'bundle.json'
        bundle.write_text('{}')
        with patch('brain2.orchestrator.run', return_value={'run_manifest': 'manifest'}) as run:
            self.assertEqual(ingest.run(folder, bundle)['recordings'][0]['status'], 'indexed')
            self.assertEqual(ingest.run(folder, bundle)['recordings'][0]['status'], 'already_indexed')
            self.assertEqual(run.call_count, 1)
            ingest.run(folder, bundle, ARMS[0])
            self.assertEqual(run.call_count, 2)

    def test_failed_ingest_is_retryable_and_missing_pair_is_reported(self):
        from brain2 import ingest
        folder = Path(self.temp.name)
        (folder / 'REC_test.wav').write_bytes(b'wav')
        bundle = folder / 'bundle.json'
        bundle.write_text('{}')
        self.assertEqual(ingest.run(folder, bundle)['recordings'][0]['status'], 'missing_csv')
        (folder / 'REC_test.csv').write_text('csv')
        with patch('brain2.orchestrator.run', side_effect=RuntimeError('failed')):
            with self.assertRaises(RuntimeError):
                ingest.run(folder, bundle)
        with patch('brain2.orchestrator.run', return_value={'run_manifest': 'manifest'}):
            self.assertEqual(ingest.run(folder, bundle)['recordings'][0]['status'], 'indexed')
