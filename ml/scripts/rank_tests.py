"""Fit a pilot logistic ranker on a frozen temporal split and score test decisions."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median

if __package__:
    from .evaluate_comparisons import evaluate_order
    from .prepare_temporal_split import FEATURE_NAMES, POLICY as SPLIT_POLICY, _feature_vector
    from .prospective_features import canonical_json, validate_classes, _utc_ns
else:
    from evaluate_comparisons import evaluate_order
    from prepare_temporal_split import FEATURE_NAMES, POLICY as SPLIT_POLICY, _feature_vector
    from prospective_features import canonical_json, validate_classes, _utc_ns


POLICY = "logistic-class-ranker-v1"
REGULARIZATION = 0.1
GRADIENT_TOLERANCE = 1e-8
MAX_ITERATIONS = 20_000


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _feature_values(features: dict) -> list[float | None]:
    if not isinstance(features, dict) or set(features) != set(FEATURE_NAMES):
        raise ValueError("Unexpected model feature schema")
    values = []
    for name in FEATURE_NAMES:
        value = features[name]
        if name == "last_observation_ambiguous":
            if type(value) is not bool:
                raise ValueError(f"{name} must be a boolean")
            value = float(value)
        elif value is not None:
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be null or a finite nonnegative number")
            value = float(value)
        values.append(value)
    return values


def _transform(values, columns):
    return [
        ((column["impute"] if value is None else value) - column["mean"]) / column["scale"]
        if column["scale"] > 0 else 0.0
        for value, column in zip(values, columns, strict=True)
    ]


def _probability(logit: float) -> float:
    if not math.isfinite(logit):
        raise ValueError("The model produced a non-finite score")
    if logit >= 0:
        return 1 / (1 + math.exp(-logit))
    numerator = math.exp(logit)
    return numerator / (1 + numerator)


def _logit(weights, row):
    return math.fsum(w * x for w, x in zip(weights, row, strict=True))


def _fit(train, split_sha256):
    values = [_feature_values(row["features"]) for row in train]
    labels = [row["label"] for row in train]
    if any(type(label) is not int or label not in (0, 1) for label in labels) or set(labels) != {0, 1}:
        raise ValueError("Training needs observed successes and failures")

    columns = []
    for column in zip(*values, strict=True):
        known = [value for value in column if value is not None]
        fill = median(known) if known else 0.0
        filled = [fill if value is None else value for value in column]
        mean = math.fsum(filled) / len(filled)
        scale = math.sqrt(math.fsum((value - mean) ** 2 for value in filled) / len(filled))
        columns.append({"impute": fill, "mean": mean, "scale": scale, "known_train_rows": len(known)})

    matrix = [[1.0, *_transform(row, columns)] for row in values]
    rate = sum(labels) / len(labels)
    weights = [math.log(rate / (1 - rate)), *([0.0] * len(columns))]
    # A bound on the Hessian gives a fixed gradient step for this objective.
    mean_squared_norm = math.fsum(math.fsum(x * x for x in row) for row in matrix) / len(matrix)
    step = 1 / (0.25 * mean_squared_norm + REGULARIZATION)
    for iteration in range(1, MAX_ITERATIONS + 1):
        errors = [_probability(_logit(weights, row)) - y for row, y in zip(matrix, labels, strict=True)]
        gradient = [math.fsum(error * row[j] for error, row in zip(errors, matrix, strict=True)) / len(matrix)
                    + (REGULARIZATION * weight if j else 0)
                    for j, weight in enumerate(weights)]
        gradient_max = max(map(abs, gradient))
        if gradient_max <= GRADIENT_TOLERANCE:
            break
        weights = [w - step * g for w, g in zip(weights, gradient, strict=True)]
    else:
        raise ValueError("Logistic fitting did not converge")

    return {"schema_version": 1, "policy_version": POLICY, "status": "pilot",
            "source_split_sha256": split_sha256, "feature_names": list(FEATURE_NAMES),
            "training": {"rows": len(train), "positive_rows": sum(labels), "failure_rate": rate,
                         "latest_outcome_available_at": max((row["observed_available_at"] for row in train), key=_utc_ns),
                         "group_count": len({row["group_key"] for row in train}),
                         "positive_groups": len({row["group_key"] for row in train if row["label"]}),
                         "l2": REGULARIZATION, "iterations": iteration, "max_abs_gradient": gradient_max},
            "transform": columns, "intercept": weights[0], "coefficients": weights[1:]}


def _check_model(model):
    if (model.get("schema_version") != 1 or model.get("policy_version") != POLICY
            or model.get("feature_names") != list(FEATURE_NAMES)):
        raise ValueError("Unsupported model schema")
    columns = model["transform"]
    coefficients = model["coefficients"]
    if len(columns) != len(FEATURE_NAMES) or len(coefficients) != len(FEATURE_NAMES):
        raise ValueError("The model has an inconsistent feature dimension")
    numbers = [model["intercept"], *coefficients]
    for column in columns:
        numbers.extend(column[key] for key in ("impute", "mean", "scale"))
        if column["scale"] < 0:
            raise ValueError("Invalid model feature scale")
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in numbers):
        raise ValueError("Model parameters must be finite")
    _utc_ns(model["training"]["latest_outcome_available_at"])


def _score(model, features):
    row = [1.0, *_transform(_feature_values(features), model["transform"])]
    return _probability(_logit([model["intercept"], *model["coefficients"]], row))


def score_decision(model: dict, decision: dict) -> dict:
    """Score a sealed pre-test snapshot using the same columns as training."""
    _check_model(model)
    payload = decision["payload"]
    digest = _sha(canonical_json(payload).encode("utf-8"))
    if decision["payload_sha256"] != digest or payload["target"]["run_id"] != decision["run_id"]:
        raise ValueError("Decision does not match its stored identity or digest")
    if payload.get("kind") != "pre_execution_feature_snapshot":
        raise ValueError("Expected a recorded pre-execution feature snapshot")
    if _utc_ns(model["training"]["latest_outcome_available_at"]) >= payload["cutoff_ns"]:
        raise ValueError("A training outcome was unavailable at the decision cutoff")
    classes = validate_classes(payload["candidate_classes"])
    history = payload["features"]
    changes = payload["comparison_plan"]["class_change_features"]
    for rows in (history, changes):
        if len(rows) != len(classes) or {row["classname"] for row in rows} != set(classes):
            raise ValueError("Features do not cover the complete decision population")
    history = {row["classname"]: row for row in history}
    changes = {row["classname"]: row for row in changes}
    scores = []
    for name in classes:
        features = _feature_vector({"classname": name, "features": history[name], "change_features": changes[name]})
        scores.append({"classname": name, "score": _score(model, features)})
    scores.sort(key=lambda row: -row["score"])  # Stable tie break in declared order.
    return {"run_id": decision["run_id"], "decision_sha256": digest,
            "scores": scores, "order": [row["classname"] for row in scores]}


def _score_partition(model, rows):
    grouped = defaultdict(list)
    squared_errors = []
    constant_errors = []
    for row in rows:
        label = row["label"]
        if type(label) is not int or label not in (0, 1):
            raise ValueError("Evaluation needs an observed binary label")
        score = _score(model, row["features"])
        squared_errors.append((score - label) ** 2)
        constant_errors.append((model["training"]["failure_rate"] - label) ** 2)
        grouped[row["identity"]["run_id"]].append({
            "classname": row["identity"]["classname"], "score": score, "label": label})
    reports = []
    for run_id, population in grouped.items():
        ordered = sorted(population, key=lambda row: (-row["score"], row["classname"]))
        outcomes = {row["classname"]: {"failed": bool(row["label"]), "duration_seconds": None} for row in ordered}
        metrics = evaluate_order([row["classname"] for row in ordered], outcomes)
        budget = (len(ordered) + 4) // 5
        reports.append({"run_id": run_id, "class_count": len(ordered), "scores": ordered,
                        "positive_rows": metrics["failed_class_count"],
                        "first_failing_class_rank": metrics["first_failing_class_rank"],
                        "top_20_percent_budget": budget, "recall_at_budget": metrics["recall_at_k"][str(budget)]})
    return {"rows": len(rows), "positive_rows": sum(row["label"] for row in rows),
            "brier": math.fsum(squared_errors) / len(rows) if rows else None,
            "constant_train_rate_brier": math.fsum(constant_errors) / len(rows) if rows else None,
            "runs": reports}


def fit_pilot(split_path: Path, expected_sha256: str) -> tuple[dict, dict]:
    raw = split_path.read_bytes()
    digest = _sha(raw)
    if digest != expected_sha256:
        raise ValueError("Temporal split SHA-256 differs from the expected digest")
    split = json.loads(raw)
    if (split.get("schema_version") != 1 or split.get("policy_version") != SPLIT_POLICY
            or split.get("feature_names") != list(FEATURE_NAMES)
            or split.get("readiness", {}).get("technical_split_valid") is not True):
        raise ValueError("Expected a valid prepared temporal split")
    train, validation, test = (split["partitions"][name] for name in ("train", "validation", "test"))
    seen_groups = set()
    for rows in (train, validation, test):
        groups = {(row["identity"]["project"], row["identity"]["head_sha"]) for row in rows}
        if seen_groups & groups:
            raise ValueError("A project/commit group spans partitions")
        seen_groups.update(groups)
    model = _fit(train, digest)
    latest = _utc_ns(model["training"]["latest_outcome_available_at"])
    if any(row["cutoff_ns"] <= latest for row in (*validation, *test)):
        raise ValueError("An evaluation decision predates a training outcome")
    return model, {"schema_version": 1, "source_split_sha256": digest, "evaluation_kind": "retrospective_pilot",
                   "validation": _score_partition(model, validation), "test": _score_partition(model, test)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--checks", type=Path, required=True)
    args = parser.parse_args()
    try:
        model, checks = fit_pilot(args.split, args.expected_sha256)
        if args.model.resolve() == args.checks.resolve() or args.model.exists() or args.checks.exists():
            raise ValueError("Provide two different new output paths")
        for path, artifact in ((args.model, model), (args.checks, checks)):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(artifact, stream, indent=2, allow_nan=False)
                stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Pilot model failed: {exc}\n")
    print(json.dumps({"model": str(args.model), "training": model["training"],
                      "validation_rows": checks["validation"]["rows"], "test_rows": checks["test"]["rows"]}))


if __name__ == "__main__":
    main()
