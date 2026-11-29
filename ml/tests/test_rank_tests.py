import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from ml.scripts.prepare_temporal_split import FEATURE_NAMES, POLICY
from ml.scripts.prospective_features import canonical_json, _utc_ns
from ml.scripts.rank_tests import fit_pilot, score_decision


class RankTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name) / "split.json"
        self.early = "2026-11-09T10:00:00+00:00"
        self.later = "2026-11-09T11:00:00+00:00"
        self.split = {
            "schema_version": 1, "policy_version": POLICY, "feature_names": list(FEATURE_NAMES),
            "readiness": {"technical_split_valid": True, "training_ready": False},
            "partitions": {"train": [self.row("a", 0, 0), self.row("b", 1, 1)],
                           "validation": [self.row("c", 0, 0)], "test": [self.row("d", 0, 0)]},
        }

    def features(self, proximity):
        values = dict.fromkeys(FEATURE_NAMES, None)
        values.update({"last_observation_ambiguous": False, "history_count": 0,
                       "name_proximity_score": proximity, "changed_java_file_count": 1})
        return values

    def row(self, key, label, proximity):
        return {"identity": {"project": "owner@project", "head_sha": key, "run_id": key, "classname": "example.Test"},
                "group_key": key, "features": self.features(proximity), "label": label,
                "cutoff_ns": _utc_ns(self.later), "observed_available_at": self.early}

    def fit(self):
        raw = json.dumps(self.split).encode("utf-8")
        self.path.write_bytes(raw)
        return fit_pilot(self.path, hashlib.sha256(raw).hexdigest())

    def test_held_out_values_and_labels_do_not_change_fit(self):
        model, checks = self.fit()
        for name in ("validation", "test"):
            self.assertIsNone(checks[name]["runs"][0]["first_failing_class_rank"])
            self.assertIsNone(checks[name]["runs"][0]["recall_at_budget"])
        self.split["partitions"]["test"][0].update({"features": self.features(1), "label": 1})
        changed, checks = self.fit()
        for field in ("training", "intercept", "coefficients", "transform"):
            self.assertEqual(model[field], changed[field])
        self.assertEqual(checks["test"]["runs"][0]["first_failing_class_rank"], 1)

    def test_sealed_decision_ranks_by_training_and_checks_cutoff(self):
        model, _ = self.fit()
        low, high = "example.A", "example.B"
        payload = {
            "kind": "pre_execution_feature_snapshot", "target": {"run_id": "future"},
            "cutoff_ns": _utc_ns(self.later), "candidate_classes": [low, high],
            "features": [{"classname": low, **self.features(0)}, {"classname": high, **self.features(1)}],
            "comparison_plan": {"class_change_features": [
                {"classname": low, "name_proximity_score": 0, "changed_java_file_count": 1},
                {"classname": high, "name_proximity_score": 1, "changed_java_file_count": 1}]},
        }

        def seal():
            return {"run_id": "future", "payload": payload,
                    "payload_sha256": hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()}

        sealed = seal()
        self.assertEqual(score_decision(model, sealed)["order"], [high, low])
        payload["cutoff_ns"] = _utc_ns(self.early)
        with self.assertRaisesRegex(ValueError, "digest"):
            score_decision(model, sealed)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            score_decision(model, seal())
