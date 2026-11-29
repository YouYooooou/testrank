"""Prepare conservative class/job label candidates and availability evidence.

Historical CI completion and local observation capture are different clocks.
Neither the candidate views nor the capture manifest enable model training.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

if __package__:
    from .audit_dataset import JAVA_STYLE
    from .target_snapshot import file_state, file_sha256, no_sidecars, readonly_snapshot, publish_snapshot
else:
    from audit_dataset import JAVA_STYLE
    from target_snapshot import file_state, file_sha256, no_sidecars, readonly_snapshot, publish_snapshot

ROOT = Path(__file__).resolve().parents[2]
POLICY = "class-job-conservative-v1"
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE jobs(
 project TEXT NOT NULL,job_id TEXT NOT NULL,build_id TEXT,
 build_started_at TEXT,build_finished_at TEXT,metadata_conflict INTEGER NOT NULL,
 source_started_at TEXT,source_finished_at TEXT,
 context_usable INTEGER NOT NULL CHECK(context_usable IN (0,1)),
 historical_available_at TEXT,temporal_reasons_json TEXT NOT NULL,
 PRIMARY KEY(project,job_id)
);
CREATE TABLE class_targets(
 target_id INTEGER PRIMARY KEY,project TEXT NOT NULL,job_id TEXT NOT NULL,
 test_name TEXT NOT NULL,observation_count INTEGER NOT NULL CHECK(observation_count>0),
 candidate_label INTEGER CHECK(candidate_label IN (0,1)),
 policy_candidate INTEGER NOT NULL CHECK(policy_candidate IN (0,1)),
 context_usable INTEGER NOT NULL CHECK(context_usable IN (0,1)),
 historical_available_at TEXT,observed_available_at TEXT,
 CHECK(policy_candidate=(candidate_label IS NOT NULL)),
 UNIQUE(project,job_id,test_name),
 FOREIGN KEY(project,job_id) REFERENCES jobs(project,job_id)
);
CREATE TABLE target_observations(
 target_id INTEGER NOT NULL REFERENCES class_targets(target_id),
 execution_id INTEGER NOT NULL UNIQUE,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,
 record_number INTEGER NOT NULL,source_line_end INTEGER NOT NULL,
 PRIMARY KEY(target_id,execution_id)
);
CREATE TABLE target_reasons(
 target_id INTEGER NOT NULL REFERENCES class_targets(target_id),
 category TEXT NOT NULL,code TEXT NOT NULL,PRIMARY KEY(target_id,category,code)
);
CREATE TABLE provenance(key TEXT PRIMARY KEY,value_json TEXT NOT NULL);
CREATE VIEW historical_candidates AS
 SELECT * FROM class_targets WHERE policy_candidate=1 AND context_usable=1
 AND historical_available_at IS NOT NULL;
CREATE VIEW future_history_seed AS
 SELECT * FROM class_targets WHERE policy_candidate=1 AND context_usable=1
 AND observed_available_at IS NOT NULL;
"""

