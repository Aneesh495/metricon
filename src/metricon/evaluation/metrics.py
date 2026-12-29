from __future__ import annotations

from numbers import Integral
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score

from metricon.analytics.statistics import wilson
from metricon.models.base import probabilities


def inputs(y: Any, p: Any) -> tuple[np.ndarray, np.ndarray]:
    outcomes = np.asarray(y)
    predictions = np.asarray(p, dtype=float)
    if outcomes.ndim != 1 or predictions.ndim != 1 or outcomes.shape != predictions.shape:
        raise ValueError("Labels and predictions must be aligned one-dimensional arrays")
    if not np.all(np.isin(outcomes, [0, 1])):
        raise ValueError("Labels must be binary")
    if not np.all(np.isfinite(predictions)) or np.any(predictions < 0) or np.any(predictions > 1):
        raise ValueError("Probabilities must be finite and in [0,1]")
    return outcomes.astype(np.int8), probabilities(predictions)


def binary_rank_support(y: Any, p: Any) -> dict[str, Any]:
    """Exact empirical pair counts on original validated scores, without clipping.

    Logarithmic losses need protected endpoints; rank comparisons do not.
    Clipping can create artificial ties. Single-class support has no AUC.
    """
    outcomes, _ = inputs(y, p)
    raw = np.asarray(p, dtype=float)
    positive = raw[outcomes == 1]
    negative = np.sort(raw[outcomes == 0])
    lower = np.searchsorted(negative, positive, side="left")
    upper = np.searchsorted(negative, positive, side="right")
    wins = int(lower.sum())
    ties = int((upper - lower).sum())
    pairs = int(len(positive)) * int(len(negative))
    return {"pairs": pairs, "wins": wins, "ties": ties,
            "losses": pairs - wins - ties,
            "auroc": (2 * wins + ties) / (2 * pairs) if pairs else None}


def calibration_curve(y: np.ndarray, p: np.ndarray, bins: int = 10) -> dict[str, Any]:
    y, _ = inputs(y, p)
    # Endpoint clipping is for logarithmic losses only. Calibration bins
    # and observed-minus-predicted gaps use the original forecast values.
    p = np.asarray(p, dtype=float)
    if (isinstance(bins, (bool, np.bool_)) or not isinstance(bins, Integral)
            or not 2 <= bins <= 100):
        raise ValueError("Calibration bins must be integer 2..100")
    bins = int(bins)
    # Compare directly against the reported boundaries. Multiplication by
    # the bin count can round the predecessor of a boundary up to an integer.
    # Internal left edges are inclusive; the last bucket also contains one.
    edges = np.asarray([k / bins for k in range(1, bins)], dtype=float)
    index = np.searchsorted(edges, p, side="right")
    # For fine calibration curves, group once rather than allocate and scan
    # a full-length mask per bucket. A stable integer sort retains original
    # within-bucket order, so NumPy's means and all published values agree
    # exactly with the direct masks. Keep the small/default path allocation-light.
    groups = None
    if bins >= 32 and len(y) >= 4096:
        order = np.argsort(index, kind="stable")
        counts = np.bincount(index, minlength=bins)
        stops = np.cumsum(counts)
        groups = y[order], p[order], stops - counts, stops
    rows = []
    error = 0.0
    for bucket in range(bins):
        if groups is None:
            mask = index == bucket
            observed_values, forecast_values = y[mask], p[mask]
        else:
            ordered_y, ordered_p, starts, stops = groups
            observed_values = ordered_y[starts[bucket]:stops[bucket]]
            forecast_values = ordered_p[starts[bucket]:stops[bucket]]
        n = len(observed_values)
        successes = int(observed_values.sum())
        mean_prediction = float(forecast_values.mean()) if n else None
        mean_observed = successes / n if n else None
        if n:
            error += n * abs(mean_prediction - mean_observed)
        rows.append(
            {
                "bin": bucket,
                "left": bucket / bins,
                "right": (bucket + 1) / bins,
                "n": n,
                "prediction": mean_prediction,
                "observed": wilson(successes, n),
            }
        )
    return {
        "bins": rows,
        "ece": error / len(y) if len(y) else None,
        "method": "Equal-width bins; ECE is weighted absolute observed-minus-predicted gap",
        "empty_bins": "unknown",
        "bin_count": bins,
    }


