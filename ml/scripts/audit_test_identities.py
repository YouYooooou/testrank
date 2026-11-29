"""Compare reported class names with source declarations at original commits.

This is static evidence, not certification of the checkout or tests executed
by CI. Included commits are retained as relationships, never used as substitute
snapshots. The archived HEAD is never substituted for a missing original.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

if __package__:
    from .target_snapshot import file_sha256, readonly_snapshot
else:
    from target_snapshot import file_sha256, readonly_snapshot

ROOT = Path(__file__).resolve().parents[2]
PILOT = "adamfisk@LittleProxy"
SHA = re.compile(r"[0-9a-f]{40}")
NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+")
IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
MAX_BLOB = 2 * 1024 * 1024
LIMITS = [
    "Une correspondance statique ne prouve ni le checkout CI, ni la compilation, ni l'exécution de cette classe.",
    "original_commit est le rôle donné par les métadonnées ; les commits inclus ne sont pas des snapshots de remplacement.",
    "Recherche limitée aux types de premier niveau des fichiers suivis sous src/test/java ; sources générées, dépendances et autres racines restent à examiner.",
    "Classes imbriquées, noms paramétrés et syntaxe non prise en charge restent inconclusifs, sans transformation du nom rapporté.",
    "L'absence d'annotation locale ne rejette pas une classe : ses méthodes de tests peuvent être héritées.",
    "Le POM est lu statiquement ; parents, profils, plugins et POM effectif ne sont pas résolus et aucun build n'est lancé.",
    "Les labels candidats précédents ne sont pas modifiés ; aucune autorisation d'entraînement ni preuve de disponibilité temporelle n'est produite.",
]


def parse_java_source(content: bytes) -> dict:
    """Recognize ASCII top-level type declarations in a deliberately small lexer."""
    result = {"package": None, "types": [], "issues": []}
    if len(content) > MAX_BLOB:
        result["issues"].append("source_too_large")
        return result
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        result["issues"].append("unsupported_source_encoding")
        return result
    # Java treats both CR and LF as line terminators. Normalize only the
    # parser's text; blob IDs and SHA-256 always cover the original bytes.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Java interprets Unicode escapes before lexical comments/strings. Refuse
    # these sources rather than risk matching a declaration in disguised text.
    if re.search(r"\\u+[0-9a-fA-F]{4}", text):
        result["issues"].append("unsupported_unicode_escape")
        return result
    masked = list(text)
    i = 0
    while i < len(text):
        start = i
        if text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                i = len(text)
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                result["issues"].append("unclosed_comment")
                return result
            i = end + 2
        elif text.startswith('"""', i):
            result["issues"].append("unsupported_text_block")
            return result
        elif text[i] in "\"'":
            quote = text[i]
            i += 1
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                elif text[i] == quote:
                    i += 1
                    break
                elif text[i] in "\r\n":
                    result["issues"].append("unclosed_literal")
                    return result
                else:
                    i += 1
            else:
                result["issues"].append("unclosed_literal")
                return result
        else:
            i += 1
            continue
        masked[start:i] = ["\n" if char == "\n" else " " for char in text[start:i]]
    code = "".join(masked)
    if not code.isascii():
        result["issues"].append("unsupported_non_ascii_code")
        return result
    tokens = list(re.finditer(r"[A-Za-z_$][A-Za-z0-9_$]*|[^\s]", code))
    depth = parens = brackets = 0
    declarations = []
    package_seen = False
    for index, token in enumerate(tokens):
        value = token.group()
        top = depth == parens == brackets == 0
        if top and value == "package":
            tail = []
            for following in tokens[index + 1:]:
                if following.group() == ";":
                    break
                tail.append(following.group())
            else:
                result["issues"].append("unsupported_package_declaration")
                return result
            package = "".join(tail)
            alternating = bool(tail) and len(tail) % 2 == 1 and all(
                bool(IDENT.fullmatch(value)) if number % 2 == 0 else value == "."
                for number, value in enumerate(tail)
            )
            if package_seen or not alternating:
                result["issues"].append("unsupported_package_declaration")
                return result
            result["package"] = package
            package_seen = True
        if top and value in ("class", "interface", "enum", "record") and index + 1 < len(tokens):
            name = tokens[index + 1].group()
            if IDENT.fullmatch(name):
                declarations.append({"name": name, "kind": value,
                                     "line": code.count("\n", 0, token.start()) + 1})
        depth += (value == "{") - (value == "}")
        parens += (value == "(") - (value == ")")
        brackets += (value == "[") - (value == "]")
        if min(depth, parens, brackets) < 0:
            result["issues"].append("unbalanced_delimiters")
            return result
    if depth or parens or brackets:
        result["issues"].append("unbalanced_delimiters")
        return result
    for declaration in declarations:
        declaration["qualified_name"] = ((result["package"] + ".") if result["package"] else "") + declaration["name"]
    result["types"] = declarations
    return result


