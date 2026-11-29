"""Inspect RTPTorrent without loading its result tables into memory.

Run from the repository root with Python 3.11 or later; no packages required.
This is an inventory and quality check, not a training or normalization step.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Iterator


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
RAW_COLUMNS = {
    "travisJobId", "testName", "index", "duration", "count",
    "failures", "errors", "skipped",
}
MAX_EXAMPLES = 5


def _rows(path: Path, required: set[str]) -> Iterator[tuple[int, dict]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            yield reader.line_num, row


def _identifier(value: str | None) -> str:
    if value is None or not value.strip() or not value.strip().isascii():
        raise ValueError("invalid_job_id")
    value = value.strip()
    if not value.isdecimal() or int(value) <= 0:
        raise ValueError("invalid_job_id")
    return value


def parse_raw_result(row: dict) -> tuple[str, str, int, float, dict[str, int]]:
    """Validate one raw result using the inspection report's exclusion reasons."""
    if None in row or any(row.get(key) is None for key in RAW_COLUMNS):
        raise ValueError("malformed_row")
    job = _identifier(row["travisJobId"])
    test = row["testName"].strip()
    if not test:
        raise ValueError("missing_test_name")
    try:
        position = int(row["index"])
        counts = {key: int(row[key]) for key in ("count", "failures", "errors", "skipped")}
    except (ValueError, TypeError):
        raise ValueError("invalid_integer") from None
    if position < 0 or any(value < 0 for value in counts.values()):
        raise ValueError("negative_integer")
    if counts["failures"] + counts["errors"] + counts["skipped"] > counts["count"]:
        raise ValueError("inconsistent_method_counts")
    try:
        duration = float(row["duration"])
    except (ValueError, TypeError):
        raise ValueError("invalid_duration") from None
    if not math.isfinite(duration) or duration < 0:
        raise ValueError("invalid_duration")
    return job, test, position, duration, counts


def _inspect_raw(path: Path) -> tuple[dict, dict[str, bool]]:
    counters: Counter = Counter()
    methods: Counter = Counter()
    reasons: Counter = Counter()
    examples: list[dict] = []
    jobs: dict[str, bool] = {}
    tests: set[str] = set()
    total_duration = 0.0
    for line, row in _rows(path, RAW_COLUMNS):
        counters["rows"] += 1
        if counters["rows"] % 1_000_000 == 0:
            print(f"  {path.parent.name}: {counters['rows']:,} result rows read", file=sys.stderr, flush=True)
        try:
            job, test, position, duration, counts = parse_raw_result(row)
        except ValueError as exc:
            reason = str(exc)
            reasons[reason] += 1
            if len(examples) < MAX_EXAMPLES:
                examples.append({"line": line, "reason": reason})
            continue

        failed = counts["failures"] > 0 or counts["errors"] > 0
        counters["valid_rows"] += 1
        counters["failed_test_executions"] += int(failed)
        counters["zero_duration_rows"] += int(duration == 0)
        counters["non_java_style_rows"] += int(test.startswith("//"))
        methods.update(counts)
        tests.add(test)
        jobs[job] = jobs.get(job, False) or failed
        total_duration += duration

    valid = counters["valid_rows"]
    failed_jobs = sum(jobs.values())
    result = {
        "file_bytes": path.stat().st_size,
        "rows": counters["rows"],
        "valid_rows": valid,
        "invalid_rows": counters["rows"] - valid,
        "jobs": len(jobs),
        "failed_jobs": failed_jobs,
        "tests": len(tests),
        "failed_test_executions": counters["failed_test_executions"],
        "zero_duration_rows": counters["zero_duration_rows"],
        "non_java_style_rows": counters["non_java_style_rows"],
        "failure_rate": counters["failed_test_executions"] / valid if valid else None,
        "failed_job_rate": failed_jobs / len(jobs) if jobs else None,
        "total_duration_seconds": total_duration,
        "methods": {key: methods[key] for key in ("count", "failures", "errors", "skipped")},
        "invalid_reasons": dict(sorted(reasons.items())),
        "invalid_examples": examples,
        "duplicates_checked": False,
    }
    return result, jobs


