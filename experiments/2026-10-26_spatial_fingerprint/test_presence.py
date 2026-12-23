import json
import unittest

import numpy as np

from presence import HERE, SpatialTemplates, causal_mean, spatial_bands
from mixtures import make_pair


class PresenceTests(unittest.TestCase):
    def test_causal_window_does_not_cross_future(self):
        a = np.arange(30, dtype=float)
        b = a.copy()
        b[20:] = 10000
        np.testing.assert_array_equal(causal_mean(a, 10)[:20], causal_mean(b, 10)[:20])

    def test_causal_window_arithmetic(self):
        np.testing.assert_allclose(causal_mean(np.array([1, 3, 5, 7]), 2), [1, 2, 4, 6])

    def test_band_layout(self):
        b = spatial_bands(np.arange(24).reshape(1, -1))
        np.testing.assert_array_equal(b[0, 0], [0, 8, 9])
        np.testing.assert_array_equal(b[0, 7], [7, 22, 23])

    def test_template_recognizes_separated_distributions(self):
        rng = np.random.default_rng(42)
        y = np.repeat([0, 1], 100)
        x = rng.normal(size=(200, 24)) * 0.1 + y[:, None]
        cfg = json.loads((HERE / 'presence_config.json').read_text(encoding='utf-8'))
        model = SpatialTemplates(cfg).fit(x, y, np.ones(200))
        score = model.band_scores(x).mean(axis=1)
        self.assertTrue(np.all(score[y == 0] < 0))
        self.assertTrue(np.all(score[y == 1] > 0))

    def test_singular_covariance_is_regularized(self):
        cfg = json.loads((HERE / 'presence_config.json').read_text(encoding='utf-8'))
        model = SpatialTemplates(cfg).fit(np.zeros((20, 24)), np.repeat([0, 1], 10), np.ones(20))
        np.testing.assert_allclose(model.band_scores(np.zeros((3, 24))), 0)

    def test_mixture_snr_and_shared_channel_gain(self):
        rng = np.random.default_rng(22)
        own, other = rng.normal(size=(100, 2)), rng.normal(size=(100, 2))
        present, absent, keep, gain, actual = make_pair(own, other, np.ones(10, dtype=bool), -5, 10)
        self.assertAlmostEqual(actual, -5)
        np.testing.assert_allclose(absent, other * gain)
        np.testing.assert_allclose(present - absent, own)
        self.assertEqual(int(keep.sum()), 10)


if __name__ == '__main__':
    unittest.main()
