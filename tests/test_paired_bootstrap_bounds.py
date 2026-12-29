import unittest
from metricon.evaluation.metrics import cluster_intervals, paired_comparison

class PairedBootstrapBounds(unittest.TestCase):
    def test_rejects_invalid_repetition_counts_even_without_cluster_support(self):
        for count in (0, 1, 19, 5001, 20.5, True):
            for groups in (["a", "b"], ["a", "a"]):
                with self.subTest(count=count, groups=groups):
                    with self.assertRaisesRegex(ValueError, "bootstrap configuration"):
                        paired_comparison([0,1], [.3,.7], [.4,.6], groups, count)

    def test_cluster_bootstrap_rejects_nonintegral_count_before_support_check(self):
        with self.assertRaisesRegex(ValueError, "bootstrap configuration"):
            cluster_intervals([0,1], [.3,.7], ["a","a"], 20.5)

    def test_minimum_supported_count(self):
        result = paired_comparison([0,1], [.3,.7], [.3,.7], ["a","b"], 20)
        self.assertEqual(result["repetitions"], 20)
        self.assertEqual(result["lower"], 0)

    def test_adjacent_probabilities_preserve_signed_paired_log_loss_delta(self):
        import math
        from decimal import Decimal, localcontext

        for label in (0, 1):
            for probability in (1e-6, 0.01, 0.125, 0.49, 0.9, 0.99):
                neighbor = math.nextafter(probability, 1.0)
                with localcontext() as context:
                    context.prec = 80
                    a = Decimal.from_float(probability)
                    b = Decimal.from_float(neighbor)
                    expected = float((b / a).ln() if label else ((1 - b) / (1 - a)).ln())
                with self.subTest(label=label, probability=probability):
                    forward = paired_comparison([label] * 2, [probability] * 2,
                                                [neighbor] * 2, ["a", "b"], 20)
                    reverse = paired_comparison([label] * 2, [neighbor] * 2,
                                                [probability] * 2, ["a", "b"], 20)
                    actual = forward["log_loss_a_minus_b"]
                    self.assertNotEqual(expected, 0.0)
                    self.assertTrue(math.isclose(actual, expected, rel_tol=2e-14, abs_tol=0.0),
                                    (actual, expected))
                    self.assertEqual(reverse["log_loss_a_minus_b"], -actual)
                    self.assertEqual(forward["lower"], actual)
                    self.assertEqual(forward["upper"], actual)
                    self.assertFalse(forward["weighting_sensitivity"]["strict_direction_reversal"])
