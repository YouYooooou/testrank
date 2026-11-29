"""Audit RTPTorrent quality in disk partitions, without modifying source data.

Only aggregate reports are retained. No test rows are removed or normalized into
a training table, and metadata coverage does not imply temporal eligibility.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .inspect_dataset import RAW_COLUMNS, parse_raw_result
else:
    from inspect_dataset import RAW_COLUMNS, parse_raw_result


ROOT = Path(__file__).resolve().parents[2]
COLUMNS = ("travisJobId", "testName", "index", "duration", "count", "failures", "errors", "skipped")
JAVA_STYLE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*\Z")
MAX_EXAMPLES = 5
MAX_PARTITION_BYTES = 128 * 1024 * 1024
QUALITY_COUNTERS = (
    "distinct_job_class_pairs", "repeated_job_class_pairs", "repeated_pair_rows",
    "repeated_pair_extra_rows", "jobs_with_repeated_classes", "exact_duplicate_extra_rows",
    "divergent_job_class_pairs", "consistent_nonfailure_pairs", "consistent_failure_pairs",
    "conflicting_label_pairs", "jobs_with_label_conflicts", "repeated_job_position_pairs",
    "position_collision_pairs", "jobs_with_position_collisions", "atypical_name_rows",
    "unqualified_name_rows", "zero_method_rows", "fully_skipped_rows",
)


def _outside_sources(path: Path, dataset_root: Path) -> None:
    if path == dataset_root or dataset_root in path.parents:
        raise ValueError("Work and report directories must be outside the source dataset")


def read_result_rows(path: Path, digest):
    # Hash the original bytes while reading CSV, including quoted multiline cells.
    with path.open("rb") as source:
        def decoded_lines():
            for number, raw_line in enumerate(source):
                digest.update(raw_line)
                yield raw_line.decode("utf-8-sig" if number == 0 else "utf-8")

        reader = csv.DictReader(decoded_lines())
        fields = reader.fieldnames or []
        missing = RAW_COLUMNS - set(fields)
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        if len(fields) != len(set(fields)):
            raise ValueError(f"{path}: duplicate column names")
        for row in reader:
            yield reader.line_num, row


def _examples_append(examples: list, value: dict) -> None:
    if len(examples) < MAX_EXAMPLES:
        examples.append(value)


def _audit_partition(path: Path, quality: Counter, examples: dict) -> None:
    # Jobs are assigned by numeric ID modulo N, so interleaved rows meet again.
    # Values are: row count, observed-label bitmask, signature -> first CSV line.
    pairs: dict[tuple[str, str], list] = {}
    positions: dict[tuple[str, int], list] = {}
    with path.open(encoding="utf-8") as source:
        for encoded in source:
            line, *values = json.loads(encoded)
            job, test = str(int(values[0])), values[1].strip()
            position = int(values[2])
            failed = int(values[5]) > 0 or int(values[6]) > 0
            pair = pairs.setdefault((job, test), [0, 0, {}])
            pair[0] += 1
            pair[1] |= 2 if failed else 1
            signature = tuple(values)
            if signature in pair[2]:
                quality["exact_duplicate_extra_rows"] += 1
                _examples_append(examples["exact_duplicates"], {
                    "job": job, "test": test,
                    "first_line": pair[2][signature], "repeated_line": line,
                })
            else:
                pair[2][signature] = line
            position_group = positions.setdefault((job, position), [0, set()])
            position_group[0] += 1
            position_group[1].add(test)

    repeated_jobs, conflicting_jobs, collision_jobs = set(), set(), set()
    quality["distinct_job_class_pairs"] += len(pairs)
    for (job, test), (count, labels, signatures) in pairs.items():
        if count <= 1:
            continue
        quality["repeated_job_class_pairs"] += 1
        quality["repeated_pair_rows"] += count
        quality["repeated_pair_extra_rows"] += count - 1
        quality["divergent_job_class_pairs"] += int(len(signatures) > 1)
        repeated_jobs.add(job)
        category = {1: "consistent_nonfailure_pairs", 2: "consistent_failure_pairs", 3: "conflicting_label_pairs"}[labels]
        quality[category] += 1
        _examples_append(examples["repeated_classes"], {
            "job": job, "test": test, "rows": count,
            "distinct_signatures": len(signatures), "label_conflict": labels == 3,
            "lines": sorted(signatures.values())[:MAX_EXAMPLES],
        })
        if labels == 3:
            conflicting_jobs.add(job)
            _examples_append(examples["label_conflicts"], {
                "job": job, "test": test, "lines": sorted(signatures.values())[:MAX_EXAMPLES],
            })
    for (job, position), (count, classes) in positions.items():
        quality["repeated_job_position_pairs"] += int(count > 1)
        if len(classes) > 1:
            quality["position_collision_pairs"] += 1
            collision_jobs.add(job)
            _examples_append(examples["position_collisions"], {
                "job": job, "position": position, "classes": sorted(classes)[:MAX_EXAMPLES],
            })
    # Every job is in one partition, so these distinct-job counts are additive.
    quality["jobs_with_repeated_classes"] += len(repeated_jobs)
    quality["jobs_with_label_conflicts"] += len(conflicting_jobs)
    quality["jobs_with_position_collisions"] += len(collision_jobs)


def _metadata_coverage(database: sqlite3.Connection | None, project: str, jobs: dict[str, bool]) -> dict:
    result = {key: 0 for key in (
        "jobs_with_build", "jobs_with_start", "jobs_with_finish", "temporal_ready_jobs",
        "jobs_with_commits", "conflicts", "builds", "builds_with_observed_test_failure",
        "failed_jobs_with_build", "nonfailed_jobs_with_build",
    )}
    result.update(available=database is not None, build_coverage=None,
                  failed_job_build_coverage=None, nonfailed_job_build_coverage=None)
    if database is None:
        return result
    builds, failed_builds = set(), set()
    for row in database.execute(
        "SELECT job_id,build_id,started_at,finished_at,conflict FROM jobs WHERE project=?", (project,)
    ):
        job = str(int(row[0]))
        if job not in jobs:
            continue
        if row[4]:
            result["conflicts"] += 1
            continue
        if row[1] is None:
            continue
        result["jobs_with_build"] += 1
        result["jobs_with_start"] += int(row[2] is not None)
        result["jobs_with_finish"] += int(row[3] is not None)
        if row[2] and row[3]:
            start = datetime.fromisoformat(row[2])
            finish = datetime.fromisoformat(row[3])
            result["temporal_ready_jobs"] += int(
                start.tzinfo is not None and finish.tzinfo is not None and finish >= start
            )
        builds.add(row[1])
        if jobs[job]:
            result["failed_jobs_with_build"] += 1
            failed_builds.add(row[1])
        else:
            result["nonfailed_jobs_with_build"] += 1
    commits = {str(int(row[0])) for row in database.execute(
        "SELECT DISTINCT c.job_id FROM job_commits c JOIN jobs j "
        "ON j.project=c.project AND j.job_id=c.job_id WHERE c.project=? AND j.conflict=0", (project,)
    )}
    failed = sum(jobs.values())
    result.update(
        jobs_with_commits=len(jobs.keys() & commits), builds=len(builds),
        builds_with_observed_test_failure=len(failed_builds),
        build_coverage=result["jobs_with_build"] / len(jobs) if jobs else None,
        failed_job_build_coverage=result["failed_jobs_with_build"] / failed if failed else None,
        nonfailed_job_build_coverage=result["nonfailed_jobs_with_build"] / (len(jobs) - failed) if len(jobs) > failed else None,
    )
    return result


def _audit_project(path: Path, project: str, database, work_dir: Path, partitions: int) -> dict:
    before = path.stat()
    digest = hashlib.sha256()
    raw: Counter = Counter()
    quality: Counter = Counter()
    reasons: Counter = Counter()
    jobs: dict[str, bool] = {}
    tests, atypical_names, unqualified_names = set(), set(), set()
    examples = {key: [] for key in (
        "invalid_rows", "exact_duplicates", "repeated_classes", "label_conflicts", "position_collisions"
    )}
    largest_partition = 0
    with tempfile.TemporaryDirectory(prefix="testrank-audit-", dir=work_dir) as temporary:
        scratch = Path(temporary).resolve()
        if scratch.parent != work_dir:
            raise ValueError("Unexpected temporary workspace location")
        with ExitStack() as stack:
            spools = [stack.enter_context((scratch / f"{number:04d}.jsonl").open(
                "w", encoding="utf-8", buffering=65536
            )) for number in range(partitions)]
            for line, row in read_result_rows(path, digest):
                raw["rows"] += 1
                if raw["rows"] % 1_000_000 == 0:
                    print(f"  {project}: {raw['rows']:,} rows partitioned", file=sys.stderr, flush=True)
                try:
                    job, test, position, duration, counts = parse_raw_result(row)
                except ValueError as exc:
                    reasons[str(exc)] += 1
                    _examples_append(examples["invalid_rows"], {"line": line, "reason": str(exc)})
                    continue
                job = str(int(job))
                failed = counts["failures"] > 0 or counts["errors"] > 0
                jobs[job] = jobs.get(job, False) or failed
                tests.add(test)
                raw["valid_rows"] += 1
                raw["failed_test_executions"] += int(failed)
                raw["zero_duration_rows"] += int(duration == 0)
                quality["zero_method_rows"] += int(counts["count"] == 0)
                quality["fully_skipped_rows"] += int(counts["count"] > 0 and counts["skipped"] == counts["count"])
                if not JAVA_STYLE.fullmatch(test):
                    quality["atypical_name_rows"] += 1
                    atypical_names.add(test)
                elif "." not in test:
                    quality["unqualified_name_rows"] += 1
                    unqualified_names.add(test)
                values = [row[column] for column in COLUMNS]
                spools[int(job) % partitions].write(json.dumps(
                    [line, *values], ensure_ascii=False, separators=(",", ":")
                ) + "\n")

        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(f"Source changed during audit: {path}")
        for number in range(partitions):
            partition = scratch / f"{number:04d}.jsonl"
            size = partition.stat().st_size
            largest_partition = max(largest_partition, size)
            if size > MAX_PARTITION_BYTES:
                raise ValueError(
                    f"Partition exceeds {MAX_PARTITION_BYTES} bytes for {project}; "
                    "increase --partitions. A single oversized job needs a separate disk-based audit."
                )
            if size:
                _audit_partition(partition, quality, examples)
            partition.unlink()

    valid = raw["valid_rows"]
    raw_report = {key: raw[key] for key in (
        "rows", "valid_rows", "failed_test_executions", "zero_duration_rows"
    )}
    raw_report.update(invalid_rows=raw["rows"] - valid, jobs=len(jobs), failed_jobs=sum(jobs.values()),
                      tests=len(tests), invalid_reasons=dict(sorted(reasons.items())))
    quality_report = {key: quality[key] for key in QUALITY_COUNTERS}
    quality_report.update(
        repeated_pair_rate=quality["repeated_job_class_pairs"] / quality["distinct_job_class_pairs"] if quality["distinct_job_class_pairs"] else None,
        atypical_names=sorted(atypical_names)[:MAX_EXAMPLES],
        unqualified_names=sorted(unqualified_names)[:MAX_EXAMPLES],
    )
    return {
        "project": project,
        "source": {"file": f"{project}/{path.name}", "bytes": before.st_size, "sha256": digest.hexdigest()},
        "raw": raw_report, "quality": quality_report, "examples": examples,
        "metadata": _metadata_coverage(database, project, jobs),
        "processing": {"partitions": partitions, "largest_partition_bytes": largest_partition},
    }


def audit_dataset(
    dataset_root: Path, projects: list[str] | None = None, *,
    metadata_database: Path | None = None, work_dir: Path | None = None, partitions: int = 128,
) -> dict:
    dataset_root = Path(dataset_root).resolve()
    if not dataset_root.is_dir():
        raise ValueError(f"Dataset directory does not exist: {dataset_root}")
    if not 1 <= partitions <= 1024:
        raise ValueError("partitions must be between 1 and 1024")
    available = {directory.name: directory for directory in dataset_root.iterdir()
                 if directory.is_dir() and directory.name != "repo"
                 and (directory / f"{directory.name}.csv").is_file()}
    selected = sorted(available if projects is None else set(projects))
    if unknown := set(selected) - available.keys():
        raise ValueError(f"Unknown projects: {', '.join(sorted(unknown))}")
    if not selected:
        raise ValueError("No project result CSV found")
    work_dir = Path(work_dir or ROOT / "data/processed/audit-work").resolve()
    _outside_sources(work_dir, dataset_root)
    work_dir.mkdir(parents=True, exist_ok=True)
    csv.field_size_limit(32 * 1024 * 1024)
    metadata_source = None
    with ExitStack() as stack:
        database = None
        if metadata_database is not None:
            metadata_database = Path(metadata_database).resolve()
            if not metadata_database.is_file():
                raise ValueError(f"Metadata database not found: {metadata_database}")
            database = stack.enter_context(closing(sqlite3.connect(metadata_database.as_uri() + "?mode=ro", uri=True)))
            with metadata_database.open("rb") as source:
                metadata_source = {"filename": metadata_database.name, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}
        results = []
        for project in selected:
            print(f"Auditing {project}...", file=sys.stderr, flush=True)
            results.append(_audit_project(available[project] / f"{project}.csv", project, database, work_dir, partitions))
            last = results[-1]
            print(f"  done: {last['raw']['valid_rows']:,} valid rows, "
                  f"{last['quality']['repeated_job_class_pairs']:,} repeated pairs, "
                  f"{last['quality']['conflicting_label_pairs']:,} label conflicts", file=sys.stderr, flush=True)
    totals = {key: sum(item["raw"][key] for item in results) for key in (
        "rows", "valid_rows", "invalid_rows", "jobs", "failed_jobs", "failed_test_executions", "zero_duration_rows"
    )}
    totals.update({key: sum(item["quality"][key] for item in results) for key in QUALITY_COUNTERS})
    totals.update({key: sum(item["metadata"][key] for item in results) for key in (
        "jobs_with_build", "jobs_with_start", "jobs_with_finish", "jobs_with_commits", "temporal_ready_jobs", "conflicts"
    )})
    return {
        "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "full_dataset" if projects is None else "selected_projects",
        "discovered_projects": len(available), "metadata_source": metadata_source,
        "definitions": {
            "label": "failures > 0 or errors > 0",
            "exact_duplicate": "Equal textual values in the eight required CSV columns; formatting differences are preserved.",
            "group_keys": "Job IDs canonicalized as decimal strings; test names stripped; positions parsed as integers.",
            "name_flags": "ASCII Java-name heuristic only; short or atypical names require review, not automatic exclusion.",
        },
        "projects": results, "totals": totals,
        "warnings": [
            "Aucune ligne source n'est supprimée ou fusionnée ; les invalides sont exclus uniquement des statistiques validées.",
            "Un label sans échec ne prouve pas que des méthodes ont effectivement été exécutées.",
            "Les répétitions à labels opposés ne prouvent pas à elles seules une instabilité du test.",
            "Les noms atypiques ou courts ne permettent pas de certifier une identité de classe Java.",
            "La couverture CI décrit les jobs présents dans les lignes valides ; les statuts de build ne remplacent pas les labels de classes.",
            "La couverture et les contrôles structurels ne certifient ni la disponibilité temporelle des résultats ni la compatibilité Maven.",
            "Les classes distinctes sont comptées par projet ; les nombres de jobs agrégés sont des couples (projet, job).",
            "La mémoire des regroupements dépend d'une partition ; les inventaires de jobs et de noms restent en mémoire par projet. Une partition dépassant 128 Mio est refusée avant chargement.",
        ],
    }


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{100 * value:.2f} %"


def write_reports(report: dict, output_dir: Path) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    totals = report["totals"]
    lines = ["# Audit de qualité de RTPTorrent", "",
             f"Exécution UTC : `{report['created_at']}`. Projets audités : {len(report['projects'])}/{report['discovered_projects']}.", "",
             f"**{totals['rows']:,} lignes lues**, dont **{totals['valid_rows']:,} valides** et **{totals['invalid_rows']} invalides**.", "",
             "Le label classe vaut échec si `failures > 0` ou `errors > 0`. Les groupes sont calculés uniquement sur les lignes valides. "
             "Les données brutes sont ouvertes en lecture seule et aucune observation n'est supprimée ou fusionnée.", "",
             "## Répétitions et positions", "",
             "Les copies identiques comparent les huit valeurs textuelles CSV. Les répétitions de classe regroupent `(job, classe)` ; "
             "les collisions regroupent `(job, index)` et exigent plusieurs classes différentes. Les trois colonnes de labels portent uniquement sur les couples répétés.", "",
             "| Projet | Lignes valides | Invalides | Couples répétés | Copies excédentaires identiques | Répétés sans échec | Répétés en échec | Labels opposés | Collisions de positions |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["projects"]:
        raw, quality = item["raw"], item["quality"]
        values = [raw["valid_rows"], raw["invalid_rows"], *[quality[key] for key in (
            "repeated_job_class_pairs", "exact_duplicate_extra_rows", "consistent_nonfailure_pairs",
            "consistent_failure_pairs", "conflicting_label_pairs", "position_collision_pairs"
        )]]
        lines.append(f"| {item['project']} | " + " | ".join(str(value) for value in values) + " |")
    lines += ["", "## Volume et mesures à examiner", "",
              "Les noms courts peuvent désigner une classe dans le package par défaut ; les noms atypiques relèvent d'une heuristique ASCII, "
              "pas d'une vérification du code Java. Les durées nulles limitent l'interprétation des métriques de temps.", "",
              "| Projet | Jobs | Jobs avec échec | Noms distincts | Exécutions avec échec | Durées nulles | Lignes à nom atypique | Lignes à nom court | Méthodes count=0 | Tout ignoré |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["projects"]:
        raw, quality = item["raw"], item["quality"]
        lines.append(f"| {item['project']} | {raw['jobs']} | {raw['failed_jobs']} | {raw['tests']} | "
                     f"{raw['failed_test_executions']} | {raw['zero_duration_rows']} | {quality['atypical_name_rows']} | "
                     f"{quality['unqualified_name_rows']} | {quality['zero_method_rows']} | {quality['fully_skipped_rows']} |")
    lines += ["", "## Couverture des métadonnées CI", "",
              "Les couvertures distinguent les jobs ayant au moins une classe en échec de ceux sans échec observé. "
              "Les correspondances en conflit sont exclues. Les builds avec échec de test sont déduits des classes observées, pas du statut global CI.", "",
              "| Projet | Jobs avec build | Couverture totale | Couverture jobs avec échec | Couverture jobs sans échec | Avec commit | Builds avec échec de test | Fin explicite |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["projects"]:
        meta = item["metadata"]
        lines.append(f"| {item['project']} | {meta['jobs_with_build']} | {_percent(meta['build_coverage'])} | "
                     f"{_percent(meta['failed_job_build_coverage'])} | {_percent(meta['nonfailed_job_build_coverage'])} | "
                     f"{meta['jobs_with_commits']} | {meta['builds_with_observed_test_failure']} | {meta['jobs_with_finish']} |")
    lines += ["", "## Choisir les projets et préparer la suite", "",
              "Comparer le volume d'échecs, les répétitions, les labels opposés, les noms à examiner, les durées nulles "
              "et la couverture CI avant d'établir une liste de trois à cinq projets. Le rapport ne certifie pas le périmètre Maven ou mono-module.", "",
              f"Jobs avec build, début et fin explicites cohérents : **{totals['temporal_ready_jobs']}**. "
              "Ce compteur ne constitue pas un jeu d'entraînement ni un découpage temporel. Les dates de fin manquantes doivent encore être traitées.", "",
              "## Exemples et limites", "",
              "Les exemples sont limités à cinq par catégorie et projet. Le JSON contient aussi les empreintes SHA-256 des CSV, "
              "les raisons d'invalidité, les noms à examiner et les tailles des partitions. L'ordre des exemples dépend du partitionnement.", ""]
    for item in report["projects"]:
        quality = item["quality"]
        interesting = {key: values for key, values in item["examples"].items() if values}
        if interesting or quality["atypical_names"] or quality["unqualified_names"]:
            lines += [f"### {item['project']}", ""]
            if item["raw"]["invalid_reasons"]:
                lines.append(f"- Lignes invalides : `{json.dumps(item['raw']['invalid_reasons'], ensure_ascii=False)}`.")
            if quality["atypical_names"]:
                lines.append(f"- Noms atypiques, exemples : `{json.dumps(quality['atypical_names'], ensure_ascii=False)}`.")
            if quality["unqualified_names"]:
                lines.append(f"- Noms courts, exemples : `{json.dumps(quality['unqualified_names'], ensure_ascii=False)}`.")
            for category, values in interesting.items():
                lines.append(f"- `{category}` : `{json.dumps(values[:2], ensure_ascii=False)}`.")
            lines.append("")
    lines += [f"- {warning}" for warning in report["warnings"]]
    lines.append("")
    (output_dir / "audit.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/raw/rtptorrent/MSR2")
    parser.add_argument("--projects", nargs="+", help="Exact project names; omit to audit all projects.")
    parser.add_argument("--metadata-database", type=Path, default=ROOT / "data/processed/ci-metadata.sqlite")
    parser.add_argument("--without-metadata", action="store_true")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "data/processed/audit-work")
    parser.add_argument("--partitions", type=int, default=128)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/data-quality")
    args = parser.parse_args()
    try:
        source, destination = args.data_dir.resolve(), args.output_dir.resolve()
        _outside_sources(destination, source)
        report = audit_dataset(source, args.projects,
                               metadata_database=None if args.without_metadata else args.metadata_database,
                               work_dir=args.work_dir, partitions=args.partitions)
        write_reports(report, destination)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        print(f"Audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report["totals"], ensure_ascii=False))
    print(f"Reports: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
