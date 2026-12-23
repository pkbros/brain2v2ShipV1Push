"""Deterministic checks for feature semantics and honest operating-point metrics."""
import unittest

import numpy as np

from probe import HERE, causal_subtract, features, metrics, threshold_at_fpr, truth
import json


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
        self.x = np.random.default_rng(2).normal(size=(24000, 2)) * 0.01

    def test_common_gain_invariance(self):
        a, b = features(self.x, self.cfg), features(self.x * 0.13, self.cfg)
        for key in a:
            np.testing.assert_allclose(a[key], b[key], atol=1e-9)

    def test_channel_swap(self):
        a = features(self.x, self.cfg)['complex_spatial']
        b = features(self.x[:, ::-1], self.cfg)['complex_spatial']
        np.testing.assert_allclose(a[:, :8], -b[:, :8], atol=1e-9)
        np.testing.assert_allclose(a[:, 8::2], b[:, 8::2], atol=1e-9)
        np.testing.assert_allclose(a[:, 9::2], -b[:, 9::2], atol=1e-9)

    def test_known_channel_gain(self):
        mono = self.x[:, 0]
        a = features(np.column_stack([mono, mono * 2]), self.cfg)
        np.testing.assert_allclose(a['fine_ratios'], 20 * np.log10(2), atol=1e-9)

    def test_zero_is_finite(self):
        for a in features(self.x * 0, self.cfg).values():
            self.assertTrue(np.isfinite(a).all())

    def test_ties_do_not_leak_false_owners(self):
        y = np.array([0] * 100 + [1] * 100)
        s = np.array([1.] * 200)
        th = threshold_at_fpr(y, s, 0.05)
        self.assertEqual(metrics(y, s, th)['fp'], 0)

    def test_threshold_budget(self):
        y = np.array([0] * 100 + [1] * 10)
        s = np.arange(110, dtype=float)
        th = threshold_at_fpr(y, s, 0.05)
        m = metrics(y, s, th)
        self.assertEqual(m['fp'], 5)
        self.assertEqual(m['recall'], 1)

    def test_single_class_auc_is_undefined(self):
        self.assertIsNone(metrics(np.ones(10), np.arange(10), 4)['auc'])

    def test_protocol_boundaries(self):
        y = truth(None, 'protocol', 2010)
        self.assertEqual(y[699], 0)
        self.assertEqual(y[700], 1)
        self.assertEqual(y[1199], 1)
        self.assertEqual(y[1200], 0)
        self.assertEqual(y[2000], -1)

    def test_noise_subtraction_cannot_see_future(self):
        energy = np.abs(self.x[:30]).reshape(30, 1, 2)
        active = np.array([False] * 5 + [True] * 25)
        a = causal_subtract(energy, active, self.cfg)
        energy[20:] *= 500
        b = causal_subtract(energy, active, self.cfg)
        np.testing.assert_array_equal(a[:20], b[:20])

    def test_noise_subtraction_without_inactive_history(self):
        energy = np.abs(self.x[:30]).reshape(30, 1, 2)
        a = causal_subtract(energy, np.ones(30), self.cfg)
        expected = 10 * np.log10(energy[:, :, 1] / energy[:, :, 0])
        np.testing.assert_allclose(a, expected)

    def test_noise_subtraction_common_gain_invariance(self):
        energy = np.abs(self.x[:30]).reshape(30, 1, 2)
        active = np.zeros(30)
        np.testing.assert_allclose(causal_subtract(energy, active, self.cfg),
                                   causal_subtract(energy * 100, active, self.cfg))


if __name__ == '__main__':
    unittest.main()
