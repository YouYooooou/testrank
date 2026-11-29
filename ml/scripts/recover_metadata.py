"""Join local RTPTorrent jobs to a TravisTorrent CSV/CSV.gz; never infer CI end times."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
NULLS = {"", "na", "n/a", "null", "none"}
REQUIRED = {"tr_job_id", "tr_build_id", "gh_project_name"}
JOB_COLUMNS = (
    "project", "job_id", "build_id", "build_number", "started_at", "finished_at",
    "status", "commit_sha", "source", "conflict",
)


def _open_csv(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    return opener(path, "rt", encoding="utf-8-sig", newline="")


def _value(value: str | None) -> str | None:
    value = (value or "").strip()
    return None if value.lower() in NULLS else value


def _id(value: str | None) -> str:
    value = _value(value)
    if not value or not value.isascii() or not value.isdecimal() or int(value) <= 0:
        raise ValueError("invalid numeric identifier")
    return str(int(value))


def _timestamp(value: str | None) -> str | None:
    value = _value(value)
    if value is None:
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}", value):
        raise ValueError("A full CI timestamp is required; a calendar date is insufficient")
    # TravisTorrent documents UTC, including its timezone-less CSV timestamps.
    parsed = datetime.fromisoformat(value.replace(" UTC", "+00:00").replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _inventory(root: Path, cache: Path | None = None) -> tuple[dict, dict]:
    jobs = {}
    statistics = {}
    directories = sorted(path for path in root.iterdir() if path.is_dir() and path.name != "repo")
    raw_files = [directory / f"{directory.name}.csv" for directory in directories
                 if (directory / f"{directory.name}.csv").is_file()]
    signature = [{"path": str(path.relative_to(root)), "bytes": path.stat().st_size,
                  "mtime_ns": path.stat().st_mtime_ns} for path in raw_files]

    def add_job(project: str, job: str) -> None:
        if job in jobs:
            raise ValueError(f"Job {job} appears in multiple raw projects")
        jobs[job] = dict.fromkeys(JOB_COLUMNS)
        jobs[job].update(project=project, job_id=job, source="raw", conflict=0)

    if cache and cache.is_file():
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("sources") == signature and cached.get("schema_version") == 1:
            for project, identifiers in cached["jobs"].items():
                for job in identifiers:
                    add_job(project, _id(job))
            print("Using unchanged local job inventory.", file=sys.stderr, flush=True)
            return jobs, cached["statistics"]
    for directory in directories:
        path = directory / f"{directory.name}.csv"
        if not path.is_file():
            continue
        print(f"Inventory: {directory.name}", file=sys.stderr, flush=True)
        ids = set()
        invalid_ids = 0
        with _open_csv(path) as source:
            reader = csv.reader(source)
            header = next(reader, [])
            if "travisJobId" not in header:
                raise ValueError(f"Missing travisJobId in {path}")
            position = header.index("travisJobId")
            for row in reader:
                try:
                    ids.add(_id(row[position]))
                except (ValueError, IndexError):
                    invalid_ids += 1
        for job in ids:
            add_job(directory.name, job)
        statistics[directory.name] = {"raw_jobs": len(ids), "invalid_raw_id_rows": invalid_ids}
    if not statistics:
        raise ValueError(f"No project result CSV found in {root}")
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cached = {"schema_version": 1, "sources": signature, "statistics": statistics,
                  "jobs": {project: sorted(job["job_id"] for job in jobs.values() if job["project"] == project)
                           for project in statistics}}
        cache.write_text(json.dumps(cached, sort_keys=True) + "\n", encoding="utf-8")
    return jobs, statistics


def recover_metadata(dataset_root: Path, metadata_csv: Path | list[Path], database_path: Path) -> dict:
    dataset_root, database_path = map(Path, (dataset_root, database_path))
    metadata_files = [Path(path) for path in metadata_csv] if isinstance(metadata_csv, (list, tuple)) else [Path(metadata_csv)]
    if not metadata_files:
        raise ValueError("At least one metadata source is required")
    if not dataset_root.is_dir():
        raise ValueError(f"Missing dataset directory: {dataset_root}")
    destination = database_path.resolve()
    if destination in {path.resolve() for path in metadata_files} or destination == dataset_root.resolve() or dataset_root.resolve() in destination.parents:
        raise ValueError("Database must be outside the source dataset and metadata CSV")
    # Validate the schema before creating/replacing any output.
    csv.field_size_limit(32 * 1024 * 1024)
    source_fields = {}
    for path in metadata_files:
        with _open_csv(path) as source:
            fields = set(next(csv.reader(source), []))
        if REQUIRED - fields:
            raise ValueError(f"Missing metadata columns in {path}: {', '.join(sorted(REQUIRED - fields))}")
        source_fields[path] = fields
    jobs, projects = _inventory(dataset_root, database_path.with_suffix(".inventory.json"))
    issues: set[tuple[str, str, str]] = set()
    baseline_jobs: set[str] = set()
    metadata_jobs: set[str] = set()
    metadata_commits: set[tuple[str, str, str, str]] = set()
    counters = Counter()

    def issue(job: dict, reason: str) -> None:
        job["conflict"] = 1
        issues.add((job["project"], job["job_id"], reason))

    def merge(job: dict, values: dict) -> None:
        for field, value in values.items():
            if value is None:
                continue
            if job[field] is not None and job[field] != value:
                issue(job, f"conflicting_{field}")
            else:
                job[field] = value

    for project in projects:
        repo = project.split("@", 1)[-1]
        path = dataset_root / project / "baseline" / f"{repo}@untreated.csv"
        if not path.is_file():
            continue
        with _open_csv(path) as source:
            reader = csv.DictReader(source)
            if not {"travisJobId", "travisBuildId"} <= set(reader.fieldnames or []):
                raise ValueError(f"Missing job/build columns in {path}")
            for row in reader:
                try:
                    job_id, build = _id(row.get("travisJobId")), _id(row.get("travisBuildId"))
                except ValueError:
                    counters["invalid_baseline_rows"] += 1
                    continue
                job = jobs.get(job_id)
                if job is None or job["project"] != project:
                    continue
                baseline_jobs.add(job_id)
                merge(job, {"build_id": build, "build_number": _value(row.get("travisBuildNumber"))})
                job["source"] = "baseline"

    metadata_sources = []
    for metadata_file, fields in source_fields.items():
        start_field = "tr_started_at" if "tr_started_at" in fields else "gh_build_started_at" if "gh_build_started_at" in fields else None
        finish_field = "tr_finished_at" if "tr_finished_at" in fields else None
        commit_field = "git_commit" if "git_commit" in fields else "tr_original_commit" if "tr_original_commit" in fields else None
        source_tag = f"travistorrent:{metadata_file.name}"
        print(f"Joining {metadata_file.name}...", file=sys.stderr, flush=True)
        with _open_csv(metadata_file) as source:
            reader = csv.DictReader(source)
            for row in reader:
                counters["metadata_rows"] += 1
                if counters["metadata_rows"] % 500_000 == 0:
                    print(f"  {counters['metadata_rows']:,} metadata rows read", file=sys.stderr, flush=True)
                try:
                    job_id = _id(row.get("tr_job_id"))
                except ValueError:
                    counters["invalid_metadata_rows"] += 1
                    continue
                job = jobs.get(job_id)
                if job is None:
                    continue
                if None in row or any(row.get(key) is None for key in REQUIRED):
                    issue(job, "malformed_metadata_row")
                    continue
                slug = (_value(row.get("gh_project_name")) or "").replace("/", "@").casefold()
                if slug != job["project"].casefold():
                    issue(job, "repository_mismatch")
                    continue
                try:
                    build = _id(row.get("tr_build_id"))
                except ValueError:
                    issue(job, "invalid_build_id")
                    continue
                metadata_jobs.add(job_id)
                values = {"build_id": build, "build_number": _value(row.get("tr_build_number")),
                          "status": (_value(row.get("tr_status")) or "").lower() or None,
                          "commit_sha": _value(row.get(commit_field)) if commit_field else None}
                for key, field in (("started_at", start_field), ("finished_at", finish_field)):
                    try:
                        values[key] = _timestamp(row.get(field)) if field else None
                    except ValueError:
                        values[key] = None
                        issue(job, f"invalid_{key}")
                merge(job, values)
                evidence = set(job["source"].split("|")) - {"raw"}
                evidence.add(source_tag)
                job["source"] = "|".join(sorted(evidence))
                if values["commit_sha"]:
                    metadata_commits.add((job["project"], job_id, values["commit_sha"], source_tag + ":original"))
                for sha in (_value(row.get("git_all_built_commits")) or "").split("#"):
                    if sha:
                        metadata_commits.add((job["project"], job_id, sha, source_tag + ":built_commits"))
        checksum = hashlib.sha256()
        with metadata_file.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        source_info = {"metadata_filename": metadata_file.name, "metadata_sha256": checksum.hexdigest(),
                       "start_field": start_field, "finish_field": finish_field, "commit_field": commit_field}
        manifest_path = metadata_file.parent / "source.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("filename") == metadata_file.name and manifest.get("sha256") == checksum.hexdigest():
                source_info.update({key: manifest[key] for key in ("source_page", "license", "version_note") if key in manifest})
        metadata_sources.append(source_info)

    # Different jobs of a build must not provide contradictory build-level facts.
    build_groups = defaultdict(list)
    for job in jobs.values():
        if job["started_at"] and job["finished_at"] and job["finished_at"] < job["started_at"]:
            issue(job, "finish_before_start")
        if job["build_id"]:
            build_groups[(job["project"], job["build_id"])].append(job)
    for group in build_groups.values():
        conflicting = any(job["conflict"] for job in group)
        conflicting |= any(len({job[key] for job in group if job[key] is not None}) > 1
                           for key in ("started_at", "finished_at", "status"))
        if conflicting:
            for job in group:
                issue(job, "build_has_conflicting_evidence")

    database_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = database_path.with_name(database_path.name + ".building")
    if temporary.exists():
        raise ValueError(f"Previous incomplete database exists; inspect it before retrying: {temporary}")
    try:
        with closing(sqlite3.connect(temporary)) as database, database:
            database.executescript("""
                CREATE TABLE jobs (
                    project TEXT NOT NULL, job_id TEXT NOT NULL, build_id TEXT,
                    build_number TEXT, started_at TEXT, finished_at TEXT, status TEXT,
                    commit_sha TEXT, source TEXT NOT NULL, conflict INTEGER NOT NULL,
                    PRIMARY KEY(project, job_id)
                );
                CREATE INDEX jobs_build ON jobs(project, build_id);
                CREATE TABLE job_commits (
                    project TEXT NOT NULL, job_id TEXT NOT NULL, commit_sha TEXT NOT NULL,
                    source TEXT NOT NULL, PRIMARY KEY(project, job_id, commit_sha, source),
                    FOREIGN KEY(project, job_id) REFERENCES jobs(project, job_id)
                );
                CREATE TABLE job_issues (
                    project TEXT NOT NULL, job_id TEXT NOT NULL, reason TEXT NOT NULL,
                    PRIMARY KEY(project, job_id, reason)
                );
                CREATE TABLE provenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            database.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                                 (tuple(job[key] for key in JOB_COLUMNS) for job in jobs.values()))
            database.executemany("INSERT OR IGNORE INTO job_commits VALUES (?,?,?,?)", sorted(metadata_commits))
            database.executemany("INSERT INTO job_issues VALUES (?,?,?)", sorted(issues))
            commit_path = dataset_root / "tr_all_built_commits.csv"
            if commit_path.is_file():
                print("Preserving RTPTorrent job/commit relationships...", file=sys.stderr, flush=True)
                with _open_csv(commit_path) as source:
                    reader = csv.DictReader(source)
                    commit_columns = set(reader.fieldnames or [])
                    column = "git_commit_id" if "git_commit_id" in commit_columns else "sha"
                    if not {"tr_job_id", column} <= commit_columns:
                        raise ValueError(f"Missing job/commit columns in {commit_path}")
                    batch = []
                    for row in reader:
                        try:
                            job = jobs.get(_id(row.get("tr_job_id")))
                        except ValueError:
                            counters["invalid_commit_rows"] += 1
                            continue
                        sha = _value(row.get(column))
                        if job and sha:
                            batch.append((job["project"], job["job_id"], sha, "rtptorrent_built_commits"))
                        if len(batch) >= 5000:
                            database.executemany("INSERT OR IGNORE INTO job_commits VALUES (?,?,?,?)", batch)
                            batch.clear()
                    database.executemany("INSERT OR IGNORE INTO job_commits VALUES (?,?,?,?)", batch)

            provenance = {**metadata_sources[0], "metadata_sources": metadata_sources,
                          "timezone": "UTC; timezone-less TravisTorrent values interpreted using documented UTC convention"}
            database.executemany("INSERT INTO provenance VALUES (?,?)", [(key, json.dumps(value)) for key, value in provenance.items()])
            project_reports = []
            for project, stats in projects.items():
                selected = [job for job in jobs.values() if job["project"] == project]
                clean = [job for job in selected if not job["conflict"]]
                mapped_builds = {job["build_id"] for job in clean if job["build_id"]}
                project_reports.append({
                    "project": project, **stats,
                    "baseline_jobs_mapped": sum(job["job_id"] in baseline_jobs for job in selected),
                    "metadata_jobs_mapped": sum(job["job_id"] in metadata_jobs for job in selected),
                    "jobs_with_build": sum(job["build_id"] is not None for job in clean),
                    "jobs_with_start": sum(job["started_at"] is not None for job in clean),
                    "jobs_with_finish": sum(job["finished_at"] is not None for job in clean),
                    "temporal_ready_jobs": sum(bool(job["build_id"] and job["started_at"] and job["finished_at"])
                                               for job in clean),
                    "conflicts": len(selected) - len(clean),
                    "builds": len(mapped_builds),
                    "passed_builds": len({job["build_id"] for job in clean if job["build_id"] and job["status"] == "passed"}),
                    "failed_builds": len({job["build_id"] for job in clean if job["build_id"] and job["status"] == "failed"}),
                    "jobs_with_commits": database.execute("SELECT COUNT(DISTINCT job_id) FROM job_commits WHERE project=?", (project,)).fetchone()[0],
                })
            total_fields = [key for key in project_reports[0] if key != "project"]
            report = {"schema_version": 1, "source": provenance, "counters": dict(counters),
                      "projects": project_reports,
                      "totals": {key: sum(row[key] for row in project_reports) for key in total_fields},
                      "warnings": [
                          "L'inventaire des jobs ne valide pas les résultats de tests : les lignes invalides restent à exclure lors de la normalisation.",
                          "Une date de commit n'est jamais utilisée comme date de CI. La durée ne sert jamais à inventer une date de fin.",
                          "Les jobs en conflit restent en quarantaine. Les correspondances observées restent consultables avec leurs motifs.",
                          "Les dates de fin explicites manquantes empêchent de certifier la disponibilité passée des résultats.",
                          "Le statut passed/failed de TravisTorrent est un statut de build, distinct du label d'une classe de test.",
                      ]}
        # Connections are closed before replacement, including on Windows.
        temporary.replace(database_path)
    except BaseException:
        # Preserve a previous successful database. A failed build can be inspected.
        raise
    return report


