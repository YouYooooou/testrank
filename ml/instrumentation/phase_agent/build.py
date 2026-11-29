"""Compile a local Java-8 agent with the supplied, already cached ASM JAR."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def _sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _sources() -> dict[str, str]:
    paths = [HERE / "build.py", HERE / "__init__.py", HERE / "MANIFEST.MF", *sorted((HERE / "src").rglob("*.java"))]
    return {path.relative_to(HERE).as_posix(): _sha(path) for path in paths}


def _entry(destination: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    destination.writestr(info, data)


def build_phase_agent(output: Path, java_home: Path, asm_jar: Path) -> dict:
    """Create output as a new JAR, returning its actual source/library hashes.

    No Maven, download or upstream source modification is performed. The Java
    compiler writes only into a temporary directory. Existing output is refused.
    """
    output, java_home, asm_jar = Path(output).resolve(), Path(java_home).resolve(), Path(asm_jar).resolve()
    if output.suffix.lower() != ".jar" or output.is_relative_to((ROOT / "data/raw").resolve()):
        raise ValueError("Agent output must be a .jar outside data/raw")
    if output.exists():
        raise FileExistsError(output)
    compiler = java_home / "bin" / ("javac.exe" if os.name == "nt" else "javac")
    if not compiler.is_file() or not asm_jar.is_file():
        raise ValueError("An existing JDK compiler and ASM JAR are required")
    sources = _sources()
    asm_hash = _sha(asm_jar)
    environment = os.environ.copy()
    for name in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS"):
        environment.pop(name, None)
    environment["JAVA_HOME"] = str(java_home)
    environment["PATH"] = str(java_home / "bin") + os.pathsep + environment.get("PATH", "")
    with tempfile.TemporaryDirectory(prefix="testrank-phase-build-") as temporary:
        classes = Path(temporary) / "classes"
        classes.mkdir()
        command = [str(compiler), "-J-Xmx128m", "-source", "8", "-target", "8", "-encoding", "UTF-8",
                   "-classpath", str(asm_jar), "-d", str(classes), *map(str, sorted((HERE / "src").rglob("*.java")))]
        result = subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError("Phase-agent javac failed: " + result.stderr.decode("utf-8", "replace")[:4000])
        if _sources() != sources or _sha(asm_jar) != asm_hash:
            raise ValueError("Agent inputs changed while compiling")
        output.parent.mkdir(parents=True, exist_ok=True)
        created = False
        try:
            with output.open("xb") as target:
                created = True
                with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as jar:
                    manifest = (HERE / "MANIFEST.MF").read_text(encoding="utf-8").replace("\r\n", "\n")
                    _entry(jar, "META-INF/MANIFEST.MF", (manifest.rstrip("\n") + "\n\n").replace("\n", "\r\n").encode("utf-8"))
                    for path in sorted(classes.rglob("*.class")):
                        _entry(jar, path.relative_to(classes).as_posix(), path.read_bytes())
                    with zipfile.ZipFile(asm_jar) as dependency:
                        if "org/objectweb/asm/ClassReader.class" not in dependency.namelist():
                            raise ValueError("Supplied JAR does not contain ASM core")
                        for name in sorted(dependency.namelist()):
                            if name.startswith("org/objectweb/asm/") and not name.endswith("/"):
                                _entry(jar, name, dependency.read(name))
                            elif name.upper().startswith("META-INF/") and ("LICENSE" in name.upper() or "NOTICE" in name.upper()):
                                _entry(jar, "META-INF/asm/" + name.split("/")[-1], dependency.read(name))
        except BaseException:
            if created:
                output.unlink(missing_ok=True)
            raise
    return {"schema_version": 1, "jar": str(output), "sha256": _sha(output), "source_sha256": sources,
            "asm": {"path": str(asm_jar), "sha256": asm_hash}, "java_home": str(java_home),
            "compiler": str(compiler), "kind": "local-phase-agent-build"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--asm-jar", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_phase_agent(args.output, args.java_home, args.asm_jar), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
