"""Inspect profile management, optionally exercising one uniquely owned profile."""

from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import URLError
from urllib.parse import quote
from uuid import uuid4

from dashboard_smoke import Client, MODEL, REGISTRY, ROOT, SPLIT, need, sha


CONFIG = ROOT / "data/processed/application-web/execution-profiles.json"
BASELINE = ROOT / "data/processed/application-web/2026-11-19/profiles/baseline.json"
REPOSITORY = Path("C:/testrank-workspaces/2026-11-19-web/LittleProxy")
ORIGINAL_IDS = {"littleproxy-local", "littleproxy-known-failure"}
INPUT_FIELDS = ("id", "label", "description", "project", "repository", "javaHome", "maven", "classes", "offline")
CONFIGURATION_API = "/api/execution-profile-configuration"
PROFILES_API = "/api/execution-profiles"
MAX_FILES = 10_000


def read(path):
    need(path.is_file() and path.stat().st_size <= 8 * 1024 * 1024, f"Missing or oversized evidence: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def inventory(directory):
    files = {}
    if not directory.exists():
        return files
    need(not directory.is_symlink(), "Evidence directory is linked")
    for current, folders, names in os.walk(directory, followlinks=False):
        for name in folders + names:
            path = Path(current) / name
            need(not path.is_symlink() and not (getattr(path.lstat(), "st_file_attributes", 0) & 0x400),
                 "Linked entry in protected evidence")
        for name in names:
            path = Path(current) / name
            need(path.is_file(), "Non-regular protected evidence")
            files[str(path.resolve())] = sha(path)
            need(len(files) <= MAX_FILES, "Protected evidence inventory exceeds the file limit")
    return files


def git_state(repository):
    repository = repository.resolve(strict=True)
    def git(*arguments):
        return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", "-C", str(repository), *arguments],
                                       stdin=subprocess.DEVNULL, timeout=30)
    source = {}
    for relative in git("ls-files", "-z").decode("utf-8").split("\0"):
        if relative:
            path = repository / relative
            need(path.resolve().is_relative_to(repository) and path.is_file() and not path.is_symlink(),
                 "Tracked source must be a regular file inside its dedicated copy")
            source[relative] = sha(path)
    return {"head": git("rev-parse", "HEAD").decode("ascii").strip(),
            "status": git("status", "--porcelain=v1", "--untracked-files=normal").decode("utf-8"),
            "trackedFileCount": len(source), "trackedSourcesSha256": digest(source)}


def profile_input(profile):
    need(isinstance(profile, dict) and all(key in profile for key in INPUT_FIELDS), "Managed profile omitted input fields")
    result = {key: profile[key] for key in INPUT_FIELDS}
    for key in ("repository", "javaHome", "maven"):
        need(isinstance(result[key], str) and Path(result[key]).is_absolute(), "Managed path is not absolute")
        result[key] = str(Path(result[key]).resolve())
    need(isinstance(result["classes"], list) and type(result["offline"]) is bool, "Invalid profile classes or offline value")
    return result


def profile_map(profiles):
    need(isinstance(profiles, list), "Configuration profiles must be an array")
    result = {profile["id"]: profile_input(profile) for profile in profiles}
    need(len(result) == len(profiles), "Duplicate managed profile identifier")
    return result


