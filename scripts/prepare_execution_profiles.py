"""Prepare two isolated, local LittleProxy copies for dashboard executions."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = Path("C:/testrank-workspaces/2026-11-13-model/LittleProxy")
DEFAULT_WORK = Path("C:/testrank-workspaces/2026-11-19-web")
DEFAULT_CONFIG = ROOT / "data/processed/application-web/execution-profiles.json"
CLASSES = ["org.littleshoot.proxy.impl.ProxyUtilsTest", "org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest",
           "org.littleshoot.proxy.ProxyHeadersTest", "org.littleshoot.proxy.StopProxyTest"]


def git(repository, *arguments):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(repository), *arguments],
                                   encoding="utf-8", stderr=subprocess.PIPE, timeout=60).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    source, work, config = (path.resolve() for path in (args.source, args.work, args.config))
    if config.exists():
        raise ValueError(f"Configuration deja presente, conservee: {config}")
    if not source.is_dir() or work == source or work.is_relative_to(source):
        raise ValueError("La copie de travail doit etre distincte du depot source.")
    maven = shutil.which("mvn.cmd" if os.name == "nt" else "mvn")
    java_home = ROOT / "data/processed/tools/temurin8/jdk8u504-b01"
    if not maven or not (java_home / "bin/java.exe").is_file():
        raise ValueError("Maven et le JDK 8 des campagnes locales sont requis.")
    definitions = [
        ("littleproxy-local", "LittleProxy · tests ciblés", "Quatre classes et onze cas dans une copie de travail dédiée.",
         "LittleProxy", "070e6c11574ebd1b0c2edb5f87421664d8b8db18", CLASSES),
        ("littleproxy-known-failure", "LittleProxy · défaut historique", "Deux classes, huit cas et un échec déjà documenté. Ce profil vérifie la conservation des échecs.",
         "LittleProxy-known-failure", "70625387d556caf85a437fa59888f5fade14fc75", CLASSES[:2]),
    ]
    profiles = []
    work.mkdir(parents=True, exist_ok=True)
    for profile_id, label, description, directory, head, classes in definitions:
        git(source, "cat-file", "-e", head + "^{commit}")
        repository = work / directory
        if repository.exists():
            if repository.is_symlink() or repository.resolve() != repository or not (repository / ".git").is_dir():
                raise ValueError("Copie existante non reconnue; aucun fichier ne sera remplace.")
            if git(repository, "rev-parse", "HEAD") != head or git(repository, "status", "--porcelain=v1", "--untracked-files=no"):
                raise ValueError("La copie existante a change; conserver son travail et utiliser un autre dossier.")
        else:
            subprocess.run(["git", "clone", "--quiet", "--no-checkout", "--local", "--", str(source), str(repository)],
                           check=True, timeout=120)
            git(repository, "config", "core.autocrlf", "false")
            git(repository, "checkout", "--quiet", "--detach", head)
        if git(repository, "rev-parse", "--show-toplevel").replace("\\", "/").lower() != repository.as_posix().lower():
            raise ValueError("Racine de depot inattendue")
        git(repository, "rev-parse", "HEAD^1")
        profiles.append({"id": profile_id, "label": label, "description": description,
                         "project": "adamfisk@LittleProxy", "repository": str(repository), "javaHome": str(java_home),
                         "maven": str(Path(maven).resolve()), "classes": classes, "offline": True})
    config.parent.mkdir(parents=True, exist_ok=True)
    with config.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"schemaVersion": 1, "profiles": profiles}, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"preparedAt": datetime.now(timezone.utc).isoformat(), "config": str(config),
                      "repositories": [profile["repository"] for profile in profiles],
                      "profileIds": [profile["id"] for profile in profiles]}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Preparation des profils impossible: {error}")
