"""Versioned workspace archives. Restore only while the desktop server is stopped."""
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

DATABASES = ("main.db", "memory.db", "conversations.db")
FILES = {".sync_state.json", "model.txt", "browser.json"}
MAX_SIZE = 2 * 1024**3


def allowed(name):
    parts = name.split("/")
    if any(not part or part in (".", "..") or part.endswith((" ", "."))
           or ":" in part or chr(92) in part for part in parts):
        return False
    return name in FILES or name in DATABASES or (
        len(parts) >= 2 and parts[0] in ("brain", "context") and name.endswith(".md")
    ) or (len(parts) == 2 and parts[0] == "logs" and name.endswith(".jsonl"))


def validate_database(file):
    with closing(sqlite3.connect(file)) as conn:
        if conn.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Damaged database")
        if file.name == "main.db":
            if conn.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise ValueError("Backup requires a newer app")
            conn.execute("SELECT id FROM task LIMIT 1")
            if conn.execute('SELECT count(*) FROM "provider-api-key"').fetchone()[0]:
                raise ValueError("Unexpected legacy credentials")


def export(root, destination, browser):
    with tempfile.TemporaryDirectory() as temp, ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.writestr("format.json", json.dumps({"version": 1}))
        archive.writestr("browser.json", json.dumps(browser))
        for name in DATABASES:
            path = root / name
            if not path.exists() or path.resolve() != path:
                continue
            copy = Path(temp) / name
            with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
                if name == "main.db":
                    dst.execute("PRAGMA secure_delete=ON")
                    dst.execute('DELETE FROM "provider-api-key"')
                    dst.commit()
                    dst.execute("VACUUM")
            validate_database(copy)
            archive.write(copy, name)
        for folder in ("brain", "context", "logs", ".sync_state.json", "model.txt"):
            base = root / folder
            for file in base.rglob("*") if base.is_dir() else [base]:
                name = file.relative_to(root).as_posix()
                if allowed(name) and file.resolve() == file and file.is_file():
                    archive.write(file, name)
        if sum(entry.file_size for entry in archive.infolist()) > MAX_SIZE:
            raise ValueError("Workspace exceeds 2 GiB")


def portable_cursor(raw):
    # Restored files have new device/inode IDs. Preserve the verified byte
    # boundary and line count, then bind to the new file on its first read.
    value = json.loads(raw)
    value.pop("identity", None)
    return json.dumps(value)


def restore(root, source):
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        stage = Path(temp) / "workspace"
        stage.mkdir()
        with ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > 50000 or sum(e.file_size for e in entries) > MAX_SIZE:
                raise ValueError("Archive too large")
            if json.loads(archive.read("format.json")) != {"version": 1}:
                raise ValueError("Unsupported backup")
            for entry in entries:
                if entry.filename == "format.json":
                    continue
                if not allowed(entry.filename):
                    raise ValueError("Unexpected archive entry")
                output = stage / entry.filename
                if not output.resolve().is_relative_to(stage.resolve()):
                    raise ValueError("Invalid backup path")
                output.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as src, output.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
        for name in DATABASES:
            if name == "main.db" or (stage / name).exists():
                validate_database(stage / name)
        sync = stage / ".sync_state.json"
        if sync.exists() and sync.stat().st_size:
            sync.write_text(portable_cursor(sync.read_text(encoding="utf-8")), encoding="utf-8")
        if (stage / "memory.db").exists():
            with closing(sqlite3.connect(stage / "memory.db")) as con, con:
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='progress'").fetchone():
                    for key, raw in con.execute("SELECT id,cursor FROM progress").fetchall():
                        con.execute("UPDATE progress SET cursor=? WHERE id=?", (portable_cursor(raw),key))
        browser = json.loads((stage / "browser.json").read_text("utf-8"))
        if not isinstance(browser, dict) or not all(isinstance(v, str) for v in browser.values()):
            raise ValueError("Invalid preferences")
        old = root.with_name(root.name + "-before-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        if root.exists():
            root.rename(old)
        try:
            stage.rename(root)
        except Exception:
            if old.exists():
                old.rename(root)
            raise
        return old
