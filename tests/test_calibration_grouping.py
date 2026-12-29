"""Calibration grouping: compare the full public result with the mask oracle."""
import numpy as np

from metricon.analytics.statistics import wilson
from metricon.evaluation.metrics import calibration_curve


def literal(y, p, bins):
    edges = np.asarray([k / bins for k in range(1, bins)])
    idx = np.searchsorted(edges, p, side="right")
    error = 0.0
    rows = []
    for bucket in range(bins):
        mask = idx == bucket
        n = int(mask.sum())
        hits = int(y[mask].sum())
        mean = float(p[mask].mean()) if n else None
        if n:
            error += n * abs(mean - hits / n)
        rows.append({
            "bin": bucket, "left": bucket / bins, "right": (bucket + 1) / bins,
            "n": n, "prediction": mean, "observed": wilson(hits, n),
        })
    return {
        "bins": rows, "ece": error / len(y) if len(y) else None,
        "method": "Equal-width bins; ECE is weighted absolute observed-minus-predicted gap",
        "empty_bins": "unknown", "bin_count": bins,
    }


def test_grouped_calibration_exactly_preserves_mask_oracle_and_edges():
    rng = np.random.default_rng(313)
    for bins in (2, 10, 31, 32, 64, 100):
        boundaries = np.asarray([k / bins for k in range(1, bins)])
        edge_scores = np.concatenate((
            [0., 1.], boundaries, np.nextafter(boundaries, 0),
            np.nextafter(boundaries, 1),
        ))
        for n in (0, 32, 4095, 4096, 32768):
            for p in (rng.random(n), np.resize(edge_scores, n), np.full(n, 0.5)):
                y = rng.integers(0, 2, size=n, dtype=np.int8)
                assert calibration_curve(y, p, bins) == literal(y, p, bins)
