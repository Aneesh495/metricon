from __future__ import annotations

import math
import sys
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.stats import beta, norm


def _binomial_counts(successes, observations) -> tuple[int, int]:
    for value in (successes, observations):
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
            raise ValueError("Successes and observations must be integer counts")
    # Python integers avoid fixed-width NumPy overflow in n**2 and residuals.
    return int(successes), int(observations)


def wilson(successes: int, observations: int, confidence: float = 0.95) -> dict[str, Any]:
    successes, observations = _binomial_counts(successes, observations)
    if observations < 0 or successes < 0 or successes > observations:
        raise ValueError("Invalid numerator or denominator")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if observations == 0:
        return {
            "estimate": None,
            "lower": None,
            "upper": None,
            "n": 0,
            "successes": 0,
            "method": "Wilson",
            "confidence": confidence,
        }
    z = float(norm.isf((1 - confidence) / 2))
    p = successes / observations
    if observations.bit_length() <= 500:
        # Keep the ordinary-count arithmetic and its established rounding.
        denominator = 1 + z * z / observations
        center = (p + z * z / (2 * observations)) / denominator
        half = z * math.sqrt(p * (1 - p) / observations + z * z / (4 * observations**2)) / denominator
        lower, upper = max(0.0, center - half), min(1.0, center + half)
    else:
        # Normalize n by an even power of two before taking its square root.
        # This preserves representable sqrt(1/n) even when 1/n underflows.
        shift = ((observations.bit_length() - 1) // 2) * 2
        normalized = observations / (1 << shift)
        root_scale = math.ldexp(1.0 / math.sqrt(normalized), -shift // 2)
        ratio = float(Fraction.from_float(z * z) / observations)
        denominator = 1 + ratio
        if successes == 0:
            lower, upper = 0.0, ratio / denominator
        elif successes == observations:
            lower, upper = 1.0 / denominator, 1.0
        else:
            q = (observations - successes) / observations
            scaled_z = z * root_scale
            center = (p + ratio / 2) / denominator
            half = scaled_z * math.hypot(math.sqrt(p) * math.sqrt(q), scaled_z / 2) / denominator
            lower, upper = max(0.0, center - half), min(1.0, center + half)
    return {
        "estimate": p,
        "lower": lower,
        "upper": upper,
        "n": observations,
        "successes": successes,
        "method": "Wilson",
        "confidence": confidence,
    }


def beta_summary(
    successes: int,
    observations: int,
    alpha: float = 1,
    beta_prior: float = 1,
    confidence: float = 0.95,
) -> dict[str, Any]:
    successes, observations = _binomial_counts(successes, observations)
    if (
        observations < successes
        or successes < 0
        or observations < 0
        or not math.isfinite(alpha)
        or not math.isfinite(beta_prior)
        or alpha <= 0
        or beta_prior <= 0
        or not 0 < confidence < 1
    ):
        raise ValueError("Invalid Beta posterior inputs")
    a = alpha + successes
    # Subtract integer counts first: adding and then cancelling the
    # success count can round a small positive prior down to zero.
    b = beta_prior + (observations - successes)
    tail = (1 - confidence) / 2
    return {
        "mean": a / (a + b),
        "lower": float(beta.ppf(tail, a, b)),
        "upper": float(beta.isf(tail, a, b)),
        "alpha": a,
        "beta": b,
        "n": observations,
        "successes": successes,
        "confidence": confidence,
        "interpretation": "Observed performance probability, not latent mastery",
    }


def quantile_summary(values: list[float] | np.ndarray) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) == 0:
        return {"n": 0, "median": None, "q25": None, "q75": None, "p90": None, "mean": None}
    # A finite mean or interpolated quantile need not have representable
    # intermediate sums or differences. Use exact represented operands
    # when either operation could overflow or intermediate subnormal
    # interpolation would round away an integer unit.
    magnitudes = np.abs(array)
    if (float(np.max(magnitudes)) > sys.float_info.max / max(2, len(array))
            or np.any((magnitudes > 0) & (magnitudes < sys.float_info.min))):
        ordered = sorted(Fraction.from_float(float(x)) for x in array)
        def linear_quantile(p: Fraction) -> float:
            index = p * (len(ordered) - 1)
            lo, remainder = divmod(index.numerator, index.denominator)
            weight = Fraction(remainder, index.denominator)
            hi = min(lo + 1, len(ordered) - 1)
            return float(ordered[lo] * (1 - weight) + ordered[hi] * weight)
        return {
            "n": len(ordered),
            "median": linear_quantile(Fraction(1, 2)),
            "q25": linear_quantile(Fraction(1, 4)),
            "q75": linear_quantile(Fraction(3, 4)),
            "p90": linear_quantile(Fraction(9, 10)),
            "mean": float(sum(ordered, Fraction(0)) / len(ordered)),
        }
    # A single multi-kth partition serves all three linear order statistics.
    # Keep the median reduction separate: its even midpoint arithmetic is
    # deliberately the existing NumPy median, not the quantile lerp.
    q25, q75, p90 = np.quantile(array, [0.25, 0.75, 0.9])
    return {
        "n": len(array),
        "median": float(np.median(array)),
        "q25": float(q25),
        "q75": float(q75),
        "p90": float(p90),
        "mean": math.fsum(float(x) for x in array) / len(array),
    }


def midrank_percentile(value: float, peers: np.ndarray) -> float | None:
    if not math.isfinite(value):
        return None
    array = np.asarray(peers, dtype=float)
    array = array[np.isfinite(array)]
    if not len(array):
        return None
    return float(100 * (np.sum(array < value) + 0.5 * np.sum(array == value)) / len(array))
