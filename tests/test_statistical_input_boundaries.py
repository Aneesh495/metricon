import math
import unittest
import numpy as np
from metricon.analytics.statistics import beta_summary, midrank_percentile, wilson


class StatisticalInputTests(unittest.TestCase):
    def test_wilson_extreme_confidence_does_not_round_quantile_to_one(self):
        confidence = math.nextafter(1.0, 0.0)
        for hits, count in [(0, 1), (1, 1), (23, 100)]:
            interval = wilson(hits, count, confidence)
            self.assertTrue(math.isfinite(interval["lower"]))
            self.assertTrue(math.isfinite(interval["upper"]))
            self.assertLessEqual(interval["lower"], hits / count)
            self.assertGreaterEqual(interval["upper"], hits / count)
        self.assertGreater(wilson(1, 1, confidence)["lower"], 0)
        self.assertLess(wilson(0, 1, confidence)["upper"], 1)

    def test_beta_rejects_nonfinite_priors_and_invalid_confidence(self):
        for kwargs in [{"alpha": math.nan}, {"beta_prior": math.inf},
                       {"confidence": 0}, {"confidence": 1}, {"confidence": math.nan}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                beta_summary(1, 2, **kwargs)
        report = beta_summary(1, 2)
        self.assertAlmostEqual(report["mean"], .5)

    def test_unknown_target_has_no_percentile(self):
        peers = np.array([1., 2., 3., np.nan])
        for value in [np.nan, np.inf, -np.inf]:
            self.assertIsNone(midrank_percentile(value, peers))
        self.assertEqual(midrank_percentile(2, peers), 50)