class GitArchive:
    def __init__(self, repository: Path):
        self.repository = Path(repository).resolve()
        self.environment = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1"}
        self.run(["rev-parse", "--git-dir"])

    def run(self, arguments: list[str], content: bytes | None = None) -> bytes:
        command = ["git", "--no-replace-objects", "--git-dir=" + str(self.repository), *arguments]
        completed = subprocess.run(command, input=content, capture_output=True, env=self.environment, timeout=60)
        if completed.returncode:
            raise ValueError("Git archive read failed: " + completed.stderr.decode("utf-8", errors="replace")[:500])
        return completed.stdout

    def objects(self, shas: list[str], maximum: int = MAX_BLOB) -> dict:
        shas = sorted(set(shas))
        if not shas:
            return {}
        if any(not SHA.fullmatch(sha) for sha in shas):
            raise ValueError("Only full lowercase SHA-1 object IDs are accepted")
        metadata = self.run(["cat-file", "--batch-check"], ("\n".join(shas) + "\n").encode("ascii")).decode("ascii").splitlines()
        if len(metadata) != len(shas):
            raise ValueError("Incomplete Git object catalogue")
        result, accepted = {}, []
        for sha, header in zip(shas, metadata):
            parts = header.split()
            if len(parts) == 2 and parts == [sha, "missing"]:
                result[sha] = {"status": "missing"}
                continue
            if len(parts) != 3 or parts[0] != sha:
                raise ValueError("Unexpected Git object catalogue")
            size = int(parts[2])
            result[sha] = {"status": "too_large" if size > maximum else "available", "kind": parts[1], "bytes": size}
            if size <= maximum:
                accepted.append(sha)
        if sum(result[sha]["bytes"] for sha in accepted) > 128 * 1024 * 1024:
            raise ValueError("Git object batch exceeds 128 MiB; narrow the audit scope")
        if accepted:
            stream = io.BytesIO(self.run(["cat-file", "--batch"], ("\n".join(accepted) + "\n").encode("ascii")))
            for sha in accepted:
                header = stream.readline().decode("ascii").strip().split()
                entry = result[sha]
                if header != [sha, entry["kind"], str(entry["bytes"])]:
                    raise ValueError("Git object changed or returned an unexpected type")
                body = stream.read(entry["bytes"])
                if len(body) != entry["bytes"] or stream.read(1) != b"\n":
                    raise ValueError("Incomplete Git object body")
                digest = hashlib.sha1(entry["kind"].encode() + b" " + str(len(body)).encode() + b"\0" + body).hexdigest()
                if digest != sha:
                    raise ValueError("Git object body does not match its ID")
                entry["content"] = body
            if stream.read():
                raise ValueError("Unexpected trailing Git object data")
        return result

    def tree(self, sha: str) -> list[dict]:
        content = self.run(["ls-tree", "-rz", "--full-tree", sha])
        if len(content) > 20 * 1024 * 1024:
            raise ValueError("Git tree listing exceeds audit limit")
        result = []
        for entry in content.split(b"\0"):
            if not entry:
                continue
            metadata, path = entry.split(b"\t", 1)
            mode, kind, blob = metadata.decode("ascii").split()
            result.append({"path": path.decode("utf-8"), "mode": mode, "kind": kind, "blob_sha": blob})
        return result


