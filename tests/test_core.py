import ast
import copy
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from brain2 import artifacts, sessions, store
from brain2.attribution import evidence
from brain2.speech import spans_from_probabilities


class Workspace(unittest.TestCase):
    def setUp(self):
        (ROOT / '.runtime' / 'tests').mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / '.runtime' / 'tests')
        self.env = patch.dict(os.environ, {'SHIPV1_RUNTIME': self.temp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def fixture(self):
        from brain2.argon import ARMS
        rec = {'recording_id': 'r1', 'source': str(Path(self.temp.name) / 'source.wav')}
        ss = {'id': 'session1', 'context_group': 'g1', 'part_index': 0, 'part_count': 1,
              'start_ms': 0, 'end_ms': 1000}
        segment = {'id': 'seg1', 'text': 'kal subah plumber ko call karna',
                   'audibility': 'clear', 'owner_label': 'owner', 'owner_share': .9,
                   'start_ms': 0, 'end_ms': 1000, 'source_spans': [{'start_ms': 0, 'end_ms': 1000}],
                   'status': 'accepted', 'flags': []}
        ip = artifacts.write(Path(self.temp.name) / 'import.json', {'data': rec})
        sp = artifacts.write(Path(self.temp.name) / 'sessions.json', {'data': {'sessions': [ss]}})
        paths = []
        for i, arm in enumerate(ARMS):
            paths.append(artifacts.write(Path(self.temp.name) / f'joined{i}.json',
                {'data': {'recording_id': 'r1', 'session_id': ss['id'], 'candidate': arm,
                          'segments': [{**segment, 'owner_label': 'owner' if i == 0 else 'other'}]}}))
        store.index(ip, sp, paths)
        return ip, sp, paths


class SessionTests(unittest.TestCase):
    def test_30_minute_gap_cannot_stitch_context(self):
        spans = [{'start_ms': 0, 'end_ms': 5000}, {'start_ms': 1805000, 'end_ms': 1810000}]
        output = sessions.separate(spans, 'recording')
        self.assertEqual(len(output), 2)
        self.assertNotEqual(output[0]['context_group'], output[1]['context_group'])
        self.assertEqual(output[1]['maps'][0]['merged_start_ms'], 0)

    def test_short_session_never_folds_across_long_gap(self):
        out = sessions.separate([{'start_ms': 0, 'end_ms': 200},
                                {'start_ms': 30000, 'end_ms': 30500}], 'r')
        self.assertEqual(len(out), 2)

    def test_continuous_conversation_cap_preserves_group(self):
        out = sessions.separate([{'start_ms': 0, 'end_ms': 2500}], 'r', cap_ms=1000)
        self.assertEqual(len(out), 3)
        self.assertEqual(len({s['context_group'] for s in out}), 1)
        self.assertEqual([s['part_index'] for s in out], [0, 1, 2])

    def test_piecewise_map_excludes_stripped_pause(self):
        s = sessions.separate([{'start_ms': 1000, 'end_ms': 2000},
                               {'start_ms': 6000, 'end_ms': 7000}], 'r')[0]
        self.assertEqual(sessions.source_spans(s, 500, 1500),
                         [{'start_ms': 1500, 'end_ms': 2000}, {'start_ms': 6000, 'end_ms': 6500}])

    def test_invalid_time_rejected(self):
        s = sessions.separate([{'start_ms': 0, 'end_ms': 1000}], 'r')[0]
        for lo, hi in [(-1, 1), (0, 1001), (float('nan'), 5), (20, 10)]:
            with self.assertRaises(ValueError):
                sessions.source_spans(s, lo, hi)

    def test_input_spans_not_mutated(self):
        x = [{'start_ms': 0, 'end_ms': 2500}]
        before = copy.deepcopy(x)
        sessions.separate(x, 'r', cap_ms=1000)
        self.assertEqual(x, before)


class AudioTests(Workspace):
    def test_changed_source_refused(self):
        from brain2.audio import require_source
        p = Path(self.temp.name) / 'source.bin'
        p.write_bytes(b'original')
        rec = {'source': str(p), 'sha256': artifacts.sha_file(p)}
        p.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            require_source(rec)

    def test_partial_final_frame_is_explicit(self):
        from brain2.audio import validate_telemetry
        p = Path(self.temp.name) / 'telemetry.csv'
        p.write_text('F,1,0,0,0,0,0,0,0,1,50,0\nF,2,0,0,0,0,0,0,0,1,100,0\n')
        result = validate_telemetry(p, 3000)
        self.assertEqual(result['status'], 'validated_partial_tail')
        self.assertEqual(result['partial_tail_ms'], 12.5)

    def test_drop_and_timing_mismatch_rejected(self):
        from brain2.audio import validate_telemetry
        p = Path(self.temp.name) / 'telemetry.csv'
        for row in ['F,1,0,0,0,0,0,0,0,1,50,1', 'F,1,0,0,0,0,0,0,0,1,100,0']:
            p.write_text(row)
            with self.assertRaises(ValueError):
                validate_telemetry(p, 2400)

    def test_import_does_not_copy_or_modify_source(self):
        from brain2.audio import import_recording
        p = Path(self.temp.name) / 'input.wav'
        with wave.open(str(p), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', 'none'))
            w.writeframes(b'\0' * 9600)
        before = artifacts.sha_file(p)
        result = artifacts.read(import_recording(p))
        self.assertEqual(result['data']['sha256'], before)
        self.assertEqual(artifacts.sha_file(p), before)
        self.assertEqual(result['data']['telemetry']['status'], 'missing')


class VadTests(unittest.TestCase):
    settings = {'enter': .5, 'exit': .2, 'low': .15, 'pad_ms': 0, 'merge_ms': 0}

    def test_uncertain_and_short_speech_retained(self):
        spans = spans_from_probabilities([0, .16, 0], 96, self.settings)
        self.assertEqual(spans, [{'start_ms': 32, 'end_ms': 64, 'tier': 'uncertain'}])

    def test_hysteresis(self):
        spans = spans_from_probabilities([.8, .25, .1], 96, self.settings)
        self.assertEqual(spans, [{'start_ms': 0, 'end_ms': 64, 'tier': 'confident'}])


class EvidenceTests(unittest.TestCase):
    settings = {'min_coverage': .9, 'owner_share': .65, 'other_share': .35}

    def test_removed_gap_not_used_as_evidence(self):
        s = {'audibility': 'clear', 'source_spans': [{'start_ms': 0, 'end_ms': 50},
                                                   {'start_ms': 150, 'end_ms': 200}]}
        r = evidence(s, {'scores': [1, -1, -1, 1], 'threshold': 0}, self.settings)
        self.assertEqual(r['owner_share'], 1.)
        self.assertEqual(r['owner_label'], 'owner')

    def test_insufficient_coverage_abstains(self):
        s = {'audibility': 'clear', 'source_spans': [{'start_ms': 0, 'end_ms': 1000}]}
        r = evidence(s, {'scores': [1], 'threshold': 0}, self.settings)
        self.assertEqual(r['owner_label'], 'uncertain')

    def test_mixed_presence_is_not_claimed_as_overlap(self):
        s = {'audibility': 'clear', 'source_spans': [{'start_ms': 0, 'end_ms': 100}]}
        r = evidence(s, {'scores': [1, -1], 'threshold': 0}, self.settings)
        self.assertEqual(r['owner_label'], 'uncertain')
        self.assertIn('speaker_boundary_or_mixed_presence', r['flags'])


class StoreTests(Workspace):
    def test_old_session_projection_retired_on_resegmentation(self):
        ip, sp, paths = self.fixture()
        revised_session = artifacts.read(sp)
        revised_session['data']['sessions'][0]['id'] = 'session2'
        sp2 = artifacts.write(Path(self.temp.name) / 'sessions2.json', revised_session)
        revised = []
        for i, path in enumerate(paths):
            data = artifacts.read(path)
            data['data']['session_id'] = 'session2'
            revised.append(artifacts.write(Path(self.temp.name) / f'revised{i}.json', data))
        store.index(ip, sp2, revised)
        self.assertEqual([s['id'] for s in store.list_sessions()['sessions']], ['session2'])
        self.assertEqual(len(store.search('plumber')['hits']), 2)

    def test_candidate_specific_correction_does_not_change_peer(self):
        from brain2.argon import ARMS
        self.fixture()
        store.correction('seg1', {'owner_label': 'overlap'}, ARMS[0])
        hits = store.search('plumber')['hits']
        self.assertEqual({s['candidate']: s['owner_label'] for s in hits},
                         {ARMS[0]: 'overlap', ARMS[1]: 'other'})

    def test_mismatched_index_provenance_rejected(self):
        ip, sp, joined = self.fixture()
        bad = artifacts.write(Path(self.temp.name) / 'bad.json', {'data': {
            'recording_id': 'different', 'session_id': 'session1', 'candidate': 'A', 'segments': []}})
        with self.assertRaises(ValueError):
            store.index(ip, sp, [bad])

    def test_two_candidate_results_remain_separate(self):
        self.fixture()
        hits = store.search('plumber')['hits']
        self.assertEqual(len(hits), 2)
        self.assertEqual({s['owner_label'] for s in hits}, {'owner', 'other'})
        self.assertEqual(store.get_session('session1')['manual_comparison']['verdict'], 'not_evaluated')

    def test_rerun_is_idempotent(self):
        args = self.fixture()
        store.index(*args)
        self.assertEqual(len(store.search('plumber')['hits']), 2)

    def test_corrections_survive_reindex(self):
        args = self.fixture()
        store.correction('seg1', {'text': 'corrected electrician', 'owner_label': 'other'})
        store.index(*args)
        self.assertEqual(len(store.search('electrician')['hits']), 2)
        self.assertEqual(store.search('plumber')['hits'], [])
        self.assertTrue(all(s['owner_label'] == 'other' for s in store.search('electrician')['hits']))
        self.assertTrue(all(s['decided_by'] == 'human_correction' for s in store.search('electrician')['hits']))

    def test_review_excluded_by_default(self):
        self.fixture()
        store.correction('seg1', {'status': 'needs_review'})
        self.assertEqual(store.search('plumber')['hits'], [])
        self.assertEqual(len(store.search('plumber', include_review=True)['hits']), 2)

    def test_rejected_not_returned_as_memory(self):
        self.fixture()
        store.correction('seg1', {'status': 'rejected'})
        self.assertEqual(store.search('plumber', include_review=True)['hits'], [])

    def test_manual_comparison_only(self):
        self.fixture()
        store.manual_comparison('session1', 'tie', 'both wrong near the boundary')
        self.assertEqual(store.get_session('session1')['manual_comparison']['verdict'], 'tie')

    def test_fts_query_escaped(self):
        self.fixture()
        self.assertEqual(store.search('" OR * NOT (') ['hits'], [])

    def test_no_record_is_explicit(self):
        self.fixture()
        self.assertFalse(store.search('secret password')['evidence_found'])


class ArtifactTests(Workspace):
    def test_immutable_artifact(self):
        p = Path(self.temp.name) / 'x.json'
        artifacts.write(p, {'a': 1})
        artifacts.write(p, {'a': 1})
        with self.assertRaises(ValueError):
            artifacts.write(p, {'a': 2})

    def test_outside_write_refused(self):
        with self.assertRaises(ValueError):
            artifacts.write(ROOT.parent / 'not-authorized.json', {})

    def test_runtime_escape_refused(self):
        from brain2.config import runtime
        with patch.dict(os.environ, {'SHIPV1_RUNTIME': str(ROOT.parent)}):
            with self.assertRaises(ValueError):
                runtime()


class McpTests(Workspace):
    def test_mcp_starts_without_site_packages(self):
        request = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}
        p = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'main.py'), 'mcp'],
                           input=json.dumps(request) + '\n', text=True, encoding='utf-8',
                           capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(json.loads(p.stdout)['result']['tools']), 10)

    def test_real_stdio_handshake_and_search(self):
        self.fixture()
        messages = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-11-25'}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
             'params': {'name': 'search_sessions', 'arguments': {'query': 'plumber'}}},
            {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
             'params': {'name': 'search_sessions', 'arguments': {'query': 'unrecorded password'}}},
            {'jsonrpc': '2.0', 'id': 5, 'method': 'resources/read', 'params': {'uri': 'brain2://policy'}},
        ]
        p = subprocess.run([sys.executable, '-B', str(ROOT / 'main.py'), 'mcp'],
                           input='\n'.join(json.dumps(m) for m in messages) + '\n',
                           text=True, encoding='utf-8', capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        results = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(len(results), 5)
        self.assertEqual(len(results[1]['result']['tools']), 10)
        hits = json.loads(results[2]['result']['content'][0]['text'])['hits']
        self.assertEqual(len(hits), 2)
        self.assertTrue(all(s['citation']['source_spans'] for s in hits))
        self.assertFalse(json.loads(results[3]['result']['content'][0]['text'])['evidence_found'])
        self.assertIn('separate pipeline views', results[4]['result']['contents'][0]['text'])

    def test_tool_validation(self):
        from brain2.mcp_server import call
        for args in [{'query': 'x', 'candidate': 'invented'}, {'query': 'x', 'limit': True},
                     {'query': 'x', 'path': 'C:/secret'}, {'query': 'x', 'include_review': 'false'}]:
            with self.assertRaises(ValueError):
                call('search_sessions', args)


class TranscriptionTests(Workspace):
    def session(self):
        return sessions.separate([{'start_ms': 1000, 'end_ms': 2000},
                                  {'start_ms': 5000, 'end_ms': 6000}], 'r')[0]

    def test_parser_maps_piecewise_and_keeps_verbatim(self):
        from brain2.transcribe import normalize
        raw = {'request': {'model': 'test'}, 'text': json.dumps({'summary': 'summary', 'segments': [
            {'speaker': 'spk_1', 'text': 'हाँ kal', 'start_s': .5, 'end_s': 1.5, 'audibility': 'faint'}]})}
        s = normalize(raw, {'recording_id': 'r'}, self.session())['segments'][0]
        self.assertEqual(s['text'], 'हाँ kal')
        self.assertEqual(s['source_spans'], [{'start_ms': 1500, 'end_ms': 2000},
                                            {'start_ms': 5000, 'end_ms': 5500}])

    def test_malformed_paid_response_retained_and_not_rebilled(self):
        from types import SimpleNamespace
        from brain2.transcribe import request, normalize
        class Response:
            text = '{malformed'
            usage_metadata = None
            def model_dump(self, **kwargs):
                return {'raw_response': '{malformed'}
        client = unittest.mock.MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = Response()
        with patch('google.genai.Client', return_value=client), patch('google.auth.default', return_value=(None, None)):
            p = request(b'test audio bytes', 'isolated session')
            self.assertTrue(p.exists())
            with self.assertRaises(json.JSONDecodeError):
                normalize(artifacts.read(p), {'recording_id': 'r'}, self.session())
            self.assertEqual(request(b'test audio bytes', 'isolated session'), p)
        self.assertEqual(client.models.generate_content.call_count, 1)
        self.assertEqual(artifacts.read(p)['text'], '{malformed')

    def test_prompt_is_session_scoped(self):
        from brain2.transcribe import prompt
        a, b = sessions.separate([{'start_ms': 0, 'end_ms': 1000},
                                  {'start_ms': 1800000, 'end_ms': 1801000}], 'r')
        self.assertNotEqual(prompt({}, a), prompt({}, b))
        self.assertNotIn(b['id'], prompt({}, a))


class ComparisonTests(Workspace):
    def test_comparison_does_not_modify_candidate_outputs(self):
        from brain2.comparison import run
        a = {'id': 'artifact-a', 'data': {'session_id': 's', 'candidate': 'A', 'segments': [
            {'id': 'x', 'owner_label': 'owner', 'source_spans': [{'start_ms': 0, 'end_ms': 50}]}]}}
        b = {'id': 'artifact-b', 'data': {'session_id': 's', 'candidate': 'B', 'segments': [
            {'id': 'x', 'owner_label': 'uncertain', 'source_spans': [{'start_ms': 0, 'end_ms': 50}]}]}}
        pa = artifacts.write(Path(self.temp.name) / 'a.json', a)
        pb = artifacts.write(Path(self.temp.name) / 'b.json', b)
        before = [artifacts.sha_file(p) for p in (pa, pb)]
        result = artifacts.read(run(pa, pb))['data']
        self.assertEqual(len(result['disagreements']), 1)
        self.assertEqual(result['manual_winner'], 'not_evaluated')
        self.assertEqual(before, [artifacts.sha_file(p) for p in (pa, pb)])


class ReviewExportTests(Workspace):
    def test_frame_tracks_cover_full_scored_timeline(self):
        from export_review import frame_labels
        self.assertEqual(frame_labels([1., 2., -1., -2., 3.], 0),
                         '0.000\t0.100\twearer_like\n0.100\t0.200\tnot_wearer_like\n0.200\t0.250\twearer_like\n')
        self.assertEqual(frame_labels([], 0), '')

    def test_outputs_separate_and_manual_marks_preserved(self):
        from export_review import export
        from brain2.argon import ARMS
        _, _, paths = self.fixture()
        pipelines, detectors = {}, {}
        for i, arm in enumerate(ARMS):
            obj = artifacts.read(paths[i])
            obj['data']['segments'][0]['speaker_raw'] = 'spk_1'
            path = artifacts.write(Path(self.temp.name) / f'export-input{i}.json', obj)
            pipelines[arm] = [str(path)]
            detectors[arm] = str(artifacts.write(Path(self.temp.name) / f'detector{i}.json',
                {'data': {'candidate': arm, 'threshold': 0, 'scores': [1., -1.]}}))
        manifest = artifacts.write(Path(self.temp.name) / 'run.json',
                                   {'pipelines': pipelines, 'detectors': detectors})
        folder = Path(self.temp.name) / 'review'
        result = export(manifest, folder)
        self.assertEqual(result['label_disagreements'], 1)
        self.assertTrue((folder / 'A.frames.csv').exists())
        self.assertTrue((folder / 'B.audacity_labels.txt').exists())
        self.assertTrue((folder / 'A.frame_labels.txt').exists())
        manual = folder / 'manual_review.csv'
        manual.write_text('MY PRECIOUS HAND MARKS', encoding='utf-8')
        intervals = folder / 'manual_intervals.csv'
        intervals.write_text('MY TIMED TRUTH', encoding='utf-8')
        export(manifest, folder)
        self.assertEqual(manual.read_text(), 'MY PRECIOUS HAND MARKS')
        self.assertEqual(intervals.read_text(), 'MY TIMED TRUTH')

    def test_destination_outside_workspace_rejected(self):
        from export_review import export
        manifest = artifacts.write(Path(self.temp.name) / 'run.json', {})
        with self.assertRaises(ValueError):
            export(manifest, ROOT.parent / 'unapproved-review')


class BatchReviewTests(Workspace):
    def test_user_context_is_not_injected_into_pipeline_and_sources_unchanged(self):
        from batch_review import run
        from brain2.argon import ARMS
        folder = Path(self.temp.name)
        wav, csv_path = folder / 'input.wav', folder / 'input.csv'
        wav.write_bytes(b'synthetic read-only source for isolated batch test')
        csv_path.write_text('synthetic telemetry', encoding='utf-8')
        source_hash = artifacts.sha_file(wav)
        spec = artifacts.write(folder / 'spec.json', {'recordings': [
            {'wav': str(wav), 'description': 'expected wearer hello, NOT inference input'}]})
        bundle = artifacts.write(folder / 'bundle.json', {'held_out': {source_hash: {'training_hashes': []}}})
        sessions_path = artifacts.write(folder / 'sessions.json', {'data': {'sessions': [{'id': 's'}]}})
        dp = artifacts.write(folder / 'det.json', {'data': {'scores': [1, -1]}})
        result = {'detectors': {a: str(dp) for a in ARMS}, 'sessions': str(sessions_path), 'run_manifest': 'mock-run'}
        with patch('brain2.audio.import_recording'), \
             patch('brain2.orchestrator.run', return_value=result) as pipe, \
             patch('brain2.store.status', return_value={'saved_paid_responses': 1}), \
             patch('export_review.export', return_value={'segments': 0, 'label_disagreements': 0}):
            report = run(spec, bundle, folder / 'batch')
        self.assertTrue(report['original_sources_unchanged'])
        self.assertEqual(report['records'][0]['evaluation_mode'], 'recording-held-out')
        self.assertEqual(pipe.call_args.args, (wav, bundle, 'both'))
        self.assertEqual(pipe.call_args.kwargs, {'paid': True})
        self.assertEqual(artifacts.sha_file(wav), source_hash)

    def test_blocked_paid_stage_is_reported_without_fabricated_outputs(self):
        from batch_review import run
        folder = Path(self.temp.name)
        wav = folder / 'input.wav'
        wav.write_bytes(b'synthetic')
        wav.with_suffix('.csv').write_text('synthetic', encoding='utf-8')
        spec = artifacts.write(folder / 'spec.json', {'recordings': [{'wav': str(wav), 'description': 'test'}]})
        bundle = artifacts.write(folder / 'bundle.json', {})
        with patch('brain2.audio.import_recording'), \
             patch('brain2.orchestrator.run', side_effect=ValueError('bad cached timestamps')), \
             patch('brain2.store.status', return_value={'saved_paid_responses': 1}):
            report = run(spec, bundle, folder / 'batch')
        self.assertEqual(report['records'][0]['status'], 'blocked')
        self.assertNotIn('transcript_turns', report['records'][0])


class OrchestrationTests(Workspace):
    def test_both_candidates_share_one_transcription_stage(self):
        from brain2 import orchestrator
        from brain2.argon import ARMS
        with patch.object(orchestrator.audio, 'import_recording', return_value=Path('import')) as imp, \
             patch.object(orchestrator.speech, 'run', return_value=Path('vad')), \
             patch.object(orchestrator.sessions, 'run', return_value=Path('sessions')), \
             patch.object(orchestrator.detectors, 'run', side_effect=lambda i, b, c: Path(c)) as det, \
             patch.object(orchestrator.transcribe, 'run', return_value=[Path('transcript')]) as tr, \
              patch.object(orchestrator, 'resolve', return_value=Path('joined')) as join, \
              patch('brain2.ecapa_enrollment.build', return_value=(Path('gallery'), Path('meta'))), \
             patch.object(orchestrator.comparison, 'run', return_value=Path('comparison')) as compare, \
             patch.object(orchestrator.store, 'index') as index:
            result = orchestrator.run('source', 'bundle', 'both', paid=True)
        self.assertEqual(det.call_count, 2)
        self.assertEqual(tr.call_count, 1)
        self.assertEqual(join.call_count, 2)
        self.assertTrue(all(len(c.args) == 5 and c.args[3] == Path('vad') for c in join.call_args_list))
        tr.assert_called_once_with(Path('import'), Path('sessions'), paid=True)
        self.assertEqual(compare.call_count, 1)
        self.assertEqual(set(result['pipelines']), set(ARMS))
        self.assertEqual(result['manual_winner'], 'not_evaluated')

    def test_single_candidate_swaps_only_detector_selection(self):
        from brain2 import orchestrator
        from brain2.argon import ARMS
        for arm in ARMS:
            with patch.object(orchestrator.audio, 'import_recording', return_value=Path('import')), \
                 patch.object(orchestrator.speech, 'run', return_value=Path('vad')), \
                 patch.object(orchestrator.sessions, 'run', return_value=Path('sessions')), \
                 patch.object(orchestrator.detectors, 'run', return_value=Path('detector')) as det, \
                  patch.object(orchestrator.transcribe, 'run', return_value=[Path('transcript')]) as tr, \
                  patch('brain2.ecapa_enrollment.build', return_value=(Path('gallery'), Path('meta'))), \
                  patch.object(orchestrator, 'resolve', return_value=Path('joined')), \
                  patch.object(orchestrator.store, 'index'):
                result = orchestrator.run('source', 'bundle', arm, paid=False)
            self.assertEqual(det.call_args.args[2], arm)
            tr.assert_called_once_with(Path('import'), Path('sessions'), paid=False)
            self.assertEqual(list(result['detectors']), [arm])


class NumericalParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np
        cls.np = np
        # Read/execute reference definitions without writing research bytecode or outputs.
        source = ROOT.parent / 'ARGON_AREA' / 'exp03_regularized_physics.py'
        cls.ref = runpy.run_path(str(source), run_name='reference_parity_only')

    def test_feature_parity(self):
        from brain2.argon import extract_features
        x = self.np.random.default_rng(4).normal(size=(2400 * 12, 2)) * .1
        f, ref = extract_features(x), self.ref['extract_features'](x)
        for key in f:
            self.np.testing.assert_allclose(f[key], ref[key], rtol=1e-12, atol=1e-12)

    def test_template_and_score_parity(self):
        from brain2.argon import fit_template, band_scores
        rng = self.np.random.default_rng(5)
        x, y, w = rng.normal(size=(200, 12, 3)), self.np.arange(200) % 2, rng.uniform(.5, 2, 200)
        model = fit_template(x, y, w, True)
        ref = self.ref['ArgonTemplates12']().fit(x, y, w)
        self.np.testing.assert_allclose(band_scores(x, model), ref.band_scores(x), rtol=1e-12, atol=1e-12)
        self.np.testing.assert_allclose(model['band_weights'], ref.band_weights, rtol=1e-12, atol=1e-12)

    def test_lookahead_parity(self):
        from brain2.argon import smooth
        x = self.np.random.default_rng(6).normal(size=100)
        self.np.testing.assert_allclose(smooth(x, True), self.ref['buffered_lookahead_150ms'](x))

    def test_causal_parity(self):
        from brain2.argon import smooth
        source = ROOT.parent / 'ARGON_AREA' / 'exp04_causal_bilateral_and_mixtures.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'causal_bilateral_edge_aware_0ms')
        namespace = {'np': self.np}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
        x = self.np.random.default_rng(7).normal(size=100)
        self.np.testing.assert_allclose(smooth(x), namespace[node.name](x))

    def test_causal_future_independence(self):
        from brain2.argon import smooth
        a = self.np.random.default_rng(8).normal(size=100)
        b = a.copy()
        b[50:] = 100
        self.np.testing.assert_array_equal(smooth(a)[:50], smooth(b)[:50])

    def test_lookahead_bounded(self):
        from brain2.argon import smooth
        a = self.np.random.default_rng(9).normal(size=100)
        b = a.copy()
        b[50:] = 100
        self.np.testing.assert_array_equal(smooth(a, True)[:47], smooth(b, True)[:47])


if __name__ == '__main__':
    unittest.main()