LIMITS = [
    "Les labels sont candidats : les noms qualifiés sont une heuristique, pas une identité Java vérifiée.",
    "Un label 0 signifie sans échec observé sur des méthodes déclarées non ignorées, pas une réussite complète démontrée.",
    "Toutes les répétitions restent à réviser, quel que soit leur résultat ; aucun label ni durée n'est agrégé.",
    "Ces filtres peuvent modifier la population étudiée ; la conservation du registre ne supprime pas le biais de sélection.",
    "La couverture des fins de build ne porte que sur les jobs présents dans cette source, pas sur tous les jobs Travis possibles.",
    "La capture est datée par l'horloge locale UTC et liée aux empreintes ; ce n'est pas un horodatage tiers certifié.",
    "future_history_seed concerne uniquement de nouvelles décisions après capture ; ce n'est pas un jeu d'entraînement historique.",
    "Aucune durée, aucun résultat ni motif du test courant n'est automatiquement une feature avant exécution.",
]


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _time(value: str) -> datetime:
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}", value):
        raise ValueError("A full timestamp with timezone is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("A timezone is required")
    return parsed.astimezone(timezone.utc)


def _job_contexts(rows: list[dict], capture: datetime) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        row["reasons"] = set()
        row["start"] = row["finish"] = None
        if row["build_id"] is None:
            row["reasons"].add("missing_build")
        if row["metadata_conflict"]:
            row["reasons"].add("metadata_conflict")
        for field, column in (("start", "build_started_at"), ("finish", "build_finished_at")):
            value = row[column]
            if value is None:
                row["reasons"].add(f"missing_build_{field}")
                continue
            try:
                parsed = _time(value)
                if parsed > capture:
                    raise ValueError("Future CI date")
                row[field] = parsed
            except (ValueError, TypeError, OverflowError):
                row["reasons"].add(f"invalid_build_{field}")
        if row["start"] is not None and row["finish"] is not None and row["finish"] < row["start"]:
            row["reasons"].add("reversed_build_interval")
        if row["build_id"] is not None:
            groups[(row["project"], row["build_id"])].append(row)
    for siblings in groups.values():
        starts = {row["start"] for row in siblings if row["start"] is not None}
        finishes = {row["finish"] for row in siblings if row["finish"] is not None}
        inconsistent = any(row["reasons"] - {"missing_build_finish"} for row in siblings)
        if len(starts) > 1 or len(finishes) > 1:
            inconsistent = True
        incomplete = any(row["finish"] is None for row in siblings)
        for row in siblings:
            if inconsistent:
                row["reasons"].add("observed_build_context_conflict")
            if incomplete:
                row["reasons"].add("observed_build_finish_incomplete")
    for row in rows:
        fatal = row["reasons"] - {"missing_build_finish", "observed_build_finish_incomplete"}
        row["context_usable"] = int(not fatal)
        row["historical_available_at"] = (
            row["finish"].isoformat() if row["context_usable"] and row["finish"] is not None
            and "observed_build_finish_incomplete" not in row["reasons"] else None
        )
    return rows


def _summary(db: sqlite3.Connection, project: str | None = None) -> dict:
    condition, args = (" WHERE project=?", (project,)) if project is not None else ("", ())
    def count(extra="", values=()):
        sep = " AND " if condition else " WHERE "
        return db.execute("SELECT COUNT(*) FROM class_targets" + condition + (sep + extra if extra else ""), args + values).fetchone()[0]
    observations = db.execute(
        "SELECT COALESCE(SUM(observation_count),0) FROM class_targets" + condition, args
    ).fetchone()[0]
    reasons = Counter()
    query = "SELECT r.category,r.code,COUNT(*) FROM target_reasons r JOIN class_targets c USING(target_id)"
    if project is not None:
        query += " WHERE c.project=?"
    for category, code, number in db.execute(query + " GROUP BY r.category,r.code", args):
        reasons[f"{category}:{code}"] = number
    coverage = [{"label": label, "candidates": count("candidate_label=?", (label,)),
                 "with_context": count("candidate_label=? AND context_usable=1", (label,)),
                 "with_explicit_finish": count("candidate_label=? AND historical_available_at IS NOT NULL", (label,))}
                for label in (0, 1)]
    return {
        "observations": observations, "class_groups": count(),
        "policy_candidates": count("policy_candidate=1"), "review_groups": count("policy_candidate=0"),
        "label_0": count("candidate_label=0"), "label_1": count("candidate_label=1"),
        "historical_candidates": count("policy_candidate=1 AND context_usable=1 AND historical_available_at IS NOT NULL"),
        "future_seed_candidates": count("policy_candidate=1 AND context_usable=1 AND observed_available_at IS NOT NULL"),
        "reasons": dict(sorted(reasons.items())), "coverage": coverage,
        "candidate_jobs": db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT project,job_id FROM class_targets" + condition +
                                     (" AND " if condition else " WHERE ") + "policy_candidate=1)", args).fetchone()[0],
        "candidate_classes": db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT project,test_name FROM class_targets" + condition +
                                        (" AND " if condition else " WHERE ") + "policy_candidate=1)", args).fetchone()[0],
    }


