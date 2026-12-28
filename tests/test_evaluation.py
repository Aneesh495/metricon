import numpy as np
import pytest

from metricon.evaluation.calibration import PlattCalibrator
from metricon.evaluation.metrics import binary_rank_support, cluster_intervals, metric_summary, paired_comparison
from metricon.evaluation.splits import forward_split, learner_split, rolling_splits, audit_split
from metricon.evaluation.experiment import ExperimentConfig, run_experiment
from metricon.ingest.demo import demo_workspace
from metricon.storage.artifacts import verify_artifact
from metricon.storage.hashing import read_json
from metricon.evaluation.evidence import evidence_manifest, verify_files
from metricon.evaluation.acceptance import verify_evidence


def test_splits_no_session_or_learner_leakage(rows):
    for split in [forward_split(rows), learner_split(rows), *rolling_splits(rows)]:
        assert audit_split(rows, split)["valid"]
        assignments = {}
        for row in rows:
            key = (row["learner_id"], row["session_id"])
            assignments.setdefault(key, set()).add(split.assignments[row["identity"]])
        assert all(len(partitions) == 1 for partitions in assignments.values())


def test_metrics_unknown_and_extreme():
    assert metric_summary([], [])["log_loss"] is None
    assert metric_summary([1, 1], [0.99, 0.01])["auroc"] is None
    result = metric_summary([0, 1], [0, 1])
    assert result["brier"] < 1e-12
    assert result["auroc"] == 1
    assert result["calibration"]["bins"][3]["observed"]["estimate"] is None
    with pytest.raises(ValueError):
        metric_summary([0, 1], [np.nan, 0.2])


def test_raw_rank_support_not_collapsed_by_log_loss_clipping():
    labels = [0, 1, 0, 1]
    scores = [0.0, 5e-10, 0.0, 5e-10]
    support = binary_rank_support(labels, scores)
    assert support == {"pairs": 4, "wins": 4, "ties": 0, "losses": 0, "auroc": 1.0}
    assert metric_summary(labels, scores)["auroc"] == 1.0
    interval = cluster_intervals(labels, scores, ["a", "a", "b", "b"], 20)
    assert interval["auroc_interval"]["lower"] == interval["auroc_interval"]["upper"] == 1.0


def test_rank_support_counts_ties_and_undefined_classes():
    assert binary_rank_support([0, 1, 0, 1], [0.2, 0.2, 0.8, 0.9]) == {
        "pairs": 4, "wins": 2, "ties": 1, "losses": 1, "auroc": 0.625
    }
    assert binary_rank_support([1, 1], [0.3, 0.4])["auroc"] is None
    assert binary_rank_support([], [])["pairs"] == 0


def test_cluster_bootstrap_preserves_clusters_and_pairing():
    y = [0, 1, 0, 1]
    p = [0.2, 0.8, 0.3, 0.7]
    clusters = ["a", "a", "b", "b"]
    a = cluster_intervals(y, p, clusters, 20, 13)
    assert a == cluster_intervals(y, p, clusters, 20, 13)
    result = paired_comparison(y, p, p, clusters, 20)
    assert result["lower"] == result["upper"] == 0
    assert not cluster_intervals(y, p, ["a"] * 4, 20)["available"]


def test_calibration_requires_validation_support():
    calibrator = PlattCalibrator().fit([1, 0], [0.9, 0.2])
    assert not calibrator.diagnostics["fitted"]
    np.testing.assert_allclose(calibrator.predict([0.2, 0.8]), [0.2, 0.8])


def test_unsupported_calibrator_refit_restores_identity():
    calibrator = PlattCalibrator().fit([0] * 20 + [1] * 20, [0.4] * 20 + [0.6] * 20)
    assert calibrator.diagnostics["fitted"]
    assert not np.allclose(calibrator.predict([0.2, 0.8]), [0.2, 0.8])
    for labels, predictions in [([1, 0], [0.9, 0.2]), ([1] * 40, [0.7] * 40)]:
        calibrator.fit(labels, predictions)
        assert not calibrator.diagnostics["fitted"]
        assert calibrator.slope == 1.0
        assert calibrator.intercept == 0.0
        np.testing.assert_allclose(calibrator.predict([0.2, 0.8]), [0.2, 0.8])
        restored = PlattCalibrator.restore(calibrator.parameters())
        np.testing.assert_allclose(restored.predict([0.2, 0.8]), [0.2, 0.8])
        calibrator.fit([0] * 20 + [1] * 20, [0.4] * 20 + [0.6] * 20)