def metric_summary(y: Any, p: Any, bins: int = 10) -> dict[str, Any]:
    outcomes, predictions = inputs(y, p)
    raw_scores = np.asarray(p, dtype=float)
    n = len(outcomes)
    if n == 0:
        return {
            "n": 0,
            "positives": 0,
            "class_balance": None,
            "log_loss": None,
            "brier": None,
            "auroc": None,
            "accuracy": wilson(0, 0),
            "calibration": calibration_curve(outcomes, raw_scores, bins),
        }
    losses = -(outcomes * np.log(predictions) + (1 - outcomes) * np.log1p(-predictions))
    correct = int(np.sum((predictions >= 0.5) == outcomes))
    auroc = binary_rank_support(outcomes, p)["auroc"]
    return {
        "n": n,
        "positives": int(outcomes.sum()),
        "class_balance": float(outcomes.mean()),
        "log_loss": float(losses.mean()),
        "brier": float(np.mean((raw_scores - outcomes) ** 2)),
        "auroc": auroc,
        "auroc_eligible": auroc is not None,
        "accuracy": wilson(correct, n),
        "threshold": 0.5,
        "calibration": calibration_curve(outcomes, raw_scores, bins),
    }


def _weighted_auc_rank_plan(outcomes: np.ndarray, scores: np.ndarray):
    _, groups = np.unique(scores, return_inverse=True)
    positive = outcomes == 1
    return positive, groups[positive], groups[~positive], int(groups.max()) + 1 if groups.size else 0


def _weighted_auc_from_plan(outcomes, scores, row_weights, plan):
    positive, pos_groups, neg_groups, size = plan
    # Keep integer weighted pair counts exact within the signed 64-bit bound.
    # Fall back to the original implementation outside the proved range.
    if int(row_weights.max(initial=0)) * len(row_weights) > 2**31:
        if not row_weights[positive].sum() or not row_weights[~positive].sum():
            return None
        return float(roc_auc_score(outcomes, scores, sample_weight=row_weights))
    pos = np.bincount(pos_groups, weights=row_weights[positive], minlength=size).astype(np.int64)
    neg = np.bincount(neg_groups, weights=row_weights[~positive], minlength=size).astype(np.int64)
    pairs = int(pos.sum()) * int(neg.sum())
    if not pairs:
        return None
    wins = int(pos @ (np.cumsum(neg) - neg))
    ties = int(pos @ neg)
    return (2 * wins + ties) / (2 * pairs)


def _learner_clusters(learners: list[str], n: int) -> tuple[np.ndarray, np.ndarray]:
    if len(learners) != n or any(not isinstance(name, str) or not name.strip() for name in learners):
        raise ValueError("Learner clusters must be aligned, nonempty string identifiers")
    return np.unique(learners, return_inverse=True)


def cluster_intervals(
    y: Any,
    p: Any,
    learners: list[str],
    repetitions: int = 200,
    seed: int = 0,
    confidence: float = 0.95,
) -> dict[str, Any]:
    outcomes, predictions = inputs(y, p)
    raw_scores = np.asarray(p, dtype=float)
    if (isinstance(repetitions, bool) or not isinstance(repetitions, Integral)
            or not 20 <= repetitions <= 5000 or not 0 < confidence < 1):
        raise ValueError("Invalid bootstrap configuration")
    clusters, inverse = _learner_clusters(learners, len(outcomes))
    if len(clusters) < 2:
        return {
            "available": False,
            "reason": "At least two independent learner clusters are needed.",
            "clusters": len(clusters),
        }
    loss = -(outcomes * np.log(predictions) + (1 - outcomes) * np.log1p(-predictions))
    values = {
        "log_loss": loss,
        "brier": (raw_scores - outcomes) ** 2,
        "accuracy": ((predictions >= 0.5) == outcomes).astype(float),
    }
    totals = {
        key: np.bincount(inverse, weights=value, minlength=len(clusters))
        for key, value in values.items()
    }
    counts = np.bincount(inverse, minlength=len(clusters))
    rng = np.random.default_rng(seed)
    samples: dict[str, list[float]] = {key: [] for key in totals}
    auc_samples = []
    rank_plan = _weighted_auc_rank_plan(outcomes, raw_scores)
    for _ in range(repetitions):
        chosen = rng.integers(0, len(clusters), len(clusters))
        weights = np.bincount(chosen, minlength=len(clusters))
        denominator = weights @ counts
        for key, total in totals.items():
            samples[key].append(float(weights @ total / denominator))
        row_weights = weights[inverse]
        auc = _weighted_auc_from_plan(outcomes, raw_scores, row_weights, rank_plan)
        if auc is not None:
            auc_samples.append(auc)
    tail = (1 - confidence) / 2
    intervals = {
        key: {
            "lower": float(np.quantile(value, tail)),
            "upper": float(np.quantile(value, 1 - tail)),
        }
        for key, value in samples.items()
    }
    return {
        "available": True,
        "clusters": len(clusters),
        "repetitions": repetitions,
        "seed": seed,
        "confidence": confidence,
        "method": "Learner-cluster percentile bootstrap, whole histories preserved",
        "intervals": intervals,
        "auroc_interval": {
            "lower": float(np.quantile(auc_samples, tail)),
            "upper": float(np.quantile(auc_samples, 1 - tail)),
            "eligible_draws": len(auc_samples),
        }
        if auc_samples
        else None,
    }