def pom_summary(content: bytes | None, tree: list[dict]) -> dict:
    result = {"root_pom": content is not None, "pom_paths": [item["path"] for item in tree if item["path"].split("/")[-1] == "pom.xml"],
              "shape": "unresolved", "issues": []}
    if content is None:
        result["issues"].append("root_pom_unavailable")
        return result
    try:
        upper = content.replace(b"\0", b"").upper()
        if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
            raise ValueError("DTD/entity POM is unsupported")
        root = ET.fromstring(content)
        if root.tag.split("}")[-1] != "project":
            raise ValueError("Not a Maven project document")
        def values(tag):
            return [node.text.strip() for node in root.iter() if node.tag.split("}")[-1] == tag and node.text and node.text.strip()]
        result.update(modules=values("module"), declared_test_source_directories=values("testSourceDirectory"),
                      has_parent=any(node.tag.split("}")[-1] == "parent" for node in root),
                      packaging=next((node.text for node in root if node.tag.split("}")[-1] == "packaging"), "jar"))
        result["shape"] = ("single_root_pom_no_declared_modules" if len(result["pom_paths"]) == 1 and not result["modules"]
                           else "multiple_poms_or_declared_modules")
    except (ET.ParseError, ValueError):
        result["issues"].append("unsupported_or_invalid_pom")
    return result


