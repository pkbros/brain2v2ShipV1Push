"""Integration tests for Phase 3 HTTP server API and phone simulator."""
import json
import sys
import threading
from unittest.mock import patch
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_core import Workspace, ROOT
from brain2 import server_api, store
from simulate_phone_app import PhoneClient


class ServerApiTests(Workspace):
    def setUp(self):
        super().setUp()
        # Create a real 48 kHz stereo 16-bit test WAV for audio clipping tests
        self.wav_path = Path(self.temp.name) / 'source.wav'
        with wave.open(str(self.wav_path), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\0' * 48000 * 4)  # 1 second of audio
        self.ip, self.sp, self.paths = self.fixture()

        # Start HTTP server on port 0 (OS picks a free port)
        self.server = server_api.create_server('127.0.0.1', 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = PhoneClient(f'http://127.0.0.1:{self.port}')

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        super().tearDown()

    def test_status_endpoint(self):
        st = self.client.get_status()
        self.assertTrue(st.get('ok'))
        self.assertEqual(st['counts']['recording'], 1)
        self.assertEqual(st['counts']['session'], 1)
        self.assertEqual(st['counts']['segment'], 2)
        self.assertIn('pending_review_candidate_rows', st)

    def test_review_queue_and_pagination(self):
        # seg1 is initially accepted in fixture; let's update it to needs_review for test
        store.correction('seg1', {'status': 'needs_review'}, candidate='*')
        q = self.client.get_review_queue(candidate='both', limit=10, grouped=True)
        self.assertTrue(q.get('ok'))
        self.assertEqual(q['total'], 1)
        self.assertEqual(len(q['segments']), 1)
        self.assertEqual(q['segments'][0]['turn_id'], 'seg1')
        self.assertEqual(len(q['segments'][0]['candidates']), 2)

        # Test candidate filter
        q_a = self.client.get_review_queue(candidate='A', limit=10, grouped=False)
        self.assertEqual(len(q_a['segments']), 1)
        self.assertIn('candidate', q_a['segments'][0])

    def test_clip_metadata_and_audio_streaming(self):
        # 1. Metadata JSON format
        meta = self.client.get_clip_metadata('seg1')
        self.assertTrue(meta.get('ok'))
        self.assertTrue(meta.get('available'))
        self.assertEqual(meta['sample_rate'], 48000)
        self.assertEqual(meta['channel_count'], 2)
        self.assertEqual(meta['duration_ms'], 1000)

        # 2. Trimmed playable WAV audio stream
        wav_bytes, headers = self.client.download_clip_wav('seg1')
        self.assertEqual(headers.get('Content-Type'), 'audio/wav')
        self.assertEqual(headers.get('X-Segment-Id'), 'seg1')
        self.assertEqual(headers.get('X-Duration-Ms'), '1000')
        self.assertEqual(headers.get('X-Spans-Count'), '1')
        # Validate standard WAV header
        self.assertTrue(wav_bytes.startswith(b'RIFF'))
        self.assertEqual(wav_bytes[8:12], b'WAVE')
        self.assertEqual(len(wav_bytes), 44 + 48000 * 4)

    def test_clip_missing_file_returns_404(self):
        self.wav_path.unlink()
        code, data, _ = self.client._request('GET', '/api/v1/clip/seg1')
        self.assertEqual(code, 404)
        self.assertIn('error', data)

    def test_correct_endpoint(self):
        res = self.client.correct_turn('seg1', candidate='A', label='owner', status='accepted')
        self.assertTrue(res.get('ok'))
        self.assertEqual(res['segment_id'], 'seg1')
        self.assertEqual(res['applied_patch']['owner_label'], 'owner')
        self.assertEqual(res['applied_patch']['status'], 'accepted')

        # Check DB reflects the correction
        session = store.get_session('session1', grouped=True)
        cand_a = [c for c in session['segments'][0]['candidates'] if c['candidate'] == 'argon_t8_edge_bilateral_0ms'][0]
        self.assertEqual(cand_a['owner_label'], 'owner')
        self.assertEqual(cand_a['status'], 'accepted')
        self.assertIn('owner_label', cand_a['human_corrected_fields'])

    def test_correct_invalid_payload_rejected(self):
        code, data, _ = self.client._request('POST', '/api/v1/correct', body={'segment_id': ''})
        self.assertEqual(code, 400)
        code, data, _ = self.client._request('POST', '/api/v1/correct', body={'segment_id': 'seg1', 'candidate': 'invalid'})
        self.assertEqual(code, 400)

    def test_ingest_chunk_json_and_wall_clock(self):
        chunk_wav = Path(self.temp.name) / 'REC_test_chunk.wav'
        with wave.open(str(chunk_wav), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\0' * 48000 * 4)  # 1 second

        phone_wall_time = 1730304000000
        with patch('brain2.orchestrator.run', return_value={'run_manifest': 'test_manifest', 'pipeline_version': 'v4-ecapa'}):
            res = self.client.upload_chunk(chunk_wav, wall_start_ms=phone_wall_time)
            self.assertTrue(res.get('ok'))
            self.assertEqual(res['status'], 'indexed')
            self.assertEqual(res['wall_start_ms'], phone_wall_time)
            self.assertEqual(res['run_manifest'], 'test_manifest')

            # Second call: deduplication / already_indexed
            res2 = self.client.upload_chunk(chunk_wav, wall_start_ms=phone_wall_time)
            self.assertTrue(res2.get('ok'))
            self.assertEqual(res2['status'], 'already_indexed')

    def test_ingest_chunk_multipart(self):
        chunk_wav = Path(self.temp.name) / 'REC_test_multipart.wav'
        with wave.open(str(chunk_wav), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\0' * 48000 * 4)

        phone_wall_time = 1730304000123
        with patch('brain2.orchestrator.run', return_value={'run_manifest': 'mp_manifest', 'pipeline_version': 'v4-ecapa'}):
            res = self.client.upload_chunk_multipart(chunk_wav, wall_start_ms=phone_wall_time)
            self.assertTrue(res.get('ok'))
            self.assertEqual(res['status'], 'indexed')
            self.assertEqual(res['wall_start_ms'], phone_wall_time)
            self.assertEqual(res['run_manifest'], 'mp_manifest')

    def test_cors_options_preflight(self):
        code, _, headers = self.client._request('OPTIONS', '/api/v1/status')
        self.assertEqual(code, 204)
        self.assertEqual(headers.get('Access-Control-Allow-Origin'), '*')
        self.assertIn('GET', headers.get('Access-Control-Allow-Methods', ''))
