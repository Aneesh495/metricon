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