def _inspect_builds(project_dir: Path, jobs: dict[str, bool]) -> dict:
    repo_name = project_dir.name.split("@", 1)[-1]
    path = project_dir / "baseline" / f"{repo_name}@untreated.csv"
    job_builds: dict[str, set[str]] = {}
    invalid = 0
    if path.is_file():
        for _, row in _rows(path, {"travisJobId", "travisBuildId"}):
            try:
                if None in row:
                    raise ValueError("malformed_row")
                job = _identifier(row["travisJobId"])
                build = _identifier(row["travisBuildId"])
            except ValueError:
                invalid += 1
                continue
            if job in jobs:
                job_builds.setdefault(job, set()).add(build)

    # Ambiguous mappings cannot establish which build contains a failing job.
    unambiguous = {job: next(iter(builds)) for job, builds in job_builds.items() if len(builds) == 1}
    builds = set(unambiguous.values())
    failed_builds = {build for job, build in unambiguous.items() if jobs[job]}
    return {
        "available": path.is_file(),
        "jobs_mapped": len(job_builds),
        "jobs_unmapped": len(jobs) - len(job_builds),
        "builds": len(builds),
        "failed_builds": len(failed_builds),
        "jobs_with_multiple_builds": sum(len(values) > 1 for values in job_builds.values()),
        "invalid_rows": invalid,
        "timestamps_available": False,
    }


def _inspect_commits(path: Path, relevant_jobs: set[str]) -> tuple[dict[str, set[str]], dict]:
    mappings: dict[str, set[str]] = {}
    metadata = {"available": path.is_file(), "invalid_rows": 0, "commit_column": None}
    if not path.is_file():
        return mappings, metadata
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        fields = set(reader.fieldnames or [])
        commit_column = "git_commit_id" if "git_commit_id" in fields else "sha"
        if "tr_job_id" not in fields or commit_column not in fields:
            raise ValueError(f"{path}: expected tr_job_id and git_commit_id (or sha)")
        metadata["commit_column"] = commit_column
        for row in reader:
            try:
                if None in row:
                    raise ValueError("malformed_row")
                job = _identifier(row["tr_job_id"])
                sha = (row.get(commit_column) or "").strip()
                if not sha:
                    raise ValueError("missing_commit")
            except ValueError:
                metadata["invalid_rows"] += 1
                continue
            if job in relevant_jobs:
                mappings.setdefault(job, set()).add(sha)
    return mappings, metadata


