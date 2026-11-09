import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from brain2.attribution_v4 import refine
from brain2.ecapa_resolution import decide, eligible
from brain2.ecapa_enrollment import selected_windows
from brain2.ecapa import Encoder, CHECKPOINT, compute_fbank_80, rms_normalize, extract_normalized
from test_core import Workspace
from brain2.artifacts import write


class PolicyTests(unittest.TestCase):
    def test_pause_guard_removes_only_owner_dominant_merge_flag(self):
        base = {'owner_label': 'owner', 'flags': ['multi_utterance_merged_turn'], 'status': 'needs_review', 'voiced_owner_fraction': .95}
        self.assertEqual(refine(base)['flags'], [])
        self.assertEqual(refine(base)['status'], 'accepted')
        self.assertEqual(base['flags'], ['multi_utterance_merged_turn'])
        mixed = {**base, 'voiced_owner_fraction': 0.}
        self.assertIn('multi_utterance_merged_turn', refine(mixed)['flags'])

    def test_other_review_flags_are_not_erased(self):
        base = {'flags': ['faint_transcript', 'multi_utterance_merged_turn'], 'status': 'needs_review', 'voiced_owner_fraction': .95}
        self.assertEqual(refine(base)['flags'], ['faint_transcript'])
        self.assertEqual(refine(base)['status'], 'needs_review')

    def test_confident_owner_and_long_other_never_overridden(self):
        c = {'channels': {'top': {'voiced_s': 4, 'similarity': .1}, 'front': {'voiced_s': 4, 'similarity': .9}}}
        for label in ('owner', 'other'):
            s = {'owner_label': label, 'flags': []}
            self.assertFalse(eligible(s))
            self.assertEqual(decide(s, c, .9)['fused_owner_label'], label)
            self.assertEqual(decide(s, c, .9)['resolved_by'], 'spatial_locked')

    def test_uncertain_rescue_requires_both_channels_and_anchor(self):
        s = {'owner_label': 'uncertain', 'flags': ['uncertain_attribution']}
        c = {'channels': {'top': {'voiced_s': 4, 'similarity': .7}, 'front': {'voiced_s': 4, 'similarity': .5}}}
        self.assertEqual(decide(s, c, .5)['fused_owner_label'], 'owner')
        self.assertEqual(decide(s, c, .2)['fused_owner_label'], 'uncertain')
        c['channels']['front']['similarity'] = .3
        self.assertEqual(decide(s, c, .5)['fused_owner_label'], 'uncertain')

    def test_short_other_is_eligible_but_overlap_is_blocked(self):
        s = {'owner_label': 'other', 'flags': ['short_utterance_review']}
        c = {'channels': {'top': {'voiced_s': 4, 'similarity': .7}, 'front': {'voiced_s': 4, 'similarity': .5}}}
        self.assertEqual(decide(s, c, .5)['fused_owner_label'], 'owner')
        s['flags'].append('overlapping_segment_timestamp')
        self.assertEqual(decide(s, c, .5)['fused_owner_label'], 'other')

    def test_low_identity_score_resolves_only_eligible_turns(self):
        s = {'owner_label': 'uncertain', 'flags': []}
        c = {'channels': {'top': {'voiced_s': 4, 'similarity': .2}, 'front': {'voiced_s': 4, 'similarity': .5}}}
        self.assertEqual(decide(s, c, .5)['fused_owner_label'], 'other')

    def test_enrollment_does_not_add_a_loudness_filter(self):
        a = np.ones(48000, dtype=np.float32) * 1e-7
        self.assertEqual(len(list(selected_windows(a, None))), 1)
        self.assertEqual(len(list(selected_windows(np.zeros(48000), None))), 0)

    def test_interval_normalization_preserves_sample_count(self):
        a = np.concatenate([np.ones(320) * .001, np.ones(320) * .3]).astype(np.float32)
        result = extract_normalized(a, [(0, 20), (20, 40)])
        self.assertEqual(len(result), 640)
        self.assertAlmostEqual(float(np.sqrt(np.mean(result[:320] ** 2))), .1, places=6)
        self.assertAlmostEqual(float(np.sqrt(np.mean(result[320:] ** 2))), .1, places=6)


class BackendContractTests(Workspace):
    def test_resemblyzer_scores_cannot_silently_use_ecapa_thresholds(self):
        from brain2.ecapa_resolution import run
        folder = Path(self.temp.name)
        joined = write(folder / 'joined.json', {'id': 'j', 'data': {'recording_id': 'r', 'session_id': 's', 'segments': []}})
        voice = write(folder / 'voice.json', {'id': 'v', 'data': {
            'recording_id': 'r', 'session_id': 's', 'backend': 'resemblyzer', 'clusters': {}}})
        with self.assertRaises(ValueError):
            run(joined, voice)


@unittest.skipUnless(CHECKPOINT.exists(), 'Local ECAPA checkpoint not present; no download allowed')
class LocalModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoder = Encoder()

    def test_all_checkpoint_tensors_match_strictly(self):
        self.assertEqual(self.encoder.metadata['checkpoint_tensors'], 231)
        self.assertTrue(self.encoder.metadata['strict_state_match'])

    def test_gain_scaled_unclipped_waveforms_match_to_1e6(self):
        t = np.arange(32000) / 16000
        x = (.08 * np.sin(2 * np.pi * 143 * t) + .03 * np.sin(2 * np.pi * 293 * t) +
             np.random.default_rng(42).normal(0, .01, len(t))).astype(np.float32)
        reference = self.encoder.embed(x)
        for gain in (.1, 5.):
            np.testing.assert_allclose(self.encoder.embed(x * gain), reference, rtol=0, atol=1e-6)

    def test_fbank_shape_mean_and_zero_are_finite(self):
        x = np.random.default_rng(2).normal(0, .1, 16000).astype(np.float32)
        features = compute_fbank_80(x)
        self.assertEqual(features.shape[-1], 80)
        self.assertLess(float(features.mean(dim=1).abs().max()), 1e-5)
        self.assertTrue(np.isfinite(compute_fbank_80(np.zeros(16000)).numpy()).all())

    def test_first_legacy_cached_embedding_cosine_exceeds_point99(self):
        from brain2.ecapa_enrollment import waveform
        from brain2.artifacts import read
        root = Path(__file__).resolve().parents[2] / 'corpus'
        old = np.load(root / 'gallery_ecapa2.npz', allow_pickle=False)
        name = str(old['srcs'][0])
        audio = waveform(root / name)
        mask = read((root / name).with_suffix('.silero.json'))['segments']
        _, x = next((off, x) for off, x in selected_windows(audio, mask) if np.sqrt(np.mean(x ** 2)) >= .005)
        ref = old['embs'][0].astype(float)
        ref /= np.linalg.norm(ref)
        self.assertGreater(float(self.encoder.embed(x) @ ref), .99)


if __name__ == '__main__':
    unittest.main()
