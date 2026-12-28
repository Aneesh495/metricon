"""Compare the live static IRT fit with independent expanded observations."""
import math

import numpy as np
import pytest
from scipy.optimize import minimize
from scipy.special import expit

from metricon.models.irt import IRT


@pytest.mark.parametrize("parameters", [1, 2])
def test_irt_static_fit_compresses_repeated_pairs_without_losing_information(rows, monkeypatch, parameters):
    import metricon.models.irt as module

    learners = sorted({IRT.learner_key(row) for row in rows})
    items = sorted({IRT.item_key(row) for row in rows})
    li = {key: i for i, key in enumerate(learners)}
    qi = {key: i for i, key in enumerate(items)}
    expanded = [(li[IRT.learner_key(row)], qi[IRT.item_key(row)], int(row["correct"]))
                for row in rows]
    pair_count = len({(learner, q) for learner, q, _ in expanded})
    assert len(expanded) == 750 and pair_count == 100

    sizes = []
    def observe_expit(z):
        sizes.append(np.size(z))
        return expit(z)
    monkeypatch.setattr(module, "expit", observe_expit)

    def literal_loss(values):
        n, m = len(learners), len(items)
        center = values[:n] - np.mean(values[:n])
        theta = center / np.sqrt(np.mean(center ** 2) + 1e-8) if parameters == 2 else center
        difficulty = values[n:n+m]
        log_discrimination = values[n+m:] if parameters == 2 else np.zeros(m)
        discrimination = np.exp(log_discrimination)
        losses = []
        for learner, q, outcome in expanded:
            z = float(discrimination[q] * (theta[learner] - difficulty[q]))
            signed = -z if outcome else z
            losses.append(max(signed, 0.) + math.log1p(math.exp(-abs(signed))))
        regularization = .5 * (float(theta @ theta) + float(difficulty @ difficulty))
        if parameters == 2:
            regularization += float(log_discrimination @ log_discrimination)
        return math.fsum(losses) + regularization

    def inspect_objective(objective, initial, **kwargs):
        n, m = len(learners), len(items)
        values = np.r_[np.linspace(-1.1, 1.1, n), np.linspace(-.8, .7, m),
                       np.linspace(-.3, .4, m) if parameters == 2 else []]
        loss, gradient = objective(values)
        assert loss == pytest.approx(literal_loss(values), rel=1e-12)
        numerical = []
        for index in range(len(values)):
            delta = np.zeros(len(values))
            delta[index] = 1e-5
            numerical.append((literal_loss(values + delta) - literal_loss(values - delta)) / 2e-5)
        np.testing.assert_allclose(gradient, numerical, rtol=1e-5, atol=1e-6)
        return minimize(objective, initial, **kwargs)
    monkeypatch.setattr(module, "minimize", inspect_objective)

    model = IRT(parameters, minimum_item_responses=5, max_iterations=50).fit(rows)
    assert model.diagnostics["eligible_rows"] == len(expanded)
    expected_items = dict.fromkeys(items, 0.)
    expected_learners = dict.fromkeys(learners, 1.)
    counts = dict.fromkeys(items, 0)
    for row in rows:
        learner, q = IRT.learner_key(row), IRT.item_key(row)
        item = model.items[q]
        probability = expit(item["discrimination"] * (model.abilities[learner] - item["difficulty"]))
        information = item["discrimination"] ** 2 * probability * (1 - probability)
        expected_items[q] += information
        expected_learners[learner] += information
        counts[q] += 1
    for key in items:
        assert model.items[key]["n"] == counts[key]
        assert model.items[key]["information"] == pytest.approx(expected_items[key], rel=1e-12)
    for key in learners:
        assert model.ability_precision[key] == pytest.approx(expected_learners[key], rel=1e-12)
    print(f"IRT-{parameters}PL expanded_rows={len(expanded)} unique_pairs={pair_count} "
          f"largest_sigmoid_vector={max(sizes)}")
    assert max(sizes) == pair_count, "static optimizer should evaluate each unique pair once"


def test_grouped_bernoulli_extreme_tails_keep_loss_and_gradient():
    from metricon.models.irt import _binomial_score

    logits = np.array([100., -100., 40., -40., 0., 1.25])
    counts = np.array([64, 17, 2, 3, 11, 5])
    successes = np.array([64, 0, 2, 0, 3, 4])
    for z, count, success in zip(logits, counts, successes):
        loss, score = _binomial_score(np.array([z]), np.array([success]), np.array([count]))
        literal = []
        gradients = []
        for index in range(count):
            y = index < success
            signed = -z if y else z
            literal.append(max(signed, 0.) + math.log1p(math.exp(-abs(signed))))
            gradients.append(-expit(-z) if y else expit(z))
        assert loss == pytest.approx(math.fsum(literal), rel=1e-14, abs=0)
        assert score[0] == pytest.approx(math.fsum(gradients), rel=1e-14, abs=0)
    assert _binomial_score(np.array([100.]), np.array([64]), np.array([64]))[0] > 0