def paired_comparison(
    y: Any, a: Any, b: Any, learners: list[str], repetitions: int = 200, seed: int = 0
) -> dict[str, Any]:
    if (isinstance(repetitions, bool) or not isinstance(repetitions, Integral)
            or not 20 <= repetitions <= 5000):
        raise ValueError("Invalid bootstrap configuration")
    outcomes, pa = inputs(y, a)
    _, pb = inputs(y, b)
    # Compute the paired log ratio directly: two rounded logarithms can
    # coincide even when the represented predictions differ. Order the
    # positive denominator first, making the signed result antisymmetric
    # under swapping models and avoiding log1p arguments close to -1.
    delta = pb - pa
    magnitude = np.abs(delta)
    direction = np.sign(delta)
    ratio_positive = np.log1p(magnitude / np.minimum(pa, pb))
    ratio_negative = np.log1p(magnitude / (1 - np.maximum(pa, pb)))
    paired_delta = np.where(outcomes == 1, direction * ratio_positive, -direction * ratio_negative)
    clusters, inverse = _learner_clusters(learners, len(outcomes))
    if len(clusters) < 2:
        return {
            "available": False,
            "reason": "Paired resampling needs at least two learner clusters",
        }
    difference = np.bincount(inverse, weights=paired_delta, minlength=len(clusters))
    counts = np.bincount(inverse, minlength=len(clusters))
    rng = np.random.default_rng(seed)
    samples = []
    equal_cluster_samples = []
    cluster_means = difference / counts
    pooled_estimate = float(np.mean(paired_delta))
    equal_cluster_estimate = float(np.mean(cluster_means))
    for _ in range(repetitions):
        weights = np.bincount(
            rng.integers(0, len(clusters), len(clusters)), minlength=len(clusters)
        )
        samples.append(float(weights @ difference / (weights @ counts)))
        # Same draw, different estimand: one equally weighted mean per sampled
        # cluster, rather than allowing long histories to dominate the draw.
        equal_cluster_samples.append(float(weights @ cluster_means / weights.sum()))
    # Do not signal a strict reversal when either estimate is merely
    # floating-point noise around zero.
    zero_tolerance = float(64 * np.finfo(float).eps * max(1.0, np.max(np.abs(cluster_means))))
    strict_reversal = (
        (pooled_estimate < -zero_tolerance and equal_cluster_estimate > zero_tolerance)
        or (pooled_estimate > zero_tolerance and equal_cluster_estimate < -zero_tolerance)
    )
    return {
        "available": True,
        "n": len(outcomes),
        "clusters": len(clusters),
        "log_loss_a_minus_b": pooled_estimate,
        "lower": float(np.quantile(samples, 0.025)),
        "upper": float(np.quantile(samples, 0.975)),
        "repetitions": repetitions,
        "seed": seed,
        "method": "Paired learner-cluster bootstrap",
        "weighting_sensitivity": {
            "row_weighted_log_loss_delta": pooled_estimate,
            "equal_cluster_log_loss_delta": equal_cluster_estimate,
            "equal_cluster_interval": {
                "lower": float(np.quantile(equal_cluster_samples, 0.025)),
                "upper": float(np.quantile(equal_cluster_samples, 0.975)),
            },
            "row_minus_equal_cluster": pooled_estimate - equal_cluster_estimate,
            "strict_direction_reversal": bool(strict_reversal),
            "zero_tolerance": zero_tolerance,
            "cluster_rows_min": int(counts.min()),
            "cluster_rows_max": int(counts.max()),
            "scope": "Two paired descriptive estimands on identical rows; neither selects a model.",
        },
        "interpretation": "Negative differences favor model A; interval overlap with zero is inconclusive.",
    }
