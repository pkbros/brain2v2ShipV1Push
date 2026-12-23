"""Regression cases for ARGON's proposed offline VAD-weighted join."""
import math
from pathlib import Path
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain2.attribution import evidence
from brain2.attribution import interpolate_vad, boundary_taper
from brain2 import artifacts
from test_core import Workspace

SETTINGS = {'owner_share': .65, 'other_share': .35, 'min_coverage': .9}


def segment(end=1000, start=0, spans=None):
    return {'id': 's', 'start_ms': start, 'end_ms': end, 'audibility': 'clear',
            'source_spans': spans or [{'start_ms': start, 'end_ms': end}]}


class WeightedJoinTests(unittest.TestCase):
    def test_vad_interpolation_uses_32_ms_window_centers(self):
        self.assertEqual(interpolate_vad(16, [0., 1.]), 0.)
        self.assertEqual(interpolate_vad(32, [0., 1.]), .5)
        self.assertEqual(interpolate_vad(48, [0., 1.]), 1.)
        self.assertAlmostEqual(interpolate_vad(25, [0., 1.]), .28125)
        self.assertEqual(interpolate_vad(0, [0., 1.]), 0.)
        self.assertEqual(interpolate_vad(75, [0., 1.]), 1.)

    def test_exact_boundary_taper_lengths(self):
        self.assertEqual(boundary_taper(0), [])
        self.assertEqual(boundary_taper(5), [1.] * 5)
        self.assertEqual(boundary_taper(6), [.2, 1., 1., 1., 1., .2])
        self.assertEqual(boundary_taper(12), [.1, .25, .5, .75, 1., 1., 1., 1., .75, .5, .25, .1])

    def test_padding_cannot_outvote_positive_voiced_frames(self):
        stream = {'scores': [-1.] * 12 + [1.] * 8, 'threshold': 0}
        old = evidence(segment(), stream, SETTINGS)
        self.assertEqual(old['owner_label'], 'uncertain')
        new = evidence(segment(), stream, SETTINGS, vad_probs=[.01] * 18 + [.99] * 14)
        self.assertEqual(new['owner_label'], 'owner')
        self.assertAlmostEqual(new['raw_owner_share'], .4)
        self.assertGreater(new['owner_share'], .95)

    def test_short_negative_speech_goes_to_review(self):
        new = evidence(segment(600), {'scores': [-1.] * 12, 'threshold': 0}, SETTINGS,
                       vad_probs=[.9] * 19)
        self.assertEqual(new['owner_label'], 'other')
        self.assertIn('short_utterance_review', new['flags'])

    def test_unvoiced_edge_flip_does_not_spam_review(self):
        new = evidence(segment(1500), {'scores': [-1.] + [1.] * 29, 'threshold': 0}, SETTINGS,
                       vad_probs=[.01] * 3 + [.99] * 44)
        self.assertEqual(new['owner_label'], 'owner')
        self.assertNotIn('speaker_boundary_or_mixed_presence', new['flags'])

    def test_low_vad_noise_is_flagged_not_silently_accepted(self):
        new = evidence(segment(), {'scores': [1.] * 20, 'threshold': 0}, SETTINGS,
                       vad_probs=[.01] * 32)
        self.assertEqual(new['owner_label'], 'noise')
        self.assertIn('low_vad_noise', new['flags'])

    def test_timestamp_overlap_abstains(self):
        new = evidence(segment(1500, 900), {'scores': [1.] * 30, 'threshold': 0}, SETTINGS,
                       vad_probs=[.99] * 47, prev_end_ms=1000)
        self.assertEqual(new['owner_label'], 'uncertain')
        self.assertIn('overlapping_segment_timestamp', new['flags'])

    def test_missing_detector_frames_stay_uncertain(self):
        new = evidence(segment(), {'scores': [], 'threshold': 0}, SETTINGS, vad_probs=[.01] * 32)
        self.assertEqual(new['owner_label'], 'uncertain')
        self.assertIn('insufficient_detector_coverage', new['flags'])

    def test_removed_gaps_never_enter_speech_weights(self):
        new = evidence(segment(200, spans=[{'start_ms': 0, 'end_ms': 50}, {'start_ms': 150, 'end_ms': 200}]),
                       {'scores': [1., -1., -1., 1.], 'threshold': 0}, SETTINGS, vad_probs=[.99] * 7)
        self.assertEqual(new['owner_share'], 1.)
        self.assertEqual(new['coverage'], 1.)

    def test_invalid_probability_rejected(self):
        with self.assertRaises(ValueError):
            evidence(segment(), {'scores': [1.] * 20, 'threshold': 0}, SETTINGS,
                     vad_probs=[float('nan')] * 32)

    def test_low_weight_fallback_is_explicit_and_not_confident(self):
        new = evidence(segment(), {'scores': [1.] * 20, 'threshold': 0}, SETTINGS, vad_probs=[.1] * 32)
        self.assertTrue(new['weight_fallback'])
        self.assertEqual(new['raw_owner_share'], 1.)
        self.assertEqual(new['owner_label'], 'noise')
        self.assertIn('low_vad_noise', new['flags'])

    def test_duplicate_frame_intersections_do_not_duplicate_frame_votes(self):
        s = segment(40, spans=[{'start_ms': 0, 'end_ms': 10}, {'start_ms': 30, 'end_ms': 40}])
        new = evidence(s, {'scores': [1.], 'threshold': 0}, SETTINGS, vad_probs=[.9, .9])
        self.assertEqual(new['voiced_frame_count'], 1)
        self.assertEqual(new['voiced_overlap_duration_ms'], 20)
        self.assertEqual(new['owner_share'], 1.)

    def test_overlapping_source_spans_rejected(self):
        with self.assertRaises(ValueError):
            evidence(segment(100, spans=[{'start_ms': 0, 'end_ms': 70}, {'start_ms': 50, 'end_ms': 100}]),
                     {'scores': [1., 1.], 'threshold': 0}, SETTINGS, vad_probs=[.9] * 4)

    def test_real_voiced_disagreement_is_still_flagged(self):
        new = evidence(segment(1500), {'scores': [1.] * 20 + [-1.] * 10, 'threshold': 0}, SETTINGS,
                       vad_probs=[.99] * 47)
        self.assertIn('speaker_boundary_or_mixed_presence', new['flags'])

    def test_weighted_margin_changes_without_modifying_raw_source(self):
        stream = {'scores': [-2.] * 12 + [1.] * 8, 'threshold': 0}
        before = list(stream['scores'])
        new = evidence(segment(), stream, SETTINGS, vad_probs=[.01] * 18 + [.99] * 14)
        self.assertGreater(new['mean_margin'], .9)
        self.assertEqual(stream['scores'], before)