def write_reports(report: dict, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "recovery.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    totals = report["totals"]
    lines = ["# Récupération des métadonnées CI", "",
             "Les mêmes identifiants de job relient les résultats RTPTorrent aux métadonnées TravisTorrent. "
             "Le nom du projet doit également correspondre. Les conflits sont conservés en quarantaine.", "",
             f"Nombre de sources rapprochées : **{len(report['source']['metadata_sources'])}**. "
             "Les valeurs contradictoires sont signalées, sans choisir silencieusement une version.", "",
             f"Jobs inventoriés : **{totals['raw_jobs']}**. Avec build utilisable : **{totals['jobs_with_build']}**, "
             f"contre **{totals['baseline_jobs_mapped']}** couverts initialement par untreated.", "",
             f"Avec date de début renseignée : **{totals['jobs_with_start']}**. Avec date de fin explicite : "
             f"**{totals['jobs_with_finish']}**. Conflits : **{totals['conflicts']}**.", "",
             "| Projet | Jobs | Avant : baseline | Après : build sans conflit | Début renseigné | Fin explicite | Avec commit | Conflits | Builds réussis | Builds échoués |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["projects"]:
        keys = ("raw_jobs", "baseline_jobs_mapped", "jobs_with_build", "jobs_with_start", "jobs_with_finish", "jobs_with_commits", "conflicts", "passed_builds", "failed_builds")
        lines.append(f"| {item['project']} | " + " | ".join(str(item[key]) for key in keys) + " |")
    lines += ["", "## Sources vérifiées", ""]
    for source in report["source"]["metadata_sources"]:
        lines += [f"- `{source['metadata_filename']}` ; SHA-256 : `{source['metadata_sha256']}`."]
    lines += ["", "## Peut-on entraîner sans fuite temporelle ?", "",
              f"**{totals['temporal_ready_jobs']} jobs** possèdent les dates de début et fin explicites, "
              "un build et aucune contradiction. Ce contrôle porte uniquement sur les métadonnées ; "
              "la validation des labels, les doublons et le découpage restent à réaliser.", "",
              f"Champ de début lu : `{report['source']['start_field'] or 'absent'}`. Champ de fin lu : `{report['source']['finish_field'] or 'absent'}`.", "",
              "Le champ `gh_build_started_at` est alimenté par `build[:started_at]` dans le code "
              "de l'extracteur officiel TravisTorrent : c'est le début du build. "
              "Il ne suffit pas à établir quand les résultats sont devenus disponibles.", "",
              "Les relations job/commit multiples sont conservées dans SQLite, avec leur source. "
              "Le commit original de CI reste distinct de la liste des commits inclus dans le build.", "",
              "## Limites", ""]
    lines += [f"- {warning}" for warning in report["warnings"]]
    lines += ["", "Les statuts de builds peuvent inclure des erreurs d'infrastructure et des annulations. "
              "Ils ne remplacent pas les labels issus des résultats de tests.", "",
              "Sources : [snapshot exact archivé](https://archive.org/details/travistorrent_8_2_2017.csv), "
              "[autre archive TravisTorrent](https://figshare.com/articles/dataset/TravisTorrent/19314170), "
              "[format officiel](https://testroots.github.io/travistorrent-site/page_dataformat/), "
              "[extracteur officiel](https://github.com/TestRoots/travistorrent-tools/blob/master/lib/ghtorrent_extractor/ghtorrent_extractor.rb), "
              "[article RTPTorrent](https://www.mattis.berlin/files/2020-preprint-mattis-rtptorrent-msr20.pdf).", ""]
    (output_dir / "recovery.md").write_text("\n".join(lines), encoding="utf-8")


def available_history(database_path: Path, project: str, target_job_id: str) -> list[str]:
    """Return only other builds' job results explicitly available before prediction.

    This guard does not create features or claim that test labels are validated.
    Equal timestamps are excluded conservatively; concurrent and incomplete builds
    cannot contribute history, nor can another job from the prediction's build.
    """
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as database:
        target = database.execute(
            "SELECT build_id, started_at, conflict FROM jobs WHERE project=? AND job_id=?",
            (project, str(target_job_id)),
        ).fetchone()
        if target is None or target[0] is None or target[1] is None or target[2]:
            raise ValueError("Prediction requires an unambiguous build and explicit CI start time")
        return [row[0] for row in database.execute(
            "SELECT job_id FROM jobs WHERE project=? AND conflict=0 "
            "AND build_id IS NOT NULL AND build_id!=? AND started_at IS NOT NULL "
            "AND finished_at IS NOT NULL AND finished_at>=started_at AND finished_at<? ORDER BY job_id",
            (project, target[0], target[1]),
        )]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/raw/rtptorrent/MSR2")
    parser.add_argument("--metadata", type=Path, nargs="+", help="One or more metadata CSV/CSV.gz files; existing downloaded snapshots are used by default.")
    parser.add_argument("--database", type=Path, default=ROOT / "data/processed/ci-metadata.sqlite")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/data-recovery")
    parser.add_argument("--inventory-only", action="store_true", help="Prepare the raw job index without reading external metadata.")
    args = parser.parse_args()
    try:
        if args.inventory_only:
            if args.data_dir.resolve() in args.database.resolve().parents:
                raise ValueError("Inventory cache must be outside the source dataset")
            jobs, _ = _inventory(args.data_dir, args.database.with_suffix(".inventory.json"))
            print(f"Inventoried {len(jobs)} jobs.")
            return 0
        metadata_files = args.metadata or [path for path in (
            ROOT / "data/raw/travistorrent/exact/travistorrent_8_2_2017.csv.gz",
            ROOT / "data/raw/travistorrent/final-2017-01-25.csv.gz",
        ) if path.is_file()]
        if not metadata_files:
            raise ValueError("No metadata source found; run fetch_travistorrent.py first")
        source_dirs = (args.data_dir.resolve(), *(path.resolve().parent for path in metadata_files))
        output = args.output_dir.resolve()
        if any(output == path or path in output.parents for path in source_dirs):
            raise ValueError("Reports must be outside source data directories")
        report = recover_metadata(args.data_dir, metadata_files, args.database)
        write_reports(report, args.output_dir)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        print(f"Recovery failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report["totals"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