def audit_identities(source: Path, repo: Path, project: str = PILOT) -> dict:
    source = Path(source).resolve()
    with readonly_snapshot(source) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Normalized source failed integrity checks")
        source_sha = file_sha256(source)
        jobs = [dict(row) for row in db.execute("SELECT project,job_id,original_commit,metadata_conflict FROM jobs WHERE project=? ORDER BY job_id", (project,))]
        if not jobs:
            raise ValueError("Project has no jobs in this normalized source")
        relationships = [dict(row) for row in db.execute("SELECT * FROM job_commits WHERE project=? ORDER BY job_id,commit_sha,source", (project,))]
        groups = [dict(row) for row in db.execute(
            "SELECT project,job_id,test_name,COUNT(*) observation_count FROM test_executions WHERE project=? "
            "GROUP BY project,job_id,test_name ORDER BY job_id,test_name", (project,))]
        git = GitArchive(repo)
        shas = sorted({row["original_commit"] for row in jobs if row["original_commit"] and SHA.fullmatch(row["original_commit"])})
        objects = git.objects(shas)
        available = [sha for sha in shas if objects[sha]["status"] == "available" and objects[sha]["kind"] == "commit"]
        trees = {}
        with ThreadPoolExecutor(max_workers=4) as workers:
            for number, (sha, tree) in enumerate(zip(available, workers.map(git.tree, available)), 1):
                trees[sha] = tree
                if number % 25 == 0:
                    print(f"Read {number}/{len(available)} original commit trees", file=sys.stderr, flush=True)
        wanted = {item["blob_sha"] for tree in trees.values() for item in tree
                  if item["kind"] == "blob" and item["mode"] in ("100644", "100755")
                  and (item["path"] == "pom.xml" or (item["path"].startswith("src/test/java/") and item["path"].endswith(".java")))}
        blobs = git.objects(sorted(wanted))
        parsed = {sha: parse_java_source(blob["content"]) for sha, blob in blobs.items() if blob["status"] == "available" and blob["kind"] == "blob"}
        snapshots, by_commit = [], {}
        for sha in shas:
            obj = objects[sha]
            snapshot = {"commit_sha": sha, "association_role": "original_commit", "status": obj["status"]}
            if obj["status"] == "available" and obj["kind"] != "commit":
                snapshot["status"] = "not_commit"
            if sha in trees:
                tree = trees[sha]
                first_line = obj["content"].split(b"\n", 1)[0].decode("ascii")
                if not re.fullmatch(r"tree [0-9a-f]{40}", first_line):
                    raise ValueError("Commit has no expected tree object reference")
                declarations, files = [], []
                for item in tree:
                    if not item["path"].startswith("src/test/java/") or not item["path"].endswith(".java"):
                        continue
                    proof = dict(item)
                    if item["kind"] != "blob" or item["mode"] not in ("100644", "100755"):
                        proof.update(issues=["non_regular_source_entry"], types=[])
                    elif blobs[item["blob_sha"]]["status"] != "available":
                        proof.update(issues=["source_object_unavailable_or_too_large"], types=[])
                    else:
                        proof.update(parsed[item["blob_sha"]])
                        proof["sha256"] = hashlib.sha256(blobs[item["blob_sha"]]["content"]).hexdigest()
                    for declaration in proof["types"]:
                        if declaration["kind"] == "class":
                            declarations.append({**declaration, "path": item["path"], "blob_sha": item["blob_sha"], "sha256": proof["sha256"]})
                    files.append(proof)
                pom_entry = next((item for item in tree if item["path"] == "pom.xml" and item["mode"] in ("100644", "100755")), None)
                pom = blobs[pom_entry["blob_sha"]].get("content") if pom_entry else None
                snapshot.update(tree_sha=first_line[5:], maven=pom_summary(pom, tree), source_files=files,
                                root_pom_blob_sha=pom_entry["blob_sha"] if pom_entry else None,
                                source_file_count=len(files), incomplete_source_analysis=any(proof["issues"] for proof in files))
                by_commit[sha] = defaultdict(list)
                for declaration in declarations:
                    by_commit[sha][declaration["qualified_name"]].append(declaration)
            snapshots.append(snapshot)
        job_map = {row["job_id"]: row for row in jobs}
        snapshot_map = {snapshot["commit_sha"]: snapshot for snapshot in snapshots}
        checks = []
        for group in groups:
            job = job_map[group["job_id"]]
            sha, name = job["original_commit"], group["test_name"]
            check = {**group, "commit_sha": sha, "association_role": "original_commit", "matches": []}
            if job["metadata_conflict"]:
                status = "metadata_conflict"
            elif not sha:
                status = "missing_original_commit"
            elif not SHA.fullmatch(sha):
                status = "invalid_original_commit"
            elif sha not in by_commit:
                status = "original_object_missing" if objects[sha]["status"] == "missing" else "original_object_unusable"
            elif not NAME.fullmatch(name) or "$" in name:
                status = "unqualified_or_unsupported_name"
            else:
                check["matches"] = by_commit[sha].get(name, [])
                check["source_inventory_complete"] = not snapshot_map[sha]["incomplete_source_analysis"]
                status = ("source_match" if len(check["matches"]) == 1 else
                          "ambiguous_source_match" if len(check["matches"]) > 1 else "no_source_match")
                if not check["source_inventory_complete"]:
                    if status == "source_match":
                        status = "source_match_partial_inventory"
                    elif status == "no_source_match":
                        status = "source_analysis_incomplete"
            check["status"] = status
            checks.append(check)
        by_status = Counter(check["status"] for check in checks)
        observations = Counter()
        for check in checks:
            observations[check["status"]] += check["observation_count"]
        totals = {"observations": sum(check["observation_count"] for check in checks), "class_groups": len(checks),
                  "jobs": len(jobs), "original_commits": len(shas), "available_original_commits": len(available),
                  "source_matches": by_status["source_match"], "groups_by_status": dict(sorted(by_status.items())),
                  "observations_by_status": dict(sorted(observations.items())),
                  "maven_shapes": dict(Counter(snapshot["maven"]["shape"] for snapshot in snapshots if "maven" in snapshot))}
        report = {"schema_version": 1, "policy_version": "java-static-original-v1", "project": project,
                  "capture_completed_at": datetime.now(timezone.utc).isoformat(),
                  "source": {"database": str(source), "sha256": source_sha}, "repository": str(git.repository),
                  "totals": totals, "checks": checks, "jobs": jobs, "commit_relationships": relationships,
                  "snapshots": snapshots, "training_enabled": False, "limits": LIMITS}
    return report