class VersionedJoinTests(Workspace):
    def inputs(self):
        p = Path(self.temp.name)
        imported = artifacts.write(p / 'import.json', {'id': 'i', 'data': {
            'recording_id': 'r', 'duration_ms': 1500, 'telemetry': {'status': 'validated'}}})
        s1, s2 = segment(1000), segment(1500, 900)
        s1.update(id='first', text='first')
        s2.update(id='second', text='second')
        transcript = artifacts.write(p / 'transcript.json', {'id': 't', 'data': {
            'recording_id': 'r', 'session_id': 'session', 'segments': [s1, s2]}})
        detector = artifacts.write(p / 'detector.json', {'id': 'd', 'data': {
            'recording_id': 'r', 'candidate': 'candidate-A', 'frame_ms': 50,
            'scores': [1.] * 30, 'threshold': 0}})
        vad = artifacts.write(p / 'vad.json', {'id': 'v', 'data': {
            'recording_id': 'r', 'duration_ms': 1500, 'window_ms': 32, 'probabilities': [.99] * 47}})
        return imported, transcript, detector, vad

    def test_v2_is_distinct_immutable_stage_and_contains_vad_dependency(self):
        from brain2.attribution import run
        i, t, d, v = self.inputs()
        baseline = run(i, t, d)
        v2 = run(i, t, d, speech_path=v)
        self.assertNotEqual(baseline, v2)
        self.assertEqual(artifacts.read(v2)['stage'], 'attribution.join_v2')
        self.assertEqual(artifacts.read(v2)['inputs']['speech'], 'v')
        self.assertEqual(run(i, t, d, speech_path=v), v2)
        output = artifacts.read(v2)['data']['segments']
        self.assertEqual(output[1]['owner_label'], 'uncertain')
        self.assertIn('overlapping_segment_timestamp', output[1]['flags'])

    def test_wrong_recording_vad_rejected(self):
        from brain2.attribution import run
        i, t, d, v = self.inputs()
        bad = artifacts.read(v)
        bad['data']['recording_id'] = 'different'
        vp = artifacts.write(Path(self.temp.name) / 'wrong-vad.json', bad)
        with self.assertRaises(ValueError):
            run(i, t, d, speech_path=vp)

    def test_vad_window_and_duration_validated(self):
        from brain2.attribution import run
        i, t, d, v = self.inputs()
        for idx, (key, value) in enumerate([('window_ms', 50), ('duration_ms', 1000), ('probabilities', [.99])]):
            bad = artifacts.read(v)
            bad['data'][key] = value
            vp = artifacts.write(Path(self.temp.name) / f'bad-vad{idx}.json', bad)
            with self.assertRaises(ValueError):
                run(i, t, d, speech_path=vp)

    def test_probability_changes_invalidate_join_and_preserve_original_words(self):
        from brain2.attribution import run
        i, t, d, v = self.inputs()
        old = run(i, t, d, speech_path=v)
        changed = artifacts.read(v)
        changed['id'] = 'v-new'
        changed['data']['probabilities'] = [.01] * 47
        vp = artifacts.write(Path(self.temp.name) / 'new-vad.json', changed)
        new = run(i, t, d, speech_path=vp)
        self.assertNotEqual(old, new)
        output = artifacts.read(new)['data']['segments']
        self.assertEqual(output[0]['text'], 'first')
        self.assertEqual(output[0]['owner_label'], 'noise')
        self.assertEqual(output[0]['status'], 'needs_review')
        self.assertEqual(artifacts.read(t)['data']['segments'][0]['text'], 'first')

    def test_overlap_context_resets_for_each_transcript_session(self):
        from brain2.attribution import run
        i, t, d, v = self.inputs()
        other_session = artifacts.read(t)
        other_session['id'] = 'session-2-transcript'
        other_session['data']['session_id'] = 'session-2'
        other_session['data']['segments'] = [other_session['data']['segments'][1]]
        tp = artifacts.write(Path(self.temp.name) / 'session-2.json', other_session)
        out = artifacts.read(run(i, tp, d, speech_path=v))['data']['segments'][0]
        self.assertEqual(out['owner_label'], 'owner')
        self.assertNotIn('overlapping_segment_timestamp', out['flags'])


if __name__ == '__main__':
    unittest.main()