class Verification:
    def __init__(self, args):
        self.args = args
        self.client = Client(args.base_url)
        self.config = args.configuration.resolve(strict=True)
        self.backups = self.config.parent / "backups"
        self.report = {"verified": False, "exercise": args.exercise, "checks": [], "demoProfileId": None,
                       "startedAt": datetime.now(timezone.utc).isoformat()}

    def checked(self, name):
        self.report["checks"].append(name)

    def configuration(self):
        document = self.client.request(CONFIGURATION_API)
        need(isinstance(document, dict) and isinstance(document.get("revision"), (str, int))
             and not isinstance(document["revision"], bool) and document["revision"] != "", "Configuration revision is missing")
        need(document["revision"] == sha(self.config), "API revision differs from the configuration byte SHA-256")
        profile_map(document["profiles"])
        return document

    def originals_preserved(self, document):
        actual = profile_map(document["profiles"])
        need(all(actual.get(identifier) == profile for identifier, profile in self.initial.items()),
             "An existing profile changed during verification")

    def unchanged_request(self, path, method, body, expected):
        before = sha(self.config)
        backups = inventory(self.backups)
        response = self.client.request(path, method=method, document=body, expected=expected)
        need(sha(self.config) == before and inventory(self.backups) == backups,
             "Rejected or validation-only request wrote configuration or backups")
        self.originals_preserved(self.configuration())
        return response

    def mutation(self, path, method, body, expected):
        before = sha(self.config)
        previous_backups = inventory(self.backups)
        response = self.client.request(path, method=method, document=body, expected=expected)
        current_backups = inventory(self.backups)
        need(all(current_backups.get(path) == value for path, value in previous_backups.items()), "An existing configuration backup changed")
        created = {path: value for path, value in current_backups.items() if path not in previous_backups}
        need(any(value == before for value in created.values()), "Successful mutation did not preserve the exact previous configuration bytes")
        current = self.configuration()
        need(current["revision"] == response["revision"] and current["revision"] != body["revision"],
             "Successful mutation did not advance its revision")
        self.originals_preserved(current)
        self.report.setdefault("mutations", []).append({"method": method, "path": path,
            "previousConfigurationSha256": before, "configurationSha256": sha(self.config),
            "revision": current["revision"], "newBackups": created})
        return response, current

    def exercise(self, initial):
        identifier = "profile-smoke-" + uuid4().hex
        self.report["demoProfileId"] = identifier
        profile = self.initial["littleproxy-local"].copy()
        profile.update(id=identifier, label="Vérification du profil " + identifier[-8:],
                       description="Profil temporaire détenu par verify_profile_management.py.",
                       repository=str(REPOSITORY.resolve(strict=True)))
        need(Path(profile["repository"]) == REPOSITORY.resolve(), "Demo must use the dedicated LittleProxy copy")
        route = PROFILES_API + "/" + quote(identifier, safe="")
        try:
            validation = self.unchanged_request(PROFILES_API + "/validate", "POST", profile, 200)
            need(validation.get("valid") is True and profile_input(validation["profile"]) == profile,
                 "Dedicated demo profile did not validate faithfully")
            checks = validation.get("checks")
            need(isinstance(checks, list) and checks and all(row.get("status") in ("ok", "warning")
                 and all(key in row for key in ("key", "label", "message")) for row in checks), "Invalid successful validation checks")
            need(datetime.fromisoformat(validation["checkedAt"].replace("Z", "+00:00")).tzinfo is not None,
                 "Validation timestamp is not timezone-aware")
            self.report["validationChecks"] = checks
            self.checked("valid_profile_validation_is_read_only")
            invalid = {**profile, "classes": ["invalid class#method"]}
            invalid_validation = self.unchanged_request(PROFILES_API + "/validate", "POST", invalid, 200)
            need(invalid_validation.get("valid") is False
                 and any(row.get("status") == "error" for row in invalid_validation["checks"]),
                 "Invalid class selector did not produce a validation error")
            self.unchanged_request(PROFILES_API, "POST", {"revision": initial["revision"], "profile": invalid}, 422)
            self.checked("invalid_profile_rejected_without_writes")
            created, current = self.mutation(PROFILES_API, "POST", {"revision": initial["revision"], "profile": profile}, 201)
            need(profile_input(created["profile"]) == profile and profile_map(current["profiles"]).get(identifier) == profile,
                 "Created profile differs from the submitted demo")
            self.checked("unique_demo_profile_created_with_backup")
            edited = {**profile, "label": profile["label"] + " modifié", "description": "Profil temporaire mis à jour par son vérificateur."}
            self.unchanged_request(route, "PUT", {"revision": initial["revision"], "profile": edited}, 409)
            self.unchanged_request(PROFILES_API, "POST", {"revision": current["revision"], "profile": profile}, 409)
            self.checked("stale_revision_and_duplicate_id_conflicts_preserve_configuration")
            updated, latest = self.mutation(route, "PUT", {"revision": current["revision"], "profile": edited}, 200)
            need(profile_input(updated["profile"]) == edited and profile_map(latest["profiles"]).get(identifier) == edited,
                 "Updated profile differs from the owned edit")
            self.unchanged_request(route, "PUT", {"revision": latest["revision"], "profile": invalid}, 422)
            self.unchanged_request(route, "DELETE", {"revision": current["revision"]}, 409)
            self.checked("owned_demo_update_and_rejected_edits_verified")
        finally:
            current = self.configuration()
            if identifier in profile_map(current["profiles"]):
                try:
                    _, after_delete = self.mutation(route, "DELETE", {"revision": current["revision"]}, 200)
                    need(identifier not in profile_map(after_delete["profiles"]), "Owned demo remains after deletion")
                    self.report["cleanup"] = {"profileId": identifier, "deleted": True}
                    self.checked("owned_demo_deleted_with_fresh_revision_and_backup")
                except Exception as error:
                    self.report["cleanup"] = {"profileId": identifier, "deleted": False, "error": str(error)}
                    raise
            else:
                self.report["cleanup"] = {"profileId": identifier, "deleted": False, "alreadyAbsent": True}

    def run(self):
        baseline = read(BASELINE)
        expected_originals = profile_map(baseline["originalProfiles"])
        need(set(expected_originals) == ORIGINAL_IDS, "Baseline does not identify the two original profiles")
        sources = {str(path): sha(path) for path in (REGISTRY, MODEL, SPLIT)}
        need(all(sources[str(ROOT / relative)] == value for relative, value in baseline["historicalSources"].items()),
             "Historical inputs differ from the original milestone")
        protected = {}
        for directory in (ROOT / "data/processed/application-web/2026-11-19", ROOT / "data/processed/web-jobs", ROOT / "data/processed/web-runs"):
            protected.update(inventory(directory))
        repositories = {Path(profile["repository"]).resolve() for profile in expected_originals.values()}
        need(REPOSITORY.resolve(strict=True) in repositories, "Dedicated demo repository differs from the original copies")
        git_before = {str(path): git_state(path) for path in repositories}
        initial_sha = sha(self.config)
        backups_before = inventory(self.backups)
        initial = self.configuration()
        self.initial = profile_map(initial["profiles"])
        need(all(self.initial.get(identifier) == profile for identifier, profile in expected_originals.items()),
             "The original profiles differ from the preserved baseline")
        local_profiles = profile_map(read(self.config)["profiles"])
        need(local_profiles == self.initial, "Configuration API differs from its on-disk profile values")
        runnable = self.client.request(PROFILES_API)
        need({profile["id"] for profile in runnable} == set(self.initial), "Execution list differs from managed configuration")
        self.checked("configuration_and_original_profile_values_match_disk_and_baseline")
        jobs_before = self.client.request("/api/jobs")
        job_ids = {job["id"] for job in jobs_before}
        if self.args.exercise:
            need(not any(job["status"] in ("queued", "running", "cancelling") for job in jobs_before),
                 "Wait for active jobs before exercising profile management")
        try:
            if self.args.exercise:
                self.exercise(initial)
            else:
                need(sha(self.config) == initial_sha and inventory(self.backups) == backups_before,
                     "Read-only inspection changed profile configuration")
                self.checked("read_only_configuration_inspection_preserved_bytes")
        finally:
            final = self.configuration()
            self.originals_preserved(final)
            need(profile_map(final["profiles"]) == self.initial, "Profile population differs after verification")
            need(all(Path(path).is_file() and sha(Path(path)) == value for path, value in protected.items()),
                 "An existing job or milestone proof changed")
            need(all(sha(Path(path)) == value for path, value in sources.items()), "A historical registry, model or split changed")
            git_after = {str(path): git_state(path) for path in repositories}
            need(git_after == git_before, "Tracked source content, Git HEAD or working-tree status changed")
            need({job["id"] for job in self.client.request("/api/jobs")} == job_ids, "Profile verification unexpectedly created a job")
            self.report.update(originalProfileIds=sorted(ORIGINAL_IDS), originalProfilesPreserved=True,
                existingProfilesPreserved=len(self.initial), historicalSources=sources,
                protectedEvidenceCount=len(protected), protectedEvidenceInventorySha256=digest(protected),
                repositories=git_after, configurationSha256Before=initial_sha, configurationSha256After=sha(self.config),
                revisionBefore=initial["revision"], revisionAfter=final["revision"], jobsUnchanged=True)
        self.checked("historical_sources_jobs_proofs_and_git_sources_preserved")
        self.report["verified"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8091")
    parser.add_argument("--configuration", type=Path, default=CONFIG)
    parser.add_argument("--exercise", action="store_true", help="Create, edit and finally delete one unique demonstration profile")
    parser.add_argument("--output", type=Path, help="New JSON evidence file under the Nov 19 profiles evidence directory")
    args = parser.parse_args()
    if args.output:
        args.output = args.output.resolve()
        need(args.output.is_relative_to(BASELINE.parent.resolve()) and not args.output.exists(), "Choose a new profiles evidence output path")
    verification = Verification(args)
    try:
        verification.run()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, URLError) as error:
        verification.report.update(verified=False, error=type(error).__name__ + ": " + str(error))
    verification.report.update(finishedAt=datetime.now(timezone.utc).isoformat(), httpRequests=verification.client.requests)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(verification.report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    print(json.dumps(verification.report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if verification.report["verified"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Profile management verification failed: {error}")