def test_reusable_pipeline_hashes_every_artifact(catalog):
    demo = demo_workspace(catalog, learners=5, attempts=30)
    dataset = demo["workspace"]["dataset_id"]
    artifact = run_experiment(
        catalog,
        dataset,
        ExperimentConfig(
            families=("global", "item_prior", "recent"), bootstrap_repetitions=20, ablations=False
        ),
    )
    assert verify_artifact(catalog, artifact)["valid"]
    report = read_json(catalog.root / "artifacts" / artifact / "report.json")
    assert report["folds"][0]["models"]["global"]["test"]["n"] > 0
    assert catalog.ancestors(artifact)
    from metricon.storage.hashing import file_hash

    assert (
        file_hash(catalog.root / "artifacts" / artifact / "dependency.lock")
        == report["environment"]["lock_sha256"]
    )


def test_equivalent_split_assignments_in_distinct_datasets_have_scoped_lineage(catalog):
    config = ExperimentConfig(families=("global",), bootstrap_repetitions=20, ablations=False)
    first = demo_workspace(catalog, learners=4, attempts=20)
    second = demo_workspace(catalog, learners=4, attempts=20)
    first_run = run_experiment(catalog, first["workspace"]["dataset_id"], config)
    second_run = run_experiment(catalog, second["workspace"]["dataset_id"], config)
    assert first_run != second_run
    assert catalog.ancestors(first_run)
    assert catalog.ancestors(second_run)


def test_verification_rejects_missing_and_changed_evidence(tmp_path):
    with pytest.raises(ValueError, match="missing"):
        verify_evidence(tmp_path)
    file = tmp_path / "measured.json"
    file.write_text('{"observed": 4}')
    manifest = evidence_manifest([file], tmp_path)
    assert verify_files(tmp_path, manifest) == []
    file.write_text('{"observed": 5}')
    assert verify_files(tmp_path, manifest)
    file.unlink()
    assert verify_files(tmp_path, manifest)


def test_artifact_manifest_and_payload_tampering_fail(catalog):
    from metricon.storage.artifacts import ArtifactWriter

    workspace = demo_workspace(catalog, learners=2, attempts=10)
    with ArtifactWriter(catalog, "inspection", workspace["workspace"]["dataset_id"]) as writer:
        (writer.path / "results.json").write_text('{"n": 10}')
        identifier = writer.publish({"method": "observed"})
    assert verify_artifact(catalog, identifier)["valid"]
    (catalog.root / "artifacts" / identifier / "artifact.json").write_text("{}")
    assert not verify_artifact(catalog, identifier)["valid"]


def test_saved_comparisons_preserve_source_qualified_learner_clusters(catalog, tmp_path):
    import json
    from conftest import event
    from metricon.ingest.adapters import AdapterOptions
    from metricon.ingest.pipeline import import_file
    from metricon.evaluation.comparison import compare_runs

    workspace = catalog.create_workspace("qualified learners")
    for namespace, learner in [("source:part", "q"), ("source", "part:q")]:
        path = tmp_path / "source.ndjson"
        path.write_text(
            "\n".join(
                json.dumps(
                    event(
                        i, source_namespace=namespace, learner=learner, correct=i % 2 == 0
                    ).model_dump(mode="json")
                )
                for i in range(20)
            )
        )
        imported = import_file(catalog, workspace["id"], path, AdapterOptions("ndjson", namespace))
    artifact = run_experiment(
        catalog,
        imported["dataset_id"],
        ExperimentConfig(families=("global",), bootstrap_repetitions=20, ablations=False),
    )
    comparison = compare_runs(catalog, artifact, artifact, "global", "global", repetitions=20)
    assert comparison["paired"]["clusters"] == 2
    assert comparison["paired"]["lower"] == comparison["paired"]["upper"] == 0
    assert comparison["paired"]["weighting_sensitivity"]["equal_cluster_log_loss_delta"] == 0
    assert not comparison["paired"]["weighting_sensitivity"]["strict_direction_reversal"]
    assert comparison["left"]["intervals"]["clusters"] == 2


