"""Preserve validated RTPTorrent observations in a traceable SQLite database.

Defaults to the LittleProxy pilot. This is observation normalization, not a
training dataset: no repetitions are merged and no current outcomes are features.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
import tempfile
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .audit_dataset import COLUMNS, JAVA_STYLE, read_result_rows
    from .inspect_dataset import parse_raw_result
else:
    from audit_dataset import COLUMNS, JAVA_STYLE, read_result_rows
    from inspect_dataset import parse_raw_result


ROOT = Path(__file__).resolve().parents[2]
PILOT = "adamfisk@LittleProxy"
MAX_SQLITE_INTEGER = 2**63 - 1
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE source_files(
 source_id INTEGER PRIMARY KEY, project TEXT NOT NULL,
 relative_path TEXT NOT NULL UNIQUE, sha256 TEXT, bytes INTEGER NOT NULL,
 header_json TEXT NOT NULL, raw_rows INTEGER NOT NULL DEFAULT 0,
 UNIQUE(source_id,project)
);
CREATE TABLE jobs(
 project TEXT NOT NULL, job_id TEXT NOT NULL, build_id TEXT, build_number TEXT,
 build_started_at TEXT, build_finished_at TEXT, ci_status TEXT,
 original_commit TEXT, metadata_source TEXT,
 metadata_conflict INTEGER NOT NULL DEFAULT 0 CHECK(metadata_conflict IN (0,1)),
 metadata_present INTEGER NOT NULL DEFAULT 0 CHECK(metadata_present IN (0,1)),
 PRIMARY KEY(project,job_id)
);
CREATE TABLE job_commits(
 project TEXT NOT NULL, job_id TEXT NOT NULL, commit_sha TEXT NOT NULL, source TEXT NOT NULL,
 PRIMARY KEY(project,job_id,commit_sha,source),
 FOREIGN KEY(project,job_id) REFERENCES jobs(project,job_id)
);
CREATE TABLE job_issues(
 project TEXT NOT NULL, job_id TEXT NOT NULL, reason TEXT NOT NULL,
 PRIMARY KEY(project,job_id,reason),
 FOREIGN KEY(project,job_id) REFERENCES jobs(project,job_id)
);
CREATE TABLE test_executions(
 execution_id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL,
 record_number INTEGER NOT NULL CHECK(record_number>0),
 source_line_end INTEGER NOT NULL CHECK(source_line_end>0),
 project TEXT NOT NULL, job_id TEXT NOT NULL, test_name TEXT NOT NULL,
 position INTEGER NOT NULL CHECK(position>=0),
 duration_seconds REAL NOT NULL CHECK(duration_seconds>=0),
 method_count INTEGER NOT NULL CHECK(method_count>=0),
 failures INTEGER NOT NULL CHECK(failures>=0), errors INTEGER NOT NULL CHECK(errors>=0),
 skipped INTEGER NOT NULL CHECK(skipped>=0),
 reported_non_skipped_count INTEGER NOT NULL CHECK(reported_non_skipped_count=method_count-skipped),
 failed_observed INTEGER NOT NULL CHECK(failed_observed IN (0,1)),
 observation_status TEXT NOT NULL CHECK(observation_status IN
   ('no_non_skipped_methods_reported','failure_observed','no_failure_observed')),
 raw_values_json TEXT NOT NULL, raw_signature TEXT NOT NULL,
 CHECK(failures+errors+skipped<=method_count),
 CHECK(failed_observed=CASE WHEN failures>0 OR errors>0 THEN 1 ELSE 0 END),
 UNIQUE(source_id,record_number),
 FOREIGN KEY(source_id,project) REFERENCES source_files(source_id,project),
 FOREIGN KEY(project,job_id) REFERENCES jobs(project,job_id)
);
CREATE TABLE rejected_rows(
 source_id INTEGER NOT NULL REFERENCES source_files(source_id),
 record_number INTEGER NOT NULL, source_line_end INTEGER NOT NULL,
 reason TEXT NOT NULL, raw_values_json TEXT NOT NULL,
 PRIMARY KEY(source_id,record_number)
);
CREATE TABLE execution_flags(
 execution_id INTEGER NOT NULL REFERENCES test_executions(execution_id), code TEXT NOT NULL,
 PRIMARY KEY(execution_id,code)
);
CREATE TABLE provenance(key TEXT PRIMARY KEY,value_json TEXT NOT NULL);
CREATE VIEW execution_context AS
 SELECT e.*,s.relative_path AS source_file,s.sha256 AS source_sha256,
 j.build_id,j.build_number,j.build_started_at,j.build_finished_at,j.ci_status,
 j.metadata_conflict,j.metadata_present
 FROM test_executions e JOIN jobs j ON j.project=e.project AND j.job_id=e.job_id
 JOIN source_files s ON s.source_id=e.source_id;
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _outside_sources(path: Path, source: Path) -> None:
    if path == source or source in path.parents:
        raise ValueError("Normalized database and reports must be outside the raw dataset")


def _no_sqlite_sidecars(path: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        if Path(str(path) + suffix).exists():
            raise ValueError(f"Use a closed, checkpointed SQLite database without sidecars: {path.name}")


def _file_state(path: Path):
    if not path.exists():
        return None
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _ingest(database: sqlite3.Connection, root: Path, project: str) -> None:
    path = root / project / f"{project}.csv"
    before = path.stat()
    with path.open(encoding="utf-8-sig", newline="") as source:
        header = next(csv.reader(source), [])
    source_id = database.execute(
        "INSERT INTO source_files(project,relative_path,bytes,header_json) VALUES(?,?,?,?)",
        (project, path.relative_to(root).as_posix(), before.st_size, _json(header)),
    ).lastrowid
    digest = hashlib.sha256()
    record_number = 0
    for record_number, (line, row) in enumerate(read_result_rows(path, digest), start=1):
        # JSON pairs preserve the None key used by DictReader for extra cells.
        raw_json = _json(list(row.items()))
        try:
            job, test, position, duration, counts = parse_raw_result(row)
            if position > MAX_SQLITE_INTEGER or any(value > MAX_SQLITE_INTEGER for value in counts.values()):
                raise ValueError("integer_out_of_sqlite_range")
        except ValueError as exc:
            database.execute("INSERT INTO rejected_rows VALUES(?,?,?,?,?)",
                             (source_id, record_number, line, str(exc), raw_json))
            continue
        job = str(int(job))
        failed = int(counts["failures"] > 0 or counts["errors"] > 0)
        non_skipped = counts["count"] - counts["skipped"]
        status = ("no_non_skipped_methods_reported" if non_skipped == 0 else
                  "failure_observed" if failed else "no_failure_observed")
        database.execute("INSERT OR IGNORE INTO jobs(project,job_id) VALUES(?,?)", (project, job))
        execution_id = database.execute(
            "INSERT INTO test_executions(source_id,record_number,source_line_end,project,job_id,test_name,"
            "position,duration_seconds,method_count,failures,errors,skipped,reported_non_skipped_count,"
            "failed_observed,observation_status,raw_values_json,raw_signature) VALUES(" + ",".join("?" for _ in range(17)) + ")",
            (source_id, record_number, line, project, job, test, position, duration, counts["count"],
             counts["failures"], counts["errors"], counts["skipped"], non_skipped, failed, status,
             raw_json, _json([row[column] for column in COLUMNS])),
        ).lastrowid
        flags = []
        if duration == 0:
            flags.append("duration_zero")
        if counts["count"] == 0:
            flags.append("no_methods_reported")
        if counts["count"] > 0 and counts["count"] == counts["skipped"]:
            flags.append("all_methods_skipped")
        if not JAVA_STYLE.fullmatch(test):
            flags.append("name_atypical")
        elif "." not in test:
            flags.append("name_unqualified")
        database.executemany("INSERT INTO execution_flags VALUES(?,?)", ((execution_id, flag) for flag in flags))
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"Source changed during normalization: {path}")
    database.execute("UPDATE source_files SET sha256=?,raw_rows=? WHERE source_id=?",
                     (digest.hexdigest(), record_number, source_id))


def _group_flags(database: sqlite3.Connection) -> None:
    database.executescript("""
    CREATE INDEX execution_class ON test_executions(project,job_id,test_name);
    CREATE INDEX execution_position ON test_executions(project,job_id,position);
    CREATE INDEX execution_signature ON test_executions(project,raw_signature);
    CREATE TEMP TABLE class_groups AS
      SELECT project,job_id,test_name,COUNT(*) n,MIN(failed_observed) lo,MAX(failed_observed) hi
      FROM test_executions GROUP BY project,job_id,test_name;
    INSERT INTO execution_flags
      SELECT e.execution_id,'repeated_class' FROM test_executions e JOIN class_groups g
      USING(project,job_id,test_name) WHERE g.n>1;
    INSERT INTO execution_flags
      SELECT e.execution_id,'opposing_observed_labels' FROM test_executions e JOIN class_groups g
      USING(project,job_id,test_name) WHERE g.lo<>g.hi;
    CREATE TEMP TABLE position_groups AS
      SELECT project,job_id,position,COUNT(*) n,COUNT(DISTINCT test_name) classes
      FROM test_executions GROUP BY project,job_id,position;
    INSERT INTO execution_flags
      SELECT e.execution_id,'position_repeated' FROM test_executions e JOIN position_groups g
      USING(project,job_id,position) WHERE g.n>1;
    INSERT INTO execution_flags
      SELECT e.execution_id,'position_collision' FROM test_executions e JOIN position_groups g
      USING(project,job_id,position) WHERE g.classes>1;
    CREATE TEMP TABLE signature_groups AS
      SELECT project,raw_signature,COUNT(*) n FROM test_executions GROUP BY project,raw_signature;
    INSERT INTO execution_flags
      SELECT e.execution_id,'exact_text_copy' FROM test_executions e JOIN signature_groups g
      USING(project,raw_signature) WHERE g.n>1;
    """)


def _copy_metadata(database: sqlite3.Connection, metadata: sqlite3.Connection | None, projects: list[str]) -> None:
    if metadata is not None:
        issues_present = metadata.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='job_issues'").fetchone()
        for project in projects:
            for row in metadata.execute(
                "SELECT job_id,build_id,build_number,started_at,finished_at,status,commit_sha,source,conflict FROM jobs WHERE project=?", (project,)
            ):
                database.execute(
                    "UPDATE jobs SET build_id=?,build_number=?,build_started_at=?,build_finished_at=?,ci_status=?,"
                    "original_commit=?,metadata_source=?,metadata_conflict=?,metadata_present=1 WHERE project=? AND job_id=?",
                    (*row[1:], project, str(int(row[0]))),
                )
            for job, sha, source in metadata.execute("SELECT job_id,commit_sha,source FROM job_commits WHERE project=?", (project,)):
                database.execute(
                    "INSERT OR IGNORE INTO job_commits SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM jobs WHERE project=? AND job_id=?)",
                    (project, str(int(job)), sha, source, project, str(int(job))),
                )
            if issues_present:
                for job, reason in metadata.execute("SELECT job_id,reason FROM job_issues WHERE project=?", (project,)):
                    database.execute(
                        "INSERT OR IGNORE INTO job_issues SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM jobs WHERE project=? AND job_id=?)",
                        (project, str(int(job)), reason, project, str(int(job))),
                    )
    for code, condition in (
        ("missing_build_mapping", "build_id IS NULL"),
        ("missing_build_start", "build_started_at IS NULL"),
        ("missing_build_finish", "build_finished_at IS NULL"),
        ("metadata_conflict", "metadata_conflict<>0"),
    ):
        database.execute(f"INSERT OR IGNORE INTO job_issues SELECT project,job_id,? FROM jobs WHERE {condition}", (code,))


def _project_report(database: sqlite3.Connection, project: str) -> dict:
    def scalar(sql: str):
        return database.execute(sql, (project,)).fetchone()[0]

    return {
        "project": project,
        "rows": scalar("SELECT COALESCE(SUM(raw_rows),0) FROM source_files WHERE project=?"),
        "valid_rows": scalar("SELECT COUNT(*) FROM test_executions WHERE project=?"),
        "rejected_rows": scalar("SELECT COUNT(*) FROM rejected_rows r JOIN source_files s USING(source_id) WHERE s.project=?"),
        "jobs": scalar("SELECT COUNT(*) FROM jobs WHERE project=?"),
        "failed_observations": scalar("SELECT COUNT(*) FROM test_executions WHERE project=? AND failed_observed=1"),
        "no_non_skipped_methods_reported": scalar("SELECT COUNT(*) FROM test_executions WHERE project=? AND reported_non_skipped_count=0"),
        "repeated_class_groups": scalar("SELECT COUNT(*) FROM class_groups WHERE project=? AND n>1"),
        "opposing_label_groups": scalar("SELECT COUNT(*) FROM class_groups WHERE project=? AND lo<>hi"),
        "position_collision_groups": scalar("SELECT COUNT(*) FROM position_groups WHERE project=? AND classes>1"),
        "exact_duplicate_extra_rows": scalar("SELECT COALESCE(SUM(n-1),0) FROM signature_groups WHERE project=?"),
        "jobs_with_build": scalar("SELECT COUNT(*) FROM jobs WHERE project=? AND build_id IS NOT NULL AND metadata_conflict=0"),
        "builds": scalar("SELECT COUNT(DISTINCT build_id) FROM jobs WHERE project=? AND metadata_conflict=0"),
        "jobs_with_start": scalar("SELECT COUNT(*) FROM jobs WHERE project=? AND build_started_at IS NOT NULL AND metadata_conflict=0"),
        "jobs_with_finish": scalar("SELECT COUNT(*) FROM jobs WHERE project=? AND build_finished_at IS NOT NULL AND metadata_conflict=0"),
        "commit_relations": scalar("SELECT COUNT(*) FROM job_commits WHERE project=?"),
        "flags": dict(database.execute(
            "SELECT f.code,COUNT(*) FROM execution_flags f JOIN test_executions e USING(execution_id) WHERE e.project=? GROUP BY f.code", (project,)
        )),
        "rejection_reasons": dict(database.execute(
            "SELECT reason,COUNT(*) FROM rejected_rows r JOIN source_files s USING(source_id) WHERE s.project=? GROUP BY reason", (project,)
        )),
    }


def normalize_dataset(
    dataset_root: Path, database_path: Path, *, projects: list[str] | None = None,
    metadata_database: Path | None = None,
) -> dict:
    dataset_root, database_path = Path(dataset_root).resolve(), Path(database_path).resolve()
    if not dataset_root.is_dir():
        raise ValueError(f"Dataset directory not found: {dataset_root}")
    _outside_sources(database_path, dataset_root)
    selected = sorted(set([PILOT] if projects is None else projects))
    available = {p.name for p in dataset_root.iterdir() if p.is_dir() and p.name != "repo" and (p / f"{p.name}.csv").is_file()}
    if not selected or set(selected) - available:
        raise ValueError(f"Unknown or empty project selection: {selected}")
    metadata_path = Path(metadata_database).resolve() if metadata_database is not None else None
    if metadata_path == database_path:
        raise ValueError("Destination database must not replace the metadata source")
    if metadata_path is not None and not metadata_path.is_file():
        raise ValueError(f"Metadata database not found: {metadata_path}")
    if metadata_path is not None:
        _no_sqlite_sidecars(metadata_path)
    _no_sqlite_sidecars(database_path)
    destination_before = _file_state(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=database_path.name + "-", suffix=".building", dir=database_path.parent, delete=False) as file:
        building = Path(file.name)
    csv.field_size_limit(32 * 1024 * 1024)
    try:
        with ExitStack() as stack:
            metadata = None
            metadata_provenance = None
            if metadata_path is not None:
                metadata = stack.enter_context(closing(sqlite3.connect(metadata_path.as_uri() + "?mode=ro", uri=True)))
                metadata.execute("BEGIN")
                metadata.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
                _no_sqlite_sidecars(metadata_path)
                metadata_before = metadata_path.stat()
                with metadata_path.open("rb") as source:
                    metadata_provenance = {"filename": metadata_path.name, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}
            database = stack.enter_context(closing(sqlite3.connect(building)))
            database.executescript(SCHEMA)
            for project in selected:
                print(f"Normalizing {project}...", file=sys.stderr, flush=True)
                _ingest(database, dataset_root, project)
            _copy_metadata(database, metadata, selected)
            _group_flags(database)
            items = [_project_report(database, project) for project in selected]
            totals = {key: sum(item[key] for item in items) for key in items[0] if key not in ("project", "flags", "rejection_reasons")}
            totals["flags"] = dict(database.execute("SELECT code,COUNT(*) FROM execution_flags GROUP BY code"))
            if totals["rows"] != totals["valid_rows"] + totals["rejected_rows"]:
                raise ValueError("Input rows do not balance with observations and rejected rows")
            if database.execute("SELECT COUNT(*) FROM execution_context").fetchone()[0] != totals["valid_rows"]:
                raise ValueError("Metadata context changed observation cardinality")
            if metadata_path is not None:
                _no_sqlite_sidecars(metadata_path)
                metadata_after = metadata_path.stat()
                if (metadata_before.st_size, metadata_before.st_mtime_ns) != (metadata_after.st_size, metadata_after.st_mtime_ns):
                    raise ValueError("Metadata source changed during normalization")
            report = {
                "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                "database": database_path.name, "metadata_source": metadata_provenance,
                "sources": [dict(zip(("project", "file", "sha256", "bytes"), row)) for row in database.execute(
                    "SELECT project,relative_path,sha256,bytes FROM source_files ORDER BY project"
                )],
                "projects": items, "totals": totals,
                "history_eligibility": "not_certified",
                "examples": {"first_repeated_class": []},
                "warnings": [
                    "Une ligne valide représente une observation ; aucune répétition n'est fusionnée ou supprimée.",
                    "L'identité traçable est empreinte du CSV + numéro d'enregistrement ; source_line_end est la fin physique, pas le numéro d'enregistrement.",
                    "Les valeurs textuelles sont conservées en JSON ; les types numériques servent aux contrôles et requêtes.",
                    "Les indicateurs peuvent se chevaucher : leurs compteurs ne s'additionnent pas en un nombre de lignes distinctes.",
                    "count - skipped est un nombre déclaré de méthodes non ignorées, pas une preuve d'exécution de leurs corps.",
                    "Un label sans échec, une observation entièrement ignorée et une réussite démontrée ne sont pas assimilés.",
                    "Les indicateurs de nom sont heuristiques ; les résultats opposés ne prouvent pas une instabilité.",
                    "Les valeurs duration, failures, errors, skipped et les indicateurs dérivés des résultats courants ne sont pas des features disponibles avant exécution.",
                    "Les dates copiées sont au niveau build ; aucune date manquante n'est inventée et aucun historique temporel n'est certifié.",
                    "Les relations job/commit restent séparées ; une jointure n:m ne doit pas multiplier les observations dans les statistiques.",
                    "metadata_present signale une ligne dans la base CI, qui inventorie aussi les jobs sans correspondance build ; utiliser jobs_with_build pour la couverture.",
                    "Les bases source et destination doivent rester statiques et fermées aux écritures concurrentes ; les journaux SQLite présents sont refusés.",
                ],
            }
            repeated = database.execute(
                "SELECT e.project,e.job_id,e.test_name FROM test_executions e JOIN execution_flags f USING(execution_id) "
                "WHERE f.code='repeated_class' ORDER BY e.source_id,e.record_number LIMIT 1"
            ).fetchone()
            if repeated:
                cursor = database.execute(
                    "SELECT record_number,source_line_end,job_id,test_name,position,duration_seconds,method_count,failures,errors,skipped "
                    "FROM test_executions WHERE project=? AND job_id=? AND test_name=? ORDER BY source_id,record_number LIMIT 5", repeated
                )
                names = [column[0] for column in cursor.description]
                report["examples"]["first_repeated_class"] = [dict(zip(names, row)) for row in cursor]
            for key, value in (("schema_version", 1), ("normalization_report", report)):
                database.execute("INSERT INTO provenance VALUES(?,?)", (key, _json(value)))
            database.commit()
            if database.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Foreign key integrity check failed")
            if database.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite integrity check failed")
        # Both SQLite connections are explicitly closed before replacement on Windows.
        _no_sqlite_sidecars(database_path)
        if _file_state(database_path) != destination_before:
            raise ValueError("Destination changed during normalization; previous database preserved")
        building.replace(database_path)
        return report
    finally:
        building.unlink(missing_ok=True)


def write_reports(report: dict, output_dir: Path) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "normalization.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    t = report["totals"]
    lines = ["# Normalisation des observations de tests", "",
             f"Exécution UTC : `{report['created_at']}`. Base locale : `{report['database']}`.", "",
             f"**{t['rows']} lignes sources**, **{t['valid_rows']} observations conservées**, **{t['rejected_rows']} lignes invalides mises à part**.", "",
             "## Ce qui a été construit", "",
             "Chaque observation valide conserve ses valeurs numériques, les huit valeurs textuelles de référence, toutes les cellules sources en JSON, "
             "le fichier, son empreinte SHA-256, le numéro d'enregistrement et la ligne physique de fin. Les lignes invalides restent dans rejected_rows avec leur motif.", "",
             "| Table ou vue | Rôle |", "|---|---|",
             "| source_files | Identité et empreinte des CSV |",
             "| test_executions | Une observation par enregistrement valide, même si classe ou ligne répétée |",
             "| rejected_rows | Valeurs et motifs des enregistrements invalides |",
             "| execution_flags | Indicateurs de qualité, tous les membres des groupes sont signalés |",
             "| jobs | Relations build et dates au niveau build, sans inventer les manquantes |",
             "| job_commits | Relations multiples vers les commits, avec leurs sources |",
             "| job_issues | Correspondances absentes ou contradictoires, motifs de la source CI |",
             "| execution_context | Une observation avec son contexte, sans joindre les commits multiples |",
             "| provenance | Version du schéma et rapport de construction |", "",
             "## Résultats", "",
             "| Projet | Lignes sources | Conservées | Invalides | Jobs | Observations avec échec | Couples répétés | Labels opposés | Jobs avec build | Fin explicite |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["projects"]:
        keys = ("rows", "valid_rows", "rejected_rows", "jobs", "failed_observations", "repeated_class_groups", "opposing_label_groups", "jobs_with_build", "jobs_with_finish")
        lines.append(f"| {item['project']} | " + " | ".join(str(item[key]) for key in keys) + " |")
    lines += ["", "## Indicateurs des observations", "", "| Indicateur | Observations concernées |", "|---|---:|"]
    lines += [f"| {code} | {count} |" for code, count in sorted(t["flags"].items())]
    lines += ["", "Les indicateurs se chevauchent. Une durée nulle n'efface pas le résultat observé. "
              "no_non_skipped_methods_reported distingue les compteurs sans méthode non ignorée d'un résultat sans échec sur des méthodes déclarées non ignorées.", "",
              "## Validation et limites", "",
              "Les contrôles de construction vérifient la conservation du nombre d'enregistrements, la cardinalité de la vue de contexte, "
              "les clés étrangères et l'intégrité SQLite. Une base provisoire n'est publiée qu'après ces contrôles ; une erreur préserve la base précédente.", "",
              "Les répétitions ne deviennent pas automatiquement une seule classe à classer. La granularité et les règles de normalisation des cibles ML "
              "restent à établir. Aucune table d'entraînement ni prédiction n'est produite.", ""]
    lines += [f"- {warning}" for warning in report["warnings"]]
    if report["examples"]["first_repeated_class"]:
        lines += ["", "## Exemple conservé sans fusion", "",
                  "Les lignes suivantes concernent le premier couple répété rencontré. Les enregistrements CSV et les lignes physiques sont distingués.", "",
                  "| Enregistrement CSV | Ligne physique de fin | Job | Classe | Position | Durée, s | Méthodes déclarées | Échecs | Erreurs | Ignorées |",
                  "|---:|---:|---|---|---:|---:|---:|---:|---:|---:|"]
        for example in report["examples"]["first_repeated_class"]:
            keys = ("record_number", "source_line_end", "job_id", "test_name", "position", "duration_seconds", "method_count", "failures", "errors", "skipped")
            lines.append("| " + " | ".join(str(example[key]) for key in keys) + " |")
    lines += ["", "La vérification séparée des sources publiques de dates de fin est décrite dans [le rapport d'échantillonnage](ci-end-probe.md).", ""]
    (output_dir / "normalization.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/raw/rtptorrent/MSR2")
    parser.add_argument("--projects", nargs="+", default=[PILOT])
    parser.add_argument("--database", type=Path, default=ROOT / "data/processed/test-executions.sqlite")
    parser.add_argument("--metadata-database", type=Path, default=ROOT / "data/processed/ci-metadata.sqlite")
    parser.add_argument("--without-metadata", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/data-normalization")
    args = parser.parse_args()
    try:
        _outside_sources(args.output_dir.resolve(), args.data_dir.resolve())
        report = normalize_dataset(args.data_dir, args.database, projects=args.projects,
                                   metadata_database=None if args.without_metadata else args.metadata_database)
        write_reports(report, args.output_dir)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        print(f"Normalization failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report["totals"], ensure_ascii=False))
    print(f"Database: {args.database.resolve()}\nReports: {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
