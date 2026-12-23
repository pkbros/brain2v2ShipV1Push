"""Deterministic verification suite for ARGON_AREA experiments."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp04_causal_bilateral_and_mixtures import (
    HERE,
    CAPTURES,
    CASES,
    causal_bilateral_0ms,
    causal_bilateral_edge_aware_0ms,
    buffered_lookahead_150ms,
)


class TestArgonSuite(unittest.TestCase):
    def test_01_strict_causality_0ms(self):
        """Verify 0 ms causal filters never depend on future samples."""
        rng = np.random.default_rng(42)
        a = rng.normal(size=80)
        b = a.copy()
        b[40:] = rng.normal(size=40) * 10.0

        y_a1 = causal_bilateral_0ms(a)
        y_b1 = causal_bilateral_0ms(b)
        np.testing.assert_allclose(y_a1[:40], y_b1[:40], err_msg="causal_bilateral_0ms leaked future info!")

        y_a2 = causal_bilateral_edge_aware_0ms(a)
        y_b2 = causal_bilateral_edge_aware_0ms(b)
        np.testing.assert_allclose(y_a2[:40], y_b2[:40], err_msg="causal_bilateral_edge_aware_0ms leaked future info!")

    def test_02_bounded_lookahead_150ms(self):
        """Verify 150 ms (3-frame) lookahead filter never depends on samples >3 frames in the future."""
        rng = np.random.default_rng(7)
        a = rng.normal(size=80)
        b = a.copy()
        b[45:] = rng.normal(size=35) * 10.0

        y_a = buffered_lookahead_150ms(a, past=7, future=3)
        y_b = buffered_lookahead_150ms(b, past=7, future=3)
        # Up to index 41 (since 41 + 3 = 44 < 45), outputs must be identical
        np.testing.assert_allclose(y_a[:42], y_b[:42], err_msg="buffered_lookahead_150ms leaked beyond 3 frames!")

    def test_03_parent_captures_untouched(self):
        """Verify all parent N0 capture files match the original SHA-256 digests."""
        ref_res = json.loads(
            (HERE.parent / "experiments" / "2026-10-26_spatial_fingerprint" / "presence01" / "results.json").read_text(encoding="utf-8")
        )
        for cap, files in ref_res["sources_sha256"].items():
            for p_str, expected_sha in files.items():
                actual_sha = hashlib.sha256(Path(p_str).read_bytes()).hexdigest()
                self.assertEqual(actual_sha, expected_sha, f"SHA-256 mismatch on {p_str}")

    def test_04_unified_results_contract(self):
        """Verify exp06_unified_master.json exists and passes both predeclared screens."""
        res = json.loads((HERE / "exp06_unified_master.json").read_text(encoding="utf-8"))
        win = res["holdouts"]["argon_anchored_lookahead150ms"]
        self.assertTrue(win["real_screen_pass"])
        self.assertTrue(win["mix_screen_pass"])
        self.assertTrue(win["both_screens_pass"])
        self.assertGreaterEqual(win["gain_vs_broad_causal"], 0.05)
        self.assertLessEqual(win["pooled"]["false_owner"], 0.05)
        self.assertLessEqual(win["worst_capture_fpr"], 0.10)

        # Also verify 0 ms causal winner passes Real-Capture screen
        c0 = res["holdouts"]["argon_t8_edge_bilateral_0ms"]
        self.assertTrue(c0["real_screen_pass"])
        self.assertGreaterEqual(c0["gain_vs_broad_causal"], 0.05)
        self.assertLessEqual(c0["pooled"]["false_owner"], 0.05)
        self.assertLessEqual(c0["worst_capture_fpr"], 0.10)


if __name__ == "__main__":
    unittest.main()