def prepare_targets(normalized_database: Path, database_path: Path) -> dict:
    source, destination = Path(normalized_database).resolve(), Path(database_path).resolve()
    if source == destination or source == destination.with_suffix(".manifest.json"):
        raise ValueError("Target output must not replace its normalized source")
    raw_root = (ROOT / "data/raw").resolve()
    if destination == raw_root or raw_root in destination.parents:
        raise ValueError("Target output must stay outside raw data")
    no_sidecars(destination)
    expected_db = file_state(destination)
    expected_manifest = file_state(destination.with_suffix(".manifest.json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=destination.name + "-", suffix=".building", dir=destination.parent, delete=False) as handle:
        building = Path(handle.name)
    try:
        with readonly_snapshot(source) as src, closing(sqlite3.connect(building)) as db:
            required = {"jobs", "source_files", "test_executions", "execution_flags", "rejected_rows", "provenance"}
            present = {row[0] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if required - present:
                raise ValueError("Input is not a normalized observation database")
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or src.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Normalized source failed integrity checks")
            source_sha = file_sha256(source)
            raw_sources = [dict(row) for row in src.execute("SELECT project,relative_path,sha256 FROM source_files ORDER BY project")]
            job_rows = [dict(row) for row in src.execute("SELECT * FROM jobs ORDER BY project,job_id")]
            db.executescript(SCHEMA)
            for row in job_rows:
                db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                    row["project"], row["job_id"], row["build_id"], None, None, row["metadata_conflict"],
                    row["build_started_at"], row["build_finished_at"], 0, None, "[]",
                ))
            evidence = src.execute(
                "SELECT e.*,s.relative_path,s.sha256 AS source_sha256 FROM test_executions e "
                "JOIN source_files s USING(source_id) ORDER BY e.project,e.job_id,e.test_name,e.source_id,e.record_number"
            )
            observation_count = 0
            for key, group in groupby(evidence, key=lambda row: (row["project"], row["job_id"], row["test_name"])):
                members = list(group)
                project, job, name = key
                policy_reasons = set()
                if len(members) > 1:
                    policy_reasons.add("repeated_class_requires_review")
                # Group-level reason: mixed repeated observations are already
                # held for review, without declaring the entire group skipped.
                if all(row["reported_non_skipped_count"] <= 0 for row in members):
                    policy_reasons.add("no_non_skipped_methods_reported")
                if not JAVA_STYLE.fullmatch(name):
                    policy_reasons.add("atypical_name_requires_review")
                elif "." not in name:
                    policy_reasons.add("unqualified_name_requires_review")
                label = None if policy_reasons else members[0]["failed_observed"]
                target_id = db.execute("INSERT INTO class_targets(project,job_id,test_name,observation_count,candidate_label,policy_candidate,context_usable) "
                                       "VALUES(?,?,?,?,?,?,0)", (project, job, name, len(members), label, int(label is not None))).lastrowid
                db.executemany("INSERT INTO target_observations VALUES(?,?,?,?,?,?)", (
                    (target_id, row["execution_id"], row["relative_path"], row["source_sha256"], row["record_number"], row["source_line_end"])
                    for row in members
                ))
                db.executemany("INSERT INTO target_reasons VALUES(?,?,?)", ((target_id, "policy", code) for code in sorted(policy_reasons)))
                observation_count += len(members)
            capture = datetime.now(timezone.utc)
            for row in _job_contexts(job_rows, capture):
                start = row["start"].isoformat() if row["start"] is not None else None
                finish = row["finish"].isoformat() if row["finish"] is not None else None
                db.execute("UPDATE jobs SET build_started_at=?,build_finished_at=?,context_usable=?,historical_available_at=?,temporal_reasons_json=? "
                           "WHERE project=? AND job_id=?", (start, finish, row["context_usable"], row["historical_available_at"],
                                                         _json(sorted(row["reasons"])), row["project"], row["job_id"]))
                db.execute("UPDATE class_targets SET context_usable=?,historical_available_at=?,observed_available_at=? WHERE project=? AND job_id=?",
                           (row["context_usable"], row["historical_available_at"], capture.isoformat(), row["project"], row["job_id"]))
                for code in sorted(row["reasons"]):
                    db.execute("INSERT INTO target_reasons SELECT target_id,'temporal',? FROM class_targets WHERE project=? AND job_id=?",
                               (code, row["project"], row["job_id"]))
            if observation_count != src.execute("SELECT COUNT(*) FROM test_executions").fetchone()[0]:
                raise ValueError("Observation lineage is incomplete")
            projects = [row[0] for row in src.execute("SELECT DISTINCT project FROM source_files ORDER BY project")]
            report = {
                "schema_version": 1, "policy_version": POLICY,
                "capture_completed_at": capture.isoformat(), "database": str(destination),
                "source": {"database": str(source), "sha256": source_sha, "raw_sources": raw_sources},
                "totals": _summary(db), "projects": [{"project": project, **_summary(db, project)} for project in projects],
                "readiness": {"training_enabled": False,
                              "historical": "blocked_missing_usable_explicit_finishes" if not _summary(db)["historical_candidates"] else "candidate_history_requires_additional_validation",
                              "prospective": "new_future_builds_and_predictions_must_be_collected", "future_evaluation_records": 0},
                "limits": LIMITS,
            }
            db.execute("INSERT INTO provenance VALUES('target_report',?)", (_json(report),))
            db.commit()
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Target snapshot failed integrity checks")
        manifest = publish_snapshot(building, destination, {
            "schema_version": 1, "policy_version": POLICY, "capture_completed_at": report["capture_completed_at"],
            "source_sha256": source_sha, "training_enabled": False,
        }, expected_database_state=expected_db, expected_manifest_state=expected_manifest)
        report["database_sha256"] = manifest["sha256"]
        return report
    finally:
        building.unlink(missing_ok=True)


def available_history(database_path: Path, project: str, target_job_id: str) -> list[int]:
    """Return candidate IDs with explicit historical completion before target start.

    Local capture time is never substituted for a CI completion timestamp.
    This does not assert exhaustive job coverage or authorize model training.
    """
    with readonly_snapshot(Path(database_path), verify_manifest=True) as db:
        target = db.execute("SELECT * FROM jobs WHERE project=? AND job_id=?", (project, str(target_job_id))).fetchone()
        if target is None or not target["context_usable"] or target["build_id"] is None or target["build_started_at"] is None:
            raise ValueError("Target requires a consistent build and explicit CI start")
        start = _time(target["build_started_at"])
        result = []
        for row in db.execute(
            "SELECT c.target_id,c.historical_available_at FROM historical_candidates c JOIN jobs j USING(project,job_id) "
            "WHERE c.project=? AND j.build_id<>? ORDER BY c.target_id", (project, target["build_id"])
        ):
            if _time(row["historical_available_at"]) < start:
                result.append(row["target_id"])
        return result


def write_reports(report: dict, output_dir: Path) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "targets.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    totals = report["totals"]
    lines = ["# Cibles candidates au niveau classe / job", "",
             f"Politique `{report['policy_version']}` ; capture UTC `{report['capture_completed_at']}`.", "",
             "Projets : " + ", ".join(f"`{item['project']}`" for item in report["projects"]) + ".", "",
             f"**{totals['observations']} observations → {totals['class_groups']} couples**, tous conservés.", "",
             "| Résultat | Couples |", "|---|---:|",
             f"| Labels candidats | {totals['policy_candidates']} |",
             f"| Label 0 : sans échec observé | {totals['label_0']} |",
             f"| Label 1 : échec observé | {totals['label_1']} |",
             f"| À réviser, label NULL | {totals['review_groups']} |",
             f"| Candidats avec fin explicite utilisable | {totals['historical_candidates']} |",
             f"| Candidats avec contexte pour une collecte future | {totals['future_seed_candidates']} |", "",
             "Un label est proposé seulement pour une observation unique, des méthodes non ignorées déclarées et un nom ASCII qualifié. "
             "Une durée nulle conserve le label. Ces règles ne certifient ni l'identité Java, ni la population d'évaluation.", "",
             "## Couverture selon le label", "",
             "| Label | Candidats | Avec contexte build/début | Avec fin explicite utilisable |", "|---|---:|---:|---:|"]
    for item in totals["coverage"]:
        lines.append(f"| {item['label']} | {item['candidates']} | {item['with_context']} | {item['with_explicit_finish']} |")
    lines += ["", "## Motifs de révision et limites temporelles", "",
              "Les motifs se chevauchent et ne s'additionnent pas en couples distincts.", "",
              "| Motif | Couples concernés |", "|---|---:|"]
    lines += [f"| {reason} | {number} |" for reason, number in totals["reasons"].items()]
    lines += ["", "## Deux dates, deux usages", "",
              "historical_available_at exige une fin explicite cohérente pour tous les jobs du build observés dans cette source. "
              "available_history utilise le début stocké de la cible, exige une fin strictement antérieure et exclut le même build et les autres projets.", "",
              "observed_available_at indique quand ce pipeline avait lu ces données dans cette capture. future_history_seed concerne seulement "
              "de nouvelles décisions après capture ; elle ne recrée pas les features des décisions de 2012–2016. Aucun nouvel essai prospectif n'est encore enregistré.", "",
              "Aucun entraînement activé. Les trois garde-fous supplémentaires restent la vérification des identités, la population d'évaluation et les conditions de réutilisation.", "",
              "## Traçabilité", "",
              f"Source normalisée SHA-256 : `{report['source']['sha256']}`.", "",
              f"Base produite SHA-256 : `{report['database_sha256']}`.", "",
              "Chaque cible conserve tous ses liens aux observations et leurs empreintes de fichier et numéros d'enregistrement. "
              "Le manifeste externe est vérifié par l'API d'historique. Les deux fichiers sont remplacés séparément : une paire incohérente est refusée.", ""]
    lines += [f"- {limit}" for limit in report["limits"]]
    (output_dir / "targets.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/processed/test-executions.sqlite")
    parser.add_argument("--database", type=Path, default=ROOT / "data/processed/class-targets.sqlite")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/data-targets")
    args = parser.parse_args()
    raw = (ROOT / "data/raw").resolve()
    if args.output_dir.resolve() == raw or raw in args.output_dir.resolve().parents:
        parser.error("Reports must stay outside raw data")
    report = prepare_targets(args.source, args.database)
    write_reports(report, args.output_dir)
    print(json.dumps(report["totals"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
