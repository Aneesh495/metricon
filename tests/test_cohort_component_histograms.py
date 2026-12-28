"""Cohort graph evidence and complexity controls on synthetic populations."""
from collections import Counter

import pytest

from metricon.models import cohort


def population(components, learners, items, repeats):
    rows = []
    for component in range(components):
        for learner in range(learners):
            for question in range(items):
                for repeat in range(repeats):
                    rows.append({
                        "source_namespace": f"ns{component:06}",
                        "learner_id": f"u{learner}",
                        "question_id": f"q{question}",
                        "correct": (learner + question + repeat) % 2 == 0,
                        "identity": len(rows),
                    })
    return rows


@pytest.mark.parametrize("largest", [True, False])
def test_component_histograms_preserve_namespace_multiplicity_and_tie_order(largest, monkeypatch):
    rows = population(512, 3, 2, 2)
    # Two unsupported vertices in one isolated namespace must be pruned.
    rows.append({"source_namespace": "rare", "learner_id": "u0",
                 "question_id": "q0", "correct": False, "identity": len(rows)})
    input_order = list(reversed(rows))
    learner_key, item_key = cohort.learner_identity, cohort.item_identity
    calls = Counter()

    def learner(row):
        calls["learner"] += 1
        return learner_key(row)

    def item(row):
        calls["item"] += 1
        return item_key(row)

    monkeypatch.setattr(cohort, "learner_identity", learner)
    monkeypatch.setattr(cohort, "item_identity", item)
    restrictions = cohort.CohortRestrictions(1, 2, 2, 1, largest)
    retained, report = cohort.eligible_cohort(input_order, restrictions)
    # The independent fixture has 512 disjoint complete bipartite components.
    # Repeated response rows count toward row degree, not unique vertices.
    assert report["components"] == [
        {"component": i, "rows": 12, "learners": 3, "items": 2}
        for i in range(512)
    ]
    expected = [row for row in input_order if row["source_namespace"] != "rare"
                and (not largest or row["source_namespace"] == "ns000000")]
    assert retained == expected
    assert report["retained_rows"] == len(expected)
    assert report["learners"] == (3 if largest else 1536)
    assert report["items"] == (2 if largest else 1024)
    assert [(p["before"], p["after"]) for p in report["pruning_passes"]] == [(6145, 6144), (6144, 6144)]
    assert calls == {"learner": len(rows), "item": len(rows)}, "one canonical key per input row"