def inspect_dataset(dataset_root: Path, projects: list[str] | None = None) -> dict:
    dataset_root = Path(dataset_root)
    if not dataset_root.is_dir():
        raise ValueError(f"Dataset directory does not exist: {dataset_root}")
    available = {
        directory.name: directory
        for directory in dataset_root.iterdir()
        if directory.is_dir() and directory.name != "repo"
        and (directory / f"{directory.name}.csv").is_file()
    }
    selected = sorted(available if projects is None else set(projects))
    unknown = set(selected) - available.keys()
    if unknown:
        raise ValueError(f"Unknown projects: {', '.join(sorted(unknown))}")
    if not selected:
        raise ValueError(f"No project result CSV found in {dataset_root}")

    results = []
    jobs_by_project = {}
    for name in selected:
        print(f"Inspecting {name}...", file=sys.stderr, flush=True)
        directory = available[name]
        raw, jobs = _inspect_raw(directory / f"{name}.csv")
        builds = _inspect_builds(directory, jobs)
        warnings = []
        if not raw["valid_rows"]:
            warnings.append("Aucune exécution de test valide : ce projet ne peut pas encore être évalué.")
        if raw["invalid_rows"]:
            warnings.append("Des lignes invalides ont été exclues des statistiques ; consulter les exemples.")
        if not builds["available"]:
            warnings.append("Baseline untreated absente : le regroupement par build est indisponible.")
        if builds["jobs_unmapped"]:
            warnings.append("Certains jobs bruts valides n'ont pas de correspondance avec un build.")
        if builds["jobs_with_multiple_builds"]:
            warnings.append("Les correspondances job/build ambiguës sont exclues du comptage des builds.")
        if builds["invalid_rows"]:
            warnings.append("Des lignes invalides de la correspondance job/build ont été ignorées.")
        if raw["non_java_style_rows"]:
            warnings.append("Certains noms de tests commencent par // ; vérifier leur compatibilité Java/Maven.")
        if raw["zero_duration_rows"]:
            warnings.append("Certaines exécutions ont une durée nulle ; vérifier ces mesures avant d'évaluer les gains de temps.")
        results.append({"project": name, "raw": raw, "build_mapping": builds, "warnings": warnings})
        jobs_by_project[name] = jobs

    print("Inspecting job/commit mappings...", file=sys.stderr, flush=True)
    relevant = {job for jobs in jobs_by_project.values() for job in jobs}
    mappings, commit_metadata = _inspect_commits(dataset_root / "tr_all_built_commits.csv", relevant)
    for result in results:
        jobs = jobs_by_project[result["project"]]
        matched = jobs.keys() & mappings.keys()
        distinct_commits = {sha for job in matched for sha in mappings[job]}
        result["commits"] = {
            "jobs_mapped": len(matched),
            "jobs_unmapped": len(jobs) - len(matched),
            "distinct_commits": len(distinct_commits),
            "jobs_with_multiple_commits": sum(len(mappings[job]) > 1 for job in matched),
        }
        if result["commits"]["jobs_unmapped"]:
            result["warnings"].append("Certains jobs bruts valides n'ont pas de correspondance avec un commit.")
        if result["commits"]["jobs_with_multiple_commits"]:
            result["warnings"].append("Certains jobs correspondent à plusieurs commits ; préserver cette relation complète.")

    warnings = [
        "Aucune date de début/fin de build n'a été vérifiée. L'ordre des lignes et les identifiants numériques ne garantissent pas un découpage sans fuite temporelle.",
        "Conserver tous les jobs d'un même build ensemble ; utiliser uniquement les résultats disponibles avant la prédiction.",
        "Les statistiques comptent les lignes brutes valides comme exécutions de classes. Les doublons (job, test) et les positions répétées n'ont pas été vérifiés.",
        "Ce script ne vérifie pas la compatibilité Maven, le périmètre multi-modules ni la licence du dataset.",
        "Les baselines optimal-* utilisent les résultats connus et ne doivent jamais devenir des features du modèle.",
    ]
    if not commit_metadata["available"]:
        warnings.append("Le fichier global de correspondance job/commit est absent.")
    if commit_metadata["invalid_rows"]:
        warnings.append("Des lignes invalides de la correspondance globale job/commit ont été ignorées.")
    return {
        "schema_version": 1,
        "scope": "full_dataset" if projects is None else "selected_projects",
        "discovered_projects": len(available),
        "label": "failures > 0 or errors > 0 (class execution)",
        "commit_mapping": commit_metadata,
        "projects": results,
        "warnings": warnings,
    }


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.2f} %"


