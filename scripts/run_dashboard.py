"""Run the local Spring Boot dashboard and its pinned Python ranking service."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.scripts.run_maven_capture import _spawn, _terminate_tree
from ml.scripts.target_snapshot import file_sha256

DEFAULT_REGISTRY = "data/processed/expansion/2026-11-13-model/prospective-snapshot-model-2026-11-13.sqlite"
MODEL = "data/processed/models/2026-11-13/logistic.json"
MODEL_SHA = "7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df"
JAR = "backend/target/testrank-backend-0.1.0-SNAPSHOT.jar"


def _utc():
    return datetime.now(timezone.utc).isoformat()


def require_free_ports(*ports):
    if len(set(ports)) != len(ports) or any(not 1024 <= port <= 65535 for port in ports):
        raise ValueError("Choisir deux ports differents entre 1024 et 65535.")
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as check:
            try:
                check.bind(("127.0.0.1", port))
            except OSError as error:
                raise ValueError(f"Le port {port} est deja utilise. Choisir un autre port; aucun processus n'a ete arrete.") from error


def wait_ready(url, process, timeout=60):
    deadline = time.monotonic() + timeout
    opener = build_opener(ProxyHandler({}))
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Un service s'est arrete avant son demarrage. Consulter les journaux.")
        try:
            with opener.open(url, timeout=2) as response:
                value = json.load(response)
            if value.get("status") == "ok":
                return value
        except (OSError, ValueError, URLError):
            pass
        time.sleep(0.3)
    raise RuntimeError(f"Demarrage trop long: {url}. Consulter les journaux.")


def cancel_active_jobs(base_url, timeout=40):
    """Ask the backend to stop owned Maven jobs before stopping its process."""
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + timeout
    requested = set()
    while True:
        try:
            with opener.open(base_url + "/api/jobs", timeout=3) as response:
                jobs = json.load(response)
        except HTTPError as error:
            if error.code == 404:
                return {"supported": False, "confirmed": True, "requested": []}
            return {"confirmed": False, "requested": sorted(requested), "error": str(error)}
        except (OSError, ValueError) as error:
            return {"confirmed": False, "requested": sorted(requested), "error": str(error)}
        if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
            return {"confirmed": False, "requested": sorted(requested), "error": "Invalid jobs response"}
        active = [job for job in jobs if job.get("status") in ("queued", "running", "cancelling")]
        if not active:
            return {"confirmed": True, "requested": sorted(requested)}
        for job in active:
            job_id = job.get("id", "")
            if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", job_id):
                return {"confirmed": False, "requested": sorted(requested), "error": "Invalid job identifier"}
            if job_id not in requested and job.get("status") != "cancelling":
                request = Request(base_url + "/api/jobs/" + job_id + "/cancel", data=b"{}",
                                  method="POST", headers={"Content-Type": "application/json"})
                try:
                    with opener.open(request, timeout=3):
                        pass
                    requested.add(job_id)
                except (OSError, ValueError) as error:
                    return {"confirmed": False, "requested": sorted(requested), "error": str(error)}
        if time.monotonic() >= deadline:
            return {"confirmed": False, "requested": sorted(requested), "error": "Cancellation deadline exceeded"}
        time.sleep(0.3)


def build_application(home, environment, maven):
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    mvn = shutil.which(maven) or (str(Path(maven).resolve()) if Path(maven).is_file() else None)
    if not npm or not mvn:
        raise ValueError("Node.js/npm et Maven doivent etre installes pour construire l'application.")
    dashboard = home / "dashboard"
    commands = [([npm, "ci" if (dashboard / "package-lock.json").is_file() else "install", "--no-fund", "--no-audit"], dashboard),
                ([npm, "run", "build"], dashboard),
                ([mvn, "--batch-mode", "--no-transfer-progress", "package"], home / "backend")]
    for command, directory in commands:
        print("[TestRank] Construction: " + " ".join(command), flush=True)
        subprocess.run(command, cwd=directory, env=environment, check=True, stdin=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=ROOT)
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--ranking-port", type=int, default=8765)
    parser.add_argument("--maven", default="mvn.cmd" if os.name == "nt" else "mvn")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    owned = []
    streams = []
    state = None
    try:
        home, java_home = args.home.resolve(), args.java_home.resolve()
        java = java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
        if not java.is_file():
            raise ValueError("Le dossier Java doit contenir bin/java. Utiliser un JDK 17 ou compatible.")
        registry = (args.registry or home / DEFAULT_REGISTRY).resolve()
        if not registry.is_file():
            raise ValueError(f"Registre absent: {registry}. Aucune base vide ne sera creee.")
        model = home / MODEL
        if file_sha256(model) != MODEL_SHA:
            raise ValueError("L'empreinte du modele pilote ne correspond pas au modele attendu.")
        require_free_ports(args.port, args.ranking_port)
        environment = os.environ.copy()
        environment.update(JAVA_HOME=str(java_home), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                           TESTRANK_HOME=str(home), TESTRANK_REGISTRY=str(registry),
                           TESTRANK_EXECUTION_PYTHON=sys.executable,
                           TESTRANK_RANKING_URL=f"http://127.0.0.1:{args.ranking_port}")
        environment["PATH"] = str(java_home / "bin") + os.pathsep + environment.get("PATH", "")
        if args.build:
            build_application(home, environment, args.maven)
        jar = home / JAR
        if not jar.is_file() or not (home / "dashboard/dist/index.html").is_file():
            raise ValueError("Application non construite. Relancer scripts/start-app.ps1 avec -Build.")
        # Windows' short TEMP alias breaks Java 17/21 Unix-domain selector
        # pipes on this host. A canonical directory also works on other hosts.
        java_temp = home / "backend/target/jvm-tmp"
        java_temp.mkdir(parents=True, exist_ok=True)
        logs = home / "data/processed/app-runtime" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        logs.mkdir(parents=True, exist_ok=False)
        state = {"startedAt": _utc(), "registry": str(registry), "snapshotSha256": file_sha256(registry),
                 "modelSha256": MODEL_SHA, "url": f"http://127.0.0.1:{args.port}", "processes": [], "stoppedAt": None,
                 "stopRequestFile": str(logs / "stop.request")}
        commands = [
            ("ranking", [sys.executable, "-B", "-m", "ml.ranking_service", "--model", str(model),
                         "--model-sha256", MODEL_SHA, "--snapshot", str(registry),
                         "--snapshot-sha256", state["snapshotSha256"], "--port", str(args.ranking_port)],
             f"http://127.0.0.1:{args.ranking_port}/health"),
            ("backend", [str(java), "-Xmx512m", f"-Djdk.net.unixdomain.tmpdir={java_temp.as_posix()}", "-jar", str(jar),
                         "--server.address=127.0.0.1", f"--server.port={args.port}",
                         f"--testrank.home={home.as_posix()}", f"--testrank.registry={registry}",
                         f"--testrank.execution.python={sys.executable}",
                         f"--testrank.ranking-url=http://127.0.0.1:{args.ranking_port}"],
             f"http://127.0.0.1:{args.port}/api/health"),
        ]
        for name, command, health in commands:
            log = (logs / (name + ".log")).open("xb")
            streams.append(log)
            process = _spawn(command, home, environment, log)
            owned.append(process)
            state["processes"].append({"name": name, "pid": process.pid, "log": str(logs / (name + ".log"))})
            print(f"[TestRank] Demarrage {name}, PID {process.pid}, journal {logs / (name + '.log')}", flush=True)
            wait_ready(health, process)
        state["readyAt"] = _utc()
        print(f"[TestRank] Application prete: {state['url']}", flush=True)
        print("[TestRank] Ctrl+C pour arreter les deux services. Registre ouvert en lecture seule.", flush=True)
        with (logs / "session.json").open("x", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
        if not args.no_browser:
            webbrowser.open(state["url"])
        while True:
            if (logs / "stop.request").exists():
                print("[TestRank] Demande d'arret recue.", flush=True)
                return 0
            if any(process.poll() is not None for process in owned):
                raise RuntimeError("Un service s'est arrete. Consulter les journaux et relancer l'application.")
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[TestRank] Arret de l'application.", flush=True)
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"[TestRank] {error}", file=sys.stderr, flush=True)
        return 1
    finally:
        terminations = []
        if state is not None and len(owned) > 1 and owned[1].poll() is None:
            state["jobCancellation"] = cancel_active_jobs(state["url"])
            if not state["jobCancellation"].get("confirmed"):
                print("[TestRank] Arret des executions non confirme; les journaux conservent les details.",
                      file=sys.stderr, flush=True)
        for process in reversed(owned):
            if process.poll() is None:
                try:
                    terminations.append(_terminate_tree(process))
                except Exception as error:
                    terminations.append({"pid": process.pid, "tree_stop_confirmed": False, "error": str(error)[:2000]})
                    print(f"[TestRank] Arret non confirme pour le PID {process.pid}: {error}", file=sys.stderr, flush=True)
        for stream in streams:
            stream.close()
        if state is not None:
            state.update(stoppedAt=_utc(), terminations=terminations)
            # Exclusive completion evidence preserves the initial ready receipt.
            with (logs / "stopped.json").open("x", encoding="utf-8") as stream:
                json.dump(state, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    raise SystemExit(main())
