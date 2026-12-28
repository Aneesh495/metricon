"""Independent separate-projection oracle for the actual analytics summary."""
import math
from statistics import median
from time import perf_counter

import numpy as np

from metricon.analytics.statistics import quantile_summary


def literal(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    if not len(a):
        return {"n": 0, "median": None, "q25": None, "q75": None, "p90": None, "mean": None}
    return {"n": len(a), "median": float(np.median(a)),
            "q25": float(np.quantile(a, .25)), "q75": float(np.quantile(a, .75)),
            "p90": float(np.quantile(a, .9)), "mean": math.fsum(float(x) for x in a) / len(a)}


def test_shared_projection_matches_separate_quantiles_bitwise():
    rng = np.random.default_rng(143526)
    for n in (1, 2, 3, 7, 32, 127, 1024):
        for _ in range(16):
            a = rng.integers(-32, 33, n).astype(float) / 3
            a[::11] = np.nan
            a[::17] = np.inf
            for values in (a, a[::-1], rng.normal(size=n)):
                expected, actual = literal(values), quantile_summary(values)
                assert actual["n"] == expected["n"]
                for key in ("median", "q25", "q75", "p90", "mean"):
                    if expected[key] is None:
                        assert actual[key] is None
                    else:
                        assert actual[key].hex() == expected[key].hex()


def test_whole_summary_paired_workload(capsys):
    rng = np.random.default_rng(143527)
    a = rng.normal(size=120_000)
    a[::13] = 0.0
    changes = {False: [], True: []}
    for repetition in range(5):
        result = {}
        for optimized in (False, True) if repetition % 2 == 0 else (True, False):
            start = perf_counter()
            result[optimized] = (quantile_summary if optimized else literal)(a)
            changes[optimized].append((perf_counter() - start) * 1000)
        assert result[False] == result[True]
    with capsys.disabled():
        print(f"shared quantile whole summary n=120000 separate={median(changes[False]):.3f}ms shared={median(changes[True]):.3f}ms")
