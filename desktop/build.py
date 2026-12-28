"""Assemble a relocatable runtime on the target OS after the Vite build."""
import hashlib
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".package"
APP = WORK / "SYFU"
WIN = sys.platform == "win32"
PY = APP / ("runtime/python.exe" if WIN else "runtime/bin/python3.14")
SKIP = ["chromadb", "ipykernel", "langchain-chroma", "langchain-community",
        "langchain-experimental", "langchain-groq", "langchain-nvidia-ai-endpoints",
        "langchain-ollama", "langchain-openai", "langchain-unstructured",
        "langgraph-api", "langgraph-cli", "searxng-wrapper", "trafilatura"]


def run(*args):
    subprocess.run(args, cwd=ROOT / "backend", check=True)


def runtime():
    if PY.exists() and (APP / "vendor").is_dir():
        raise SystemExit("Use --refresh only for source changes, or build in a fresh workspace.")
    WORK.mkdir(exist_ok=True)
    run("uv", "python", "install", "3.14", "--install-dir", WORK / "python", "--no-bin")
    source = next((WORK / "python").glob("cpython-3.14.*-*"))
    shutil.copytree(source, APP / "runtime", ignore=shutil.ignore_patterns("__pycache__"))
    deps = WORK / "requirements.txt"
    run("uv", "export", "--quiet", "--locked", "--no-dev", "--no-emit-project", "--no-emit-package",
        "background", "--no-header", "--no-annotate", "-o", deps,
        *(arg for name in SKIP for arg in ("--prune", name)))
    run("uv", "pip", "install", "--python", PY, "--target", APP / "vendor",
        "--require-hashes", "--no-deps", "--link-mode", "copy", "-r", deps)


def assemble():
    for name in ("backend", "background"):
        source = ROOT / name / "src" / ("syfu" if name == "backend" else name)
        for path in source.rglob("*.py"):
            dest = APP / "src" / path.relative_to(source.parent)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    if (APP / "web").is_dir():
        if (APP / "web").resolve() != ROOT / ".package/SYFU/web":
            raise RuntimeError("Unexpected staging path")
        shutil.rmtree(APP / "web")
    shutil.copytree(ROOT / "frontend/dist", APP / "web", dirs_exist_ok=True)
    index = APP / "web/index.html"
    index.write_text(index.read_text("utf-8").replace("<html ", "<html data-desktop "), "utf-8")
    for filename in ("launch.py", "install.py", "README.md"):
        shutil.copyfile(ROOT / "desktop" / filename, APP / filename)
    for command, script in (("SYFU", "launch.py"), ("Install", "install.py"),
                            ("Restore", "launch.py --restore")):
        if WIN:
            (APP / (command+".cmd")).write_text(
                '@echo off\ncd /d "%~dp0"\n"runtime\\python.exe" -I -B '+script+' %*\nif errorlevel 1 pause\n')
        else:
            wrapper = APP / (command+".command")
            wrapper.write_text('#!/bin/sh\ncd "$(dirname "$0")" || exit 1\nexec ./runtime/bin/python3.14 -I -B '+script+' "$@"\n')
            wrapper.chmod(0o755)


def release():
    output = ROOT / "release"
    output.mkdir(exist_ok=True)
    stem = output / f"SYFU-{platform.system()}-{platform.machine()}"
    archive = Path(shutil.make_archive(str(stem), "zip" if WIN else "gztar", WORK, "SYFU"))
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    Path(str(archive)+".sha256").write_text(f"{digest}  {archive.name}\n")
    print(archive)


if __name__ == "__main__":
    if "--refresh" not in sys.argv:
        runtime()
    if "--runtime-only" not in sys.argv:
        assemble()
        if "--stage" not in sys.argv:
            release()
