import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain2 import attribution as v2
from brain2.attribution_v3 import evidence, merged_islands, DEFAULTS
from brain2.voiceprint_fusion import decide
from brain2.voiceprint import voiced_intervals, union
from test_core import Workspace
from unittest.mock import patch
from brain2.artifacts import write, read, sha_file

SETTINGS = {'owner_share': .65, 'other_share': .35, 'min_coverage': .9}
FUSION = {'high': .78, 'low': .68, 'min_s': 3., 'spatial_anchor': .45}


def segment(start, end, audibility='clear'):
    return {'start_ms': start, 'end_ms': end, 'source_spans': [{'start_ms': start, 'end_ms': end}], 'audibility': audibility}


class V3Tests(unittest.TestCase):
    def test_low_vad_abstains_instead_of_calling_real_words_noise(self):
        s, d, probs = segment(0, 1000), {'scores': [-1.] * 20, 'threshold': 0}, [.1] * 32
        self.assertEqual(v2.evidence(s, d, SETTINGS, probs)['owner_label'], 'noise')
        result = evidence(s, d, SETTINGS, probs)
        self.assertEqual(result['owner_label'], 'uncertain')
        self.assertIn('low_vad_uncertain', result['flags'])
        self.assertNotIn('low_vad_noise', result['flags'])

    def test_explicit_noise_remains_noise(self):
        result = evidence(segment(0, 1000, 'noise'), {'scores': [-1.] * 20, 'threshold': 0}, SETTINGS, [.1] * 32)
        self.assertEqual(result['owner_label'], 'noise')

    def test_short_owner_is_reviewed(self):
        result = evidence(segment(0, 600), {'scores': [1.] * 12, 'threshold': 0}, SETTINGS, [.99] * 19)
        self.assertEqual(result['owner_label'], 'owner')
        self.assertIn('short_utterance_review', result['flags'])

    def test_sandwiched_owner_is_reviewed(self):
        result = evidence(segment(0, 1100), {'scores': [1.] * 22, 'threshold': 0}, SETTINGS, [.99] * 35, next_start_ms=1100)
        self.assertIn('short_utterance_review', result['flags'])

    def test_handover_attenuates_only_when_generic_conditions_hold(self):
        s = segment(1000, 2600)
        d = {'scores': [-1.] * 20 + [1.] * 9 + [-1.] * 23, 'threshold': 0}
        probs = [.90 if (i + .5) * 32 < 1450 else .28 for i in range(82)]
        old = v2.evidence(s, d, SETTINGS, probs, 1000)
        new = evidence(s, d, SETTINGS, probs, 1000)
        no_previous = evidence(s, d, SETTINGS, probs)
        self.assertTrue(new['handover_debleed_applied'])
        self.assertLess(new['owner_share'], old['owner_share'])
        self.assertFalse(no_previous['handover_debleed_applied'])
        self.assertEqual(no_previous['owner_share'], old['owner_share'])

    def test_internal_gap_flags_without_inventing_speaker_split(self):
        probs = [.9] * 10 + [.1] * 8 + [.9] * 10
        self.assertTrue(merged_islands(list(range(28)), probs, DEFAULTS))
        self.assertFalse(merged_islands(list(range(26)), [.9] * 10 + [.1] * 6 + [.9] * 10, DEFAULTS))

    def test_disjoint_original_spans_are_not_fake_contiguous_silence(self):
        self.assertFalse(merged_islands([0, 1, 2, 20, 21, 22, 23, 24, 25, 26, 27],
                                       [.9, .1, .1, .1, .1, .1, .1, .1, .1, .1, .9], DEFAULTS))