def test_valid_high_train_fractions_keep_all_three_partitions():
    # Each learner has five chronological whole sessions. Exercise both
    # policies on the same synthetic population without real student data.
    rows = [
        {
            "identity": f"{learner}:{session}:{attempt}",
            "event_id": f"{learner}:{session}:{attempt}",
            "source_namespace": "synthetic",
            "learner_id": f"L{learner}",
            "question_id": "Q",
            "order_scope": "learner",
            "session_id": f"S{session}",
            "source_sequence": session * 2 + attempt,
        }
        for learner in range(5)
        for session in range(5)
        for attempt in range(2)
    ]
    for train, validation in [(0.85, 0.1), (0.98, 0.01), (0.01, 0.01), (0.6, 0.2)]:
        forward = forward_split(rows, train, validation)
        learners = learner_split(rows, train, validation, seed=73)
        for manifest in [forward, learners]:
            audit = audit_split(rows, manifest)
            assert audit["valid"]
            assert all(audit["counts"][part] > 0 for part in ("train", "validation", "test"))
        for learner in range(5):
            per_session = [
                {forward.assignments[f"{learner}:{session}:{attempt}"] for attempt in range(2)}
                for session in range(5)
            ]
            assert all(len(partitions) == 1 for partitions in per_session)
            assert {next(iter(parts)) for parts in per_session} == {"train", "validation", "test"}
        for learner in range(5):
            partitions = {
                learners.assignments[f"{learner}:{session}:{attempt}"]
                for session in range(5)
                for attempt in range(2)
            }
            assert len(partitions) == 1


def test_paired_weighting_reversal_and_shared_draw_oracle():
    # Artificial binary predictions only: two small groups favor B while one
    # larger group favors A by a smaller per-row amount.
    groups = ["large"] * 20 + ["small-a", "small-b"]
    y = [0] * len(groups)
    a = [.2] * 20 + [.8, .8]
    b = [.4] * 20 + [.2, .2]
    result = paired_comparison(y, a, b, groups, repetitions=100, seed=11)
    sensitivity = result["weighting_sensitivity"]
    large = np.log(.6 / .8)
    small = np.log(.8 / .2)
    assert sensitivity["strict_direction_reversal"] is True
    assert sensitivity["row_weighted_log_loss_delta"] == pytest.approx((20 * large + 2 * small) / 22)
    assert sensitivity["equal_cluster_log_loss_delta"] == pytest.approx((large + 2 * small) / 3)
    assert sensitivity["cluster_rows_min"] == 1
    assert sensitivity["cluster_rows_max"] == 20
    direct = []
    rng = np.random.default_rng(11)
    size = [20, 1, 1]
    means = [large, small, small]
    row_draws = []
    for _ in range(100):
        chosen = rng.integers(0, 3, 3)
        direct.append(sum(means[i] for i in chosen) / 3)
        row_draws.append(sum(size[i] * means[i] for i in chosen) / sum(size[i] for i in chosen))
    assert sensitivity["equal_cluster_interval"]["lower"] == pytest.approx(np.quantile(direct, .025))
    assert sensitivity["equal_cluster_interval"]["upper"] == pytest.approx(np.quantile(direct, .975))
    assert result["lower"] == pytest.approx(np.quantile(row_draws, .025))
    assert result["upper"] == pytest.approx(np.quantile(row_draws, .975))
    # Replicating every row of one cluster changes row weighting, but neither
    # that cluster's mean nor the equal-cluster paired draws.
    replicated = paired_comparison([0] * 42, [.2] * 40 + [.8, .8],
                                   [.4] * 40 + [.2, .2], ["large"] * 40 + groups[-2:],
                                   repetitions=100, seed=11)["weighting_sensitivity"]
    assert replicated["equal_cluster_log_loss_delta"] == pytest.approx(sensitivity["equal_cluster_log_loss_delta"])
    assert replicated["equal_cluster_interval"] == pytest.approx(sensitivity["equal_cluster_interval"])
    assert replicated["row_weighted_log_loss_delta"] != pytest.approx(sensitivity["row_weighted_log_loss_delta"])
    swapped = paired_comparison(y, b, a, groups, repetitions=100, seed=11)["weighting_sensitivity"]
    assert swapped["equal_cluster_log_loss_delta"] == pytest.approx(-sensitivity["equal_cluster_log_loss_delta"])
    assert swapped["strict_direction_reversal"] is True
    same = paired_comparison(y, a, a, groups, repetitions=20)["weighting_sensitivity"]
    assert same["strict_direction_reversal"] is False
    assert same["equal_cluster_interval"] == {"lower": 0.0, "upper": 0.0}