def write_reports(report: dict, output_dir: Path) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "inspection.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    lines = [
        "# Inspection locale de RTPTorrent", "",
        f"Projets inspectés : {len(report['projects'])} / {report['discovered_projects']} détectés.", "",
        f"Lignes brutes : {sum(item['raw']['rows'] for item in report['projects'])}. "
        f"Lignes invalides exclues : {sum(item['raw']['invalid_rows'] for item in report['projects'])}.", "",
        "Une exécution de classe est en échec si `failures > 0` ou `errors > 0`. "
        "Les méthodes ignorées ne sont pas des échecs. Les taux sont calculés sur les lignes valides.", "",
        "## Résultats par projet", "",
        "| Projet | Exécutions valides | Classes distinctes | Jobs | Jobs en échec | Taux de classes en échec | Builds mappés | Builds en échec | Lignes invalides |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in report["projects"]:
        raw, build = item["raw"], item["build_mapping"]
        lines.append(
            f"| {item['project']} | {raw['valid_rows']} | {raw['tests']} | {raw['jobs']} | "
            f"{raw['failed_jobs']} | {_percent(raw['failure_rate'])} | {build['builds']} | "
            f"{build['failed_builds']} | {raw['invalid_rows']} |"
        )
    lines += ["", "## Couverture des correspondances", "",
              "Les dénominateurs sont les jobs présents dans les lignes brutes valides. "
              "Les nombres de builds excluent les jobs associés à plusieurs builds.", "",
              "| Projet | Jobs avec build | Jobs avec commit | Jobs avec plusieurs commits |",
              "|---|---:|---:|---:|"]
    for item in report["projects"]:
        total = item["raw"]["jobs"]
        lines.append(f"| {item['project']} | {item['build_mapping']['jobs_mapped']}/{total} | "
                     f"{item['commits']['jobs_mapped']}/{total} | {item['commits']['jobs_with_multiple_commits']} |")

    only_failed_builds = [item for item in report["projects"]
                          if item["build_mapping"]["builds"] > 0
                          and item["build_mapping"]["failed_builds"] == item["build_mapping"]["builds"]]
    if only_failed_builds:
        lines += ["", f"**Point de vigilance :** pour {len(only_failed_builds)} projet(s), tous les builds "
                  "identifiés via `untreated` ont un échec. Cette correspondance peut couvrir un "
                  "sous-ensemble très différent de l'historique complet. Ne pas constituer le jeu "
                  "d'entraînement uniquement à partir des jobs couverts par cette table sans "
                  "examiner ce biais de couverture."]

    candidates = sorted(report["projects"], key=lambda item: (-item["build_mapping"]["failed_builds"], item["project"]))
    candidates = [item for item in candidates if item["build_mapping"]["failed_builds"] > 0][:5]
    lines += ["", "## Candidats à examiner", "",
              "Ordre par nombre de builds mappés avec échec, limité à cinq projets. "
              "Ce classement sert à explorer le volume disponible ; il ne valide ni la qualité "
              "des données, ni leur chronologie, ni leur compatibilité Maven.", ""]
    lines += [f"- `{item['project']}` : {item['build_mapping']['failed_builds']} builds avec échec."
              for item in candidates] or ["Aucun candidat avec build en échec identifié."]
    lines += ["", "## Limites et points à résoudre", ""]
    lines += [f"- {warning}" for warning in report["warnings"]]
    for item in report["projects"]:
        if item["warnings"]:
            lines += ["", f"### {item['project']}", ""]
            lines += [f"- {warning}" for warning in item["warnings"]]
    lines += ["", "Les durées cumulées décrivent le travail total des tests, pas la durée murale "
              "de CI : des jobs peuvent s'exécuter en parallèle. Les détails et les exemples de "
              "lignes invalides figurent dans `inspection.json`.", ""]
    (output_dir / "inspection.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=REPOSITORY_ROOT / "data/raw/rtptorrent/MSR2")
    parser.add_argument("--projects", nargs="+", help="Exact project directory names; omit to inspect all projects.")
    parser.add_argument("--output-dir", type=Path, default=REPOSITORY_ROOT / "docs/data-inspection")
    args = parser.parse_args()
    try:
        # Keep generated reports outside the source dataset.
        source = args.data_dir.resolve()
        destination = args.output_dir.resolve()
        if destination == source or source in destination.parents:
            raise ValueError("Output directory must be outside the source dataset")
        report = inspect_dataset(source, args.projects)
        write_reports(report, destination)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Inspection failed: {exc}", file=sys.stderr)
        return 1
    print(f"Inspected {len(report['projects'])} projects. Reports: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
