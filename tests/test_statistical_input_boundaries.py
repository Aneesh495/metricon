import math
import sys
from fractions import Fraction
import unittest
import numpy as np
from metricon.analytics.statistics import beta_summary, midrank_percentile, quantile_summary, wilson


class StatisticalInputTests(unittest.TestCase):
    def test_binomial_counts_require_actual_integers_and_preserve_wide_numpy_counts(self):
        for fn in (wilson, beta_summary):
            for hits, total in ((0.5, 2), (1, 2.5), (True, 2), (1, False), (np.bool_(True), 2)):
                with self.subTest(function=fn.__name__, hits=hits, total=total), self.assertRaises(ValueError):
                    fn(hits, total)
            n = 10_000_000_000
            self.assertEqual(fn(np.int64(n//2), np.int64(n)), fn(n//2, n))
            report = fn(np.int64(1), np.int64(2))
            self.assertIs(type(report["n"]), int)
            self.assertIs(type(report["successes"]), int)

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

    def test_beta_preserves_positive_prior_after_count_cancellation(self):
        prior = 2.0 ** -54
        for count in (1, 17, 100):
            with self.subTest(count=count):
                report = beta_summary(count, count, beta_prior=prior)
                self.assertEqual(report["beta"], prior)
                self.assertTrue(math.isfinite(report["lower"]))
                self.assertTrue(math.isfinite(report["upper"]))
                self.assertLessEqual(report["lower"], report["upper"])
        report = beta_summary(1, 2, confidence=math.nextafter(1.0, 0.0))
        self.assertGreater(report["lower"], 0.0)
        self.assertLess(report["upper"], 1.0)
        self.assertAlmostEqual(report["lower"], 1.0 - report["upper"], places=14)
        self.assertEqual(beta_summary(1, 2)["beta"], 2)

    def test_unknown_target_has_no_percentile(self):
        peers = np.array([1., 2., 3., np.nan])
        for value in [np.nan, np.inf, -np.inf]:
            self.assertIsNone(midrank_percentile(value, peers))
        self.assertEqual(midrank_percentile(2, peers), 50)

    def test_finite_extreme_quantiles_and_mean_round_after_interpolation(self):
        maximum = sys.float_info.max
        # Independent exact interpolation for small synthetic populations.
        for samples in ([maximum, maximum], [-maximum, maximum],
                        [-maximum, 0., maximum], [maximum, -maximum, 3.],
                        [maximum, maximum, -maximum, float("nan")]):
            values = sorted(Fraction.from_float(x) for x in samples if math.isfinite(x))
            result = quantile_summary(samples)
            self.assertEqual(result["n"], len(values))
            self.assertEqual(result["mean"], float(sum(values) / len(values)))
            for key, p in [("median", Fraction(1, 2)), ("q25", Fraction(1, 4)),
                           ("q75", Fraction(3, 4)), ("p90", Fraction(9, 10))]:
                index = p * (len(values) - 1)
                i = index.numerator // index.denominator
                expected = values[i] + (values[min(i + 1, len(values) - 1)] - values[i]) * (index - i)
                self.assertEqual(result[key], float(expected), (samples, key))
        self.assertEqual(quantile_summary([0., 1., 2.])["mean"], 1.)
        self.assertEqual(quantile_summary([])["mean"], None)


    def test_subnormal_quantiles_and_cancelling_mean(self):
        unit = math.ulp(0.0)
        for a in range(-8, 9):
            for b in range(a, 9):
                result = quantile_summary([a * unit, b * unit])
                for key, p in [("median", Fraction(1, 2)), ("q25", Fraction(1, 4)),
                               ("q75", Fraction(3, 4)), ("p90", Fraction(9, 10))]:
                    exact = (a * (1 - p) + b * p) * Fraction.from_float(unit)
                    self.assertEqual(result[key], float(exact), (a, b, key))
        self.assertEqual(quantile_summary([1e16, 1.0, -1e16])["mean"], 1.0 / 3.0)
        self.assertEqual(quantile_summary([-1e16, -1.0, 1e16])["mean"], -1.0 / 3.0)

    def test_evaluation_rejects_nontext_or_missing_learner_clusters(self):
        from metricon.evaluation.metrics import cluster_intervals, paired_comparison
        y = [0, 1]
        a = [0.25, 0.75]
        b = [0.5, 0.5]
        for learners in ([1, "1"], ["", "b"], [" ", "b"], [["a"], ["b"]]):
            for fn, args in ((cluster_intervals, (y,a,learners)), (paired_comparison,(y,a,b,learners))):
                with self.subTest(learners=learners, function=fn.__name__), self.assertRaises(ValueError):
                    fn(*args, repetitions=20)
        self.assertTrue(cluster_intervals(y, a, ["a", "b"], repetitions=20)["available"])

    def test_calibration_requires_an_integral_bin_count(self):
        from metricon.evaluation.metrics import calibration_curve
        for bins in (2.5, 3.0, True, np.bool_(True), float("nan")):
            with self.subTest(bins=bins), self.assertRaises(ValueError):
                calibration_curve(np.array([0, 1]), np.array([0.1, 0.9]), bins)
        self.assertEqual(calibration_curve(np.array([0, 1]), np.array([0.1, 0.9]), np.int64(3))["bin_count"], 3)


    def test_calibration_assigns_adjacent_float_values_by_reported_bin_edges(self):
        from metricon.evaluation.metrics import calibration_curve

        # Independent scalar comparison to the exact reported Python-float
        # boundaries, including their immediately adjacent representations.
        for bins in range(2, 101):
            edges = [k / bins for k in range(bins + 1)]
            p = [0., 1.]
            for edge in edges[1:-1]:
                p.extend([math.nextafter(edge, 0.), edge, math.nextafter(edge, 1.)])
            y = [i % 2 for i in range(len(p))]
            report = calibration_curve(np.array(y), np.array(p), bins)
            for k, row in enumerate(report["bins"]):
                indices = [i for i, value in enumerate(p)
                           if edges[k] <= value
                           and (value < edges[k+1] or (k == bins-1 and value == 1.))]
                self.assertEqual(row["n"], len(indices), (bins, k))
                self.assertAlmostEqual(row["prediction"], math.fsum(p[i] for i in indices) / len(indices))
            discrepancy = sum(
                abs(math.fsum(p[i] - y[i] for i in range(len(p))
                              if edges[k] <= p[i] and
                              (p[i] < edges[k+1] or (k == bins-1 and p[i] == 1.))))
                for k in range(bins)
            ) / len(p)
            self.assertAlmostEqual(report["ece"], discrepancy, places=14)

    def test_wilson_wide_integer_denominators_against_decimal_reference(self):
        from decimal import Decimal, localcontext
        from scipy.stats import norm
        z = Decimal.from_float(float(norm.isf((1 - 0.95) / 2)))
        for hits, n in ((0, 10**200), (1, 10**200), (10**200//2, 10**200),
                        (10**200, 10**200), (10**30, 10**330), (0, 10**324)):
            with self.subTest(hits=hits, observations=n), localcontext() as ctx:
                ctx.prec = 100
                count = Decimal(n)
                p = Decimal(hits) / count
                ratio = z*z/count
                center = (p + ratio/2)/(1+ratio)
                half = (ratio*(p*(1-p)+ratio/4)).sqrt()/(1+ratio)
                if hits == 0:
                    expected = (0.0, float(ratio/(1+ratio)))
                elif hits == n:
                    expected = (float(1/(1+ratio)), 1.0)
                else:
                    expected = (float(max(Decimal(0), center-half)),
                                float(min(Decimal(1), center+half)))
                actual = wilson(hits, n)
                for key,wanted in zip(("lower","upper"), expected):
                    self.assertTrue(math.isfinite(actual[key]))
                    self.assertTrue(math.isclose(actual[key], wanted, rel_tol=2e-14,
                                                 abs_tol=math.ulp(wanted)), (key, actual, wanted))
                self.assertLessEqual(actual["lower"], actual["estimate"])
                self.assertGreaterEqual(actual["upper"], actual["estimate"])