def test_bootstrap_auc_precomputed_score_groups_match_literal_pairs_and_sklearn():
    from metricon.evaluation.metrics import _weighted_auc_from_plan, _weighted_auc_rank_plan
    from sklearn.metrics import roc_auc_score

    rng = np.random.default_rng(72)
    for n in range(3, 35):
        for _ in range(10):
            y = rng.integers(0, 2, n)
            scores = rng.integers(0, 7, n) / 6
            clusters = rng.integers(0, 5, n)
            weights = rng.integers(0, 5, 5)[clusters]
            plan = _weighted_auc_rank_plan(y, scores)
            actual = _weighted_auc_from_plan(y, scores, weights, plan)
            pairs, twice_wins = 0, 0
            for i in np.flatnonzero(y == 1):
                for j in np.flatnonzero(y == 0):
                    mass = int(weights[i]) * int(weights[j])
                    pairs += mass
                    twice_wins += mass * (2 if scores[i] > scores[j] else int(scores[i] == scores[j]))
            if pairs:
                assert actual == twice_wins / (2 * pairs)
                assert actual == pytest.approx(roc_auc_score(y, scores, sample_weight=weights), abs=1e-14)
            else:
                assert actual is None
    # The same seeded learner draws must give the old complete percentile interval.
    y = np.array([0, 0, 1, 1, 0, 1, 1])
    p = np.array([0, .5, .5, 1, 1, 0, .5])
    learners = ["a", "a", "b", "b", "c", "d", "d"]
    _, inverse = np.unique(learners, return_inverse=True)
    rng = np.random.default_rng(193)
    prior = []
    for _ in range(80):
        weights = np.bincount(rng.integers(0, 4, 4), minlength=4)[inverse]
        if weights[y == 0].sum() and weights[y == 1].sum():
            prior.append(roc_auc_score(y, p, sample_weight=weights))
    actual = cluster_intervals(y, p, learners, 80, 193)["auroc_interval"]
    assert actual["eligible_draws"] == len(prior)
    assert actual["lower"] == pytest.approx(np.quantile(prior, .025))
    assert actual["upper"] == pytest.approx(np.quantile(prior, .975))


def test_weighted_auc_native_paired_bootstrap_workload(capsys):
    from metricon.evaluation.metrics import _weighted_auc_from_plan, _weighted_auc_rank_plan
    from sklearn.metrics import roc_auc_score
    import time
    import statistics

    rng = np.random.default_rng(321)
    y = rng.integers(0, 2, 12000)
    scores = rng.integers(0, 4000, 12000) / 3999
    inverse = rng.integers(0, 160, 12000)
    draws = [np.bincount(rng.integers(0, 160, 160), minlength=160)[inverse] for _ in range(50)]
    def old():
        return [roc_auc_score(y, scores, sample_weight=w) for w in draws]
    def new():
        plan = _weighted_auc_rank_plan(y, scores)
        return [_weighted_auc_from_plan(y, scores, w, plan) for w in draws]
    times = [[], []]
    for rep in range(3):
        values = [None, None]
        for side in ([0, 1] if rep % 2 == 0 else [1, 0]):
            start = time.perf_counter()
            values[side] = (old, new)[side]()
            times[side].append((time.perf_counter() - start) * 1000)
        np.testing.assert_allclose(*values, rtol=0, atol=1e-14)
    with capsys.disabled():
        print(f"Weighted AUROC 12000 rows, 50 identical draws: "
              f"{statistics.median(times[0]):.3f} -> {statistics.median(times[1]):.3f} ms (includes plan)")


def test_calibration_restore_rejects_nonfinite_or_non_numeric_coefficients():
    valid = PlattCalibrator().parameters()
    for key in ("slope", "intercept"):
        for value in (float("nan"), float("inf"), -float("inf"), True, "1.0", None):
            with pytest.raises(ValueError, match="calibration coefficient"):
                PlattCalibrator.restore(dict(valid, **{key: value}))
    with pytest.raises(ValueError, match="diagnostics"):
        PlattCalibrator.restore(dict(valid, diagnostics=[]))
    restored = PlattCalibrator.restore(valid)
    np.testing.assert_allclose(restored.predict([0.2, 0.8]), [0.2, 0.8])