def write_reports(report: dict, output_dir: Path, source: Path, repository: Path, details_path: Path | None = None) -> None:
    output_dir = Path(output_dir).resolve()
    raw = (ROOT / "data/raw").resolve()
    repository = Path(repository).resolve()
    if output_dir == raw or raw in output_dir.parents or output_dir == repository or repository in output_dir.parents:
        raise ValueError("Audit reports must stay outside raw data and the Git archive")
    json_path = output_dir / "identities.json"
    details_path = (Path(details_path) if details_path else ROOT / f"data/processed/test-identities-{report['capture_completed_at'][:10]}.json").resolve()
    if (details_path == raw or raw in details_path.parents or details_path == repository or repository in details_path.parents
            or details_path in (Path(source).resolve(), json_path, output_dir / "identities.md")):
        raise ValueError("Detailed evidence must stay separate from sources and summary reports")
    if json_path == Path(source).resolve() or output_dir / "identities.md" == Path(source).resolve():
        raise ValueError("Audit reports must not replace the source database")
    output_dir.mkdir(parents=True, exist_ok=True)
    details_path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(prefix="identities-", suffix=".tmp", dir=details_path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        temporary.replace(details_path)
    finally:
        temporary.unlink(missing_ok=True)
    summary = {key: value for key, value in report.items() if key not in ("checks", "jobs", "commit_relationships", "snapshots")}
    summary["details"] = {"path": str(details_path), "sha256": hashlib.sha256(content).hexdigest(),
                          "bytes": len(content), "relationship_rows": len(report["commit_relationships"])}
    summary_bytes = (json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    json_path.write_bytes(summary_bytes)
    totals = report["totals"]
    lines = [f"# Correspondances statiques des classes — {report['project']}", "", f"Capture UTC : `{report['capture_completed_at']}`.", "",
             f"{totals['class_groups']} groupes et {totals['observations']} observations conservés ; "
             f"{totals['available_original_commits']}/{totals['original_commits']} commits d'origine lisibles localement.", "",
             "**Une correspondance de source ne certifie pas la classe exécutée par CI. Aucun label précédent n'est modifié.**", "",
             "| Statut | Groupes | Observations |", "|---|---:|---:|"]
    for status, number in totals["groups_by_status"].items():
        lines.append(f"| {status} | {number} | {totals['observations_by_status'][status]} |")
    lines += ["", "## Méthode", "",
              "Le nom rapporté est comparé au package et à une déclaration de classe de premier niveau, après masquage des commentaires et chaînes. "
              "Le chemin seul et l'import d'une classe ne suffisent pas. Aucune annotation @Test locale n'est exigée, car les tests peuvent être hérités.", "",
              "Seul le commit au rôle original_commit est inspecté. Tous les commits inclus restent dans les relations avec leur source ; "
              "aucun ne remplace un original absent et le HEAD archivé n'est pas utilisé comme solution de repli.", "",
              "## POM aux commits inspectés", "", "| Forme statique | Commits |", "|---|---:|"]
    lines += [f"| {shape} | {number} |" for shape, number in totals["maven_shapes"].items()]
    lines += ["", "Cette forme ne résout ni les parents ni les profils/plugins du POM effectif et ne démontre pas un build reproductible.", "",
              "## Noms courts", "", "| Job | Nom | Statut | Commit original |", "|---|---|---|---|"]
    lines += [f"| {check['job_id']} | {check['test_name']} | {check['status']} | {check['commit_sha'] or 'absent'} |"
              for check in report["checks"] if "." not in check["test_name"]]
    lines += ["", "## Traçabilité et limites", "", f"Source normalisée SHA-256 : `{report['source']['sha256']}`.", "",
              f"Résumé JSON SHA-256 : `{hashlib.sha256(summary_bytes).hexdigest()}`.", "",
              f"Preuves détaillées locales : `{details_path}` ; SHA-256 `{hashlib.sha256(content).hexdigest()}`.", "",
              "[identities.json](identities.json) fournit les compteurs et référence le fichier de preuves exclu de Git. Celui-ci conserve chaque contrôle, les groupes et comptages, les rôles des commits, "
              "les chemins et identifiants des blobs Git, leurs SHA-256, les déclarations, leurs lignes et les limites d'analyse.", ""]
    lines += [f"- {limit}" for limit in report["limits"]]
    (output_dir / "identities.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/processed/test-executions.sqlite")
    parser.add_argument("--repository", type=Path, default=ROOT / "data/raw/rtptorrent/MSR2/repo" / PILOT)
    parser.add_argument("--project", default=PILOT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs/data-identities/2026-10-26")
    parser.add_argument("--details", type=Path, help="Full evidence JSON; defaults to data/processed/test-identities-<capture-date>.json")
    args = parser.parse_args()
    report = audit_identities(args.source, args.repository, args.project)
    write_reports(report, args.output_dir, args.source, args.repository, args.details)
    print(json.dumps(report["totals"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
