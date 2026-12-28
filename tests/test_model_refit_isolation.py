"""Independent fits must not inherit earlier cohort state."""
import copy

import numpy as np
import pytest

from conftest import event
from metricon.models.baselines import RecentHistory
from metricon.models.bkt import BKT
from metricon.models.irt import IRT


def test_bkt_refit_has_only_current_training_skills(rows):
    old = [dict(row, skills=["old_skill"]) for row in rows]
    new = [dict(row, skills=["new_skill"]) for row in rows]
    model = BKT(starts=1, max_iterations=8).fit(old).fit(new)
    fresh = BKT(starts=1, max_iterations=8).fit(new)
    assert model.parameters() == fresh.parameters()
    probe = event(900, learner="unseen", skills=["old_skill"]).arrow_row()
    np.testing.assert_allclose(model.predict([probe], False), fresh.predict([probe], False), rtol=1e-12)


@pytest.mark.parametrize("parameters", [1, 2])
def test_irt_refit_drops_items_outside_current_cohort(rows, parameters):
    new = [dict(row, question_id="new_" + row["question_id"]) for row in rows]
    model = IRT(parameters, minimum_item_responses=5, max_iterations=30).fit(rows).fit(new)
    fresh = IRT(parameters, minimum_item_responses=5, max_iterations=30).fit(new)
    assert model.parameters() == fresh.parameters()
    probe = event(900, learner="unseen", question="q1").arrow_row()
    assert model.predict([probe], False)[0] == pytest.approx(0.5)


def test_recent_prediction_without_update_does_not_create_new_history(rows):
    model = RecentHistory().fit(rows)
    start = copy.deepcopy(model.parameters())
    probe = event(900, learner="new_learner", question="q1").arrow_row()
    prediction = model.predict([probe], False)
    assert model.parameters() == start
    np.testing.assert_allclose(model.predict([probe], False), prediction)
    model.predict([probe], True)
    assert model.parameters() != start
