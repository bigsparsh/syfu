"""Versioned Markdown writes shared by desktop memory and local maintenance tools."""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4


class Conflict(ValueError):
    pass


def version(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def checked(root, name, directory=False):
    root = Path(root).resolve()
    parts = name.split("/")
    if not parts or parts[0] not in ("brain", "context"):
        raise ValueError("Unknown memory folder")
    if any(not p or p in (".", "..") or p.endswith((".", " ")) or ":" in p or
           "\\" in p or any(ord(c) < 32 for c in p) for p in parts):
        raise ValueError("Invalid memory path")
    if os.name == "nt" and any(os.path.isreserved(part) for part in parts):
        raise ValueError("Reserved memory path")
    if not directory and (len(parts) < 2 or not name.endswith(".md")):
        raise ValueError("Only Markdown documents can be changed")
    if parts[0] == "context" and name not in (
        "context/long-term-context.md", "context/short-term-context.md", "context"
    ):
        raise ValueError("Unknown context document")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink() or path.is_junction() or path.resolve() != path:
            raise ValueError("Linked memory paths are not allowed")
    if path.exists() and (path.is_dir() != directory or
                          (not directory and (not path.is_file() or path.stat().st_nlink > 1))):
        raise ValueError("Invalid memory target")
    return path


def read(root, name):
    path = checked(root, name)
    return path.read_bytes().decode("utf-8") if path.exists() else None


def init_history(con):
    con.execute("""CREATE TABLE IF NOT EXISTS memory_pending(
        revision TEXT PRIMARY KEY, hashes TEXT, operation TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS memory_applied(operation TEXT PRIMARY KEY)")
    con.execute("""CREATE TABLE IF NOT EXISTS memory_revisions(
        id TEXT PRIMARY KEY, created TEXT NOT NULL, label TEXT NOT NULL,
        kind TEXT NOT NULL, previous TEXT NOT NULL, expected TEXT NOT NULL)""")


def record(con, kind, label, previous, after):
    init_history(con)
    key = str(uuid4())
    con.execute("INSERT INTO memory_revisions VALUES(?,?,?,?,?,?)",
                (key, datetime.now().isoformat(), label, kind, json.dumps(previous), version(after)))
    return key


@contextmanager
def writer(root):
    # SQLite releases this cross-process lock even if the writer is interrupted.
    lock = root / ".memory-writer.db"
    if lock.resolve() != root.resolve() / lock.name:
        raise ValueError("Invalid lock location")
    with closing(sqlite3.connect(lock, timeout=10)) as con:
        con.execute("BEGIN IMMEDIATE")
        yield


def publish(root, name, before, after):
    path = checked(root, name)
    temporary = None
    try:
        if after is not None:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temporary = Path(f.name)
                f.write(after.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
        if read(root, name) != before:
            raise Conflict("The document changed. Refresh and review it again.")
        if after is None:
            path.unlink()
        elif before is None:
            if os.name == "nt":
                os.rename(temporary, path)  # Windows rename fails if the destination exists
            else:
                os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def settle(con, revision, operation, complete):
    if complete and operation:
        con.execute("INSERT OR IGNORE INTO memory_applied VALUES(?)", (operation,))
    if not complete:
        con.execute("DELETE FROM memory_revisions WHERE id=?", (revision,))
    con.execute("DELETE FROM memory_pending WHERE revision=?", (revision,))


def recover_locked(root, store):
    with closing(sqlite3.connect(store, timeout=10)) as con, con:
        init_history(con)
        rows = con.execute("""SELECT revision,previous,hashes,operation FROM memory_pending
            JOIN memory_revisions ON id=revision""").fetchall()
        for revision, raw, hashes, operation in rows:
            previous, expected = json.loads(raw), json.loads(hashes)
            current = {name: read(root,name) for name in previous}
            if all(version(value) == expected[name] for name,value in current.items()):
                settle(con,revision,operation,True)
                continue
            # Only roll back our own writes. Never replace a subsequent manual change.
            conflict = False
            for name,value in reversed(list(current.items())):
                if value == previous[name]:
                    continue
                if version(value) != expected[name]:
                    conflict = True
                    continue
                publish(root,name,value,previous[name])
            if conflict:
                # Keep the original snapshot available for manual inspection.
                con.execute("DELETE FROM memory_pending WHERE revision=?", (revision,))
            else:
                settle(con,revision,operation,False)


def recover(root, store):
    with writer(root):
        recover_locked(root, store)


def change_files(root, store, previous, after, label, operation=None):
    if previous.keys() != after.keys() or not previous:
        raise ValueError("Invalid change set")
    if previous == after:
        return
    with writer(root):
        recover_locked(root,store)
        if operation:
            with closing(sqlite3.connect(store)) as con:
                if con.execute("SELECT 1 FROM memory_applied WHERE operation=?", (operation,)).fetchone():
                    return
        for name, old in previous.items():
            if read(root, name) != old:
                raise Conflict("The document changed. Refresh and review it again.")
            if after[name] is None and (name == "brain/index.md" or name.startswith("context/")):
                raise Conflict("Core memory files cannot be removed.")
        # Commit recovery data before the first filesystem operation.
        with closing(sqlite3.connect(store, timeout=10)) as con, con:
            revision = record(con, "markdown", label, previous, after)
            hashes = {name:version(value) for name,value in after.items()}
            con.execute("INSERT INTO memory_pending VALUES(?,?,?)", (revision,json.dumps(hashes),operation))
        done = []
        try:
            for name, new in after.items():
                if previous[name] != new:
                    publish(root, name, previous[name], new)
                    done.append(name)
        except Exception:
            for name in reversed(done):
                publish(root, name, after[name], previous[name])
            with closing(sqlite3.connect(store, timeout=10)) as con, con:
                settle(con,revision,operation,False)
            raise
        with closing(sqlite3.connect(store, timeout=10)) as con, con:
            settle(con,revision,operation,True)


def save(root, name, value, *, create=False):
    old = read(root, name)
    if create and old is not None:
        raise FileExistsError("Document already exists")
    change_files(root, root/"memory.db", {name: old}, {name: value}, name)


def reorganize(root, source, destination=None, store=None, expected=None):
    old = read(root, source)
    if old is None or (expected is not None and expected != old):
        raise Conflict("The source document changed.")
    before, after = {}, {}
    if destination:
        before[destination] = None
        after[destination] = old
    index = "brain/index.md"
    current = read(root, index)
    touched = 0
    if current is not None:
        target = "(" + source.removeprefix("brain/") + ")"
        replacement = "(" + destination.removeprefix("brain/") + ")" if destination else ""
        touched = sum(target in line for line in current.splitlines())
        if touched:
            before[index] = current
            after[index] = current.replace(target, replacement) if destination else re.sub(
                r"\[[^\]\r\n]*\]" + re.escape(target), "", current)
    before[source] = old
    after[source] = None
    change_files(root, store or root/"memory.db", before, after, source)
    return touched