class VoiceRulesTests(unittest.TestCase):
    def test_voice_pool_uses_only_selected_original_intervals(self):
        spans = [{'start_ms': 0, 'end_ms': 64}, {'start_ms': 128, 'end_ms': 160}]
        self.assertEqual(voiced_intervals(spans, [.9, .1, .9, .9, .9]), [[0, 32], [128, 160]])
        self.assertEqual(union([(0, 50), (20, 80), (100, 120)]), [[0, 80], [100, 120]])

    def test_cluster_rescue_is_flagged_and_does_not_change_spatial(self):
        s = {'owner_label': 'uncertain', 'flags': []}
        r = decide(s, {'voiced_s': 4., 'similarity': .82}, .6, FUSION)
        self.assertEqual(r['fused_owner_label'], 'owner')
        self.assertEqual(s['owner_label'], 'uncertain')
        self.assertEqual(r['fused_status'], 'needs_review')
        self.assertFalse(r['account_identity_verified'])

    def test_no_rescue_for_short_or_overlapping_clusters(self):
        s = {'owner_label': 'uncertain', 'flags': []}
        self.assertEqual(decide(s, {'voiced_s': 2., 'similarity': .99}, .9, FUSION)['fused_owner_label'], 'uncertain')
        s['flags'] = ['overlapping_segment_timestamp']
        self.assertEqual(decide(s, {'voiced_s': 4., 'similarity': .99}, .9, FUSION)['fused_owner_label'], 'uncertain')

    def test_veto_is_separate_from_wearer_label(self):
        s = {'owner_label': 'owner', 'flags': []}
        r = decide(s, {'voiced_s': 4., 'similarity': .6}, .9, FUSION)
        self.assertEqual(r['fused_owner_label'], 'other')
        self.assertEqual(s['owner_label'], 'owner')
        self.assertIn('identity_spatial_disagreement', r['fused_flags'])


class VoiceStageTests(Workspace):
    def inputs(self):
        import numpy as np
        root = Path(self.temp.name)
        source = root / 'source.wav'
        source.write_bytes(b'offline synthetic source; waveform reader mocked')
        imported = write(root / 'import.json', {'id': 'import', 'data': {
            'recording_id': 'r', 'sha256': sha_file(source), 'source': str(source), 'duration_ms': 4000}})
        def turn(sid, start, end):
            return {'id': sid, 'source_spans': [{'start_ms': start, 'end_ms': end}],
                    'audibility': 'clear', 'speaker_raw': 'spk_1'}
        transcript = write(root / 'transcript.json', {'id': 't', 'data': {'recording_id': 'r',
            'session_id': 'one', 'segments': [turn('first', 0, 1600), turn('second', 1600, 3200)]}})
        vad = write(root / 'vad.json', {'id': 'v', 'data': {'recording_id': 'r', 'window_ms': 32,
            'probabilities': [1.] * 125, 'duration_ms': 4000}})
        gallery = root / 'gallery.npz'
        np.savez(gallery, centroid=np.ones(256) / np.sqrt(256), srcs=np.array([], dtype='U'))
        return imported, transcript, vad, gallery

    def test_short_turns_pool_within_one_session_only_and_cached_replay_embeds_nothing(self):
        import numpy as np
        from brain2.voiceprint import run
        i, t, v, g = self.inputs()
        class Encoder:
            calls = 0
            def embed(self, x):
                self.calls += 1
                return np.ones(256) / np.sqrt(256)
        enc = Encoder()
        channels = {'front': np.ones(64000, dtype=np.float32), 'top': np.ones(64000, dtype=np.float32)}
        with patch('brain2.voiceprint.read_channels', return_value=channels):
            output = run(i, t, v, g, encoder=enc)
            data = read(output)['data']
            self.assertFalse(data['turns']['first']['channels']['front']['duration_eligible'])
            self.assertTrue(data['clusters']['spk_1']['channels']['front']['duration_eligible'])
            self.assertEqual(enc.calls, 2)  # One pooled embedding per channel, not per short turn.
            self.assertEqual(run(i, t, v, g, encoder=enc), output)
            self.assertEqual(enc.calls, 2)
            other = read(t)
            other['id'] = 't2'
            other['data']['session_id'] = 'two'
            other['data']['segments'] = [other['data']['segments'][0]]
            tp = write(Path(self.temp.name) / 'other-session.json', other)
            result = read(run(i, tp, v, g, encoder=enc))['data']
            self.assertFalse(result['clusters']['spk_1']['channels']['front']['duration_eligible'])
            self.assertEqual(enc.calls, 2)  # No spk_1 pool inherited from the preceding session.

    def test_ecapa_gallery_cannot_be_compared_to_resemblyzer(self):
        import numpy as np
        from brain2.voiceprint import run
        i, t, v, _ = self.inputs()
        gallery = Path(self.temp.name) / 'ecapa.npz'
        np.savez(gallery, centroid=np.ones(192))
        with self.assertRaises(ValueError):
            run(i, t, v, gallery)

    def test_recording_mismatch_is_rejected(self):
        from brain2.voiceprint import run
        i, t, v, g = self.inputs()
        bad = read(v)
        bad['data']['recording_id'] = 'other-recording'
        vp = write(Path(self.temp.name) / 'bad-vad.json', bad)
        with self.assertRaises(ValueError):
            run(i, t, vp, g)


if __name__ == '__main__':
    unittest.main()
