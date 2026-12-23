import unittest

import numpy as np

from experiment import add_at_snr, energy_retention, si_sdr, threshold


class ExperimentTests(unittest.TestCase):
    def test_retention_identity(self):
        x = np.random.default_rng(0).normal(size=1600)
        np.testing.assert_allclose(energy_retention(x, x, 800), 0)

    def test_retention_common_gain_invariant(self):
        x = np.random.default_rng(0).normal(size=1600)
        np.testing.assert_allclose(energy_retention(x, x * 0.1, 800), -20)
        np.testing.assert_allclose(energy_retention(x * 10, x, 800), -20)

    def test_threshold_ties_safe(self):
        s = np.ones(100)
        self.assertEqual(int((s >= threshold(s, 0.05)).sum()), 0)

    def test_threshold_budget(self):
        s = np.arange(100, dtype=float)
        self.assertEqual(int((s >= threshold(s, 0.05)).sum()), 5)

    def test_mixture_component_power(self):
        rng = np.random.default_rng(1)
        a, b = rng.normal(size=1000), rng.normal(size=1000)
        mix, part = add_at_snr(a, b, 0)
        np.testing.assert_allclose(np.mean(a ** 2), np.mean(part ** 2))
        np.testing.assert_allclose(mix - part, a)

    def test_si_sdr_ideal_improvement(self):
        rng = np.random.default_rng(1)
        a, b = rng.normal(size=1000), rng.normal(size=1000)
        self.assertGreater(si_sdr(a, a), 100)
        self.assertLess(si_sdr(a + b, a), 3)


if __name__ == '__main__':
    unittest.main()
