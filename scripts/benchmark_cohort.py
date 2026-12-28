"""Paired exact-source cohort benchmark; run with project dependencies installed."""
import argparse
import importlib.util
import json
import random
import statistics
import sys
import time
from pathlib import Path


def load_source(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def population(components, learners, items, repeats):
    rows = []
    for component in range(components):
        for learner in range(learners):
            for item in range(items):
                for repeat in range(repeats):
                    rows.append({
                        "source_namespace": f"ns{component:06}",
                        "learner_id": f"u{learner}",
                        "question_id": f"q{item}",
                        "correct": (learner + item + repeat) % 2 == 0,
                        "identity": len(rows),
                    })
    random.Random(38).shuffle(rows)
    return rows


def timed(module, rows):
    restrictions = module.CohortRestrictions(1, 1, 1, 1, True)
    started = time.perf_counter()
    value = module.eligible_cohort(rows, restrictions)
    return (time.perf_counter() - started) * 1000, value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    old = load_source("baseline_cohort", args.baseline)
    new = load_source("candidate_cohort", args.candidate)
    for components, learners, items, repeats in [
        (1, 50, 40, 1), (1, 50, 40, 5), (128, 4, 3, 2),
        (1024, 2, 2, 2), (4096, 2, 2, 1),
    ]:
        rows = population(components, learners, items, repeats)
        before, after = [], []
        for trial in range(3):
            if trial % 2:
                candidate = timed(new, rows)
                baseline = timed(old, rows)
            else:
                baseline = timed(old, rows)
                candidate = timed(new, rows)
            assert baseline[1] == candidate[1]
            before.append(baseline[0])
            after.append(candidate[0])
        print(json.dumps({
            "components": components, "rows": len(rows), "repeats": repeats,
            "baseline_ms": statistics.median(before), "candidate_ms": statistics.median(after),
            "exact_output": True,
        }))


if __name__ == "__main__":
    main()
