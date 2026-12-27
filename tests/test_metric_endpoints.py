import math
import numpy as np

from metricon.evaluation.metrics import calibration_curve, cluster_intervals, metric_summary


def test_exact_perfect_endpoint_forecasts_have_no_brier_or_calibration_error():
    labels = [0, 1, 0, 1]
    scores = [0.0, 1.0, 0.0, 1.0]
    summary = metric_summary(labels, scores)
    assert summary["brier"] == 0.0
    assert summary["calibration"]["ece"] == 0.0
    assert summary["calibration"]["bins"][0]["prediction"] == 0.0
    assert summary["calibration"]["bins"][-1]["prediction"] == 1.0
    assert calibration_curve(labels, scores)["ece"] == 0.0
    assert summary["auroc"] == 1.0
    # Log loss intentionally remains protected at logarithmic endpoints.
    assert math.isfinite(summary["log_loss"])
    interval = cluster_intervals(labels, scores, ["a", "a", "b", "b"], 20)
    assert interval["intervals"]["brier"] == {"lower": 0.0, "upper": 0.0}


def test_near_endpoints_use_raw_probability_for_squared_error_and_bins():
    scores = np.array([5e-10, 1.0 - 5e-10, 0.0, 1.0])
    labels = np.array([0, 1, 1, 0])
    expected = float(np.mean((scores - labels) ** 2))
    report = metric_summary(labels, scores, bins=4)
    assert report["brier"] == expected
    low = scores[:1].tolist() + [0.0]
    high = [scores[1], 1.0]
    assert report["calibration"]["bins"][0]["prediction"] == float(np.mean(low))
    assert report["calibration"]["bins"][3]["prediction"] == float(np.mean(high))
    assert math.isfinite(report["log_loss"])
