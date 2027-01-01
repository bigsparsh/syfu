"""Local activity summaries, Markdown retrieval and user-managed memory."""
import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Literal
from syfu import retrieval
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from background import protection as guard, review, ledger
from background.utils.log import get_log_data
from syfu.core.db import db
from syfu.utils.file_handling import LOG_LOCATION

ROOT = LOG_LOCATION.parent
STORE = Path(db.url.database).with_name("memory.db")
router = APIRouter(prefix="/memory", tags=["memory"])


def initialize():
    guard.recover(ROOT, STORE)
    # A process may have died between publication and the draft transaction.
    with review.state(ROOT, STORE) as con:
        con.execute("""UPDATE outcomes SET status='approved' WHERE lane='ai' AND status='draft'
            AND draft IN (SELECT operation FROM library.memory_applied)""")
        con.execute("DELETE FROM drafts WHERE id IN (SELECT operation FROM library.memory_applied)")
    with closing(sqlite3.connect(STORE)) as con:
        guard.init_history(con)
        con.executescript("""
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY, title TEXT, body TEXT,
                fingerprint TEXT UNIQUE, updated TEXT
            );
            CREATE TABLE IF NOT EXISTS progress (
                id INTEGER PRIMARY KEY, cursor TEXT, enabled INTEGER, last_run TEXT
            );
            INSERT OR IGNORE INTO progress VALUES (1, '{}', 0, NULL);
        """)

        retrieval.initialize(con)
    from syfu import maintenance
    maintenance.initialize()


def digest(value):
    return hashlib.sha256(" ".join(value.casefold().split()).encode()).hexdigest()


def markdown():
    # Only enumerate existing documents. Client input never supplies a path.
    for folder in ("brain", "context"):
        directory = ROOT / folder
        if directory.resolve() != ROOT.resolve() / folder:
            continue
        for path in directory.rglob("*.md"):
            if path.resolve() == ROOT.resolve() / path.relative_to(ROOT) and path.is_file():
                if ".obsidian" in path.parts or ".trash" in path.parts:
                    continue
                name = path.relative_to(ROOT).as_posix()
                try:
                    guard.checked(ROOT, name)
                except (ValueError, OSError):
                    continue
                yield "md-" + digest(name), name, path


def storage_folder(note_id: str = "") -> Path:
    """Resolve a desktop folder from a known note ID, never a caller-supplied path."""
    if not note_id:
        folder = ROOT / "brain"
        if folder.is_dir() and folder.resolve() == ROOT.resolve() / "brain":
            return folder
    elif note_id.startswith("md-"):
        for key, _, path in markdown():
            if key == note_id:
                return path.parent
    else:
        with closing(sqlite3.connect(STORE)) as con:
            if con.execute("SELECT 1 FROM notes WHERE id=? AND body IS NOT NULL", (note_id,)).fetchone():
                return STORE.parent
    raise HTTPException(404, "Memory location unavailable. Refresh your library and try again.")


def documents():
    with closing(sqlite3.connect(STORE)) as con:
        con.row_factory = sqlite3.Row
        modes = dict(con.execute("SELECT id,mode FROM recall_preferences"))
        rows = [dict(row) for row in con.execute(
            "SELECT id,title,body,updated FROM notes WHERE body IS NOT NULL ORDER BY updated DESC"
        )]
    for key, title, path in markdown():
        try:
            rows.append(dict(id=key, title=title, body=path.read_bytes().decode("utf-8"),
                             updated=datetime.fromtimestamp(path.stat().st_mtime).isoformat()))
        except (OSError, UnicodeError):
            logging.warning("Unreadable memory document %s", key)
    for row in rows:
        private = row["id"].startswith("md-") and row["title"].startswith("brain/Thoughts/")
        row["mode"] = modes.get(row["id"],"excluded" if private else "normal")
        row["version"] = guard.version([row["title"], row["body"]])
    return rows


def note_version(key):
    for row in documents():
        if row["id"] == key:
            return row["version"]
    raise HTTPException(404, "Note no longer available")


def passages(query):
    return retrieval.search(STORE, markdown(), query)


def recall(query):
    return "\n\n".join(f"{item['title']} · {item['updated']} · {item['url']}\n{item['passage']}"
                       for item in passages(query))


@router.put("/{key}/recall")
def set_recall(key: str, mode: Literal["normal","pinned","excluded"]):
    retrieval.preference(STORE, markdown(), key, mode)
    return {"mode":mode}


def excerpt(text, limit=350):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit-1] + "…"


def summarize(record):
    tool = record["tool_name"]
    if tool == "conversation":
        question = excerpt(record["input"])
        return question[:72], question + "\n\n" + excerpt(record["result"], 650)
    if not tool.startswith(("create_", "update_", "complete_")):
        return None
    if str(record.get("result", "")).startswith("Error"):
        return None
    raw = record["input"]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            pass
    items = raw if isinstance(raw, list) else [raw]
    lines = [excerpt(", ".join(f"{k}={v}" for k, v in item.items()
                              if v is not None and k != "points"))
             for item in items if isinstance(item, dict)]
    label = tool.replace("_", " ").capitalize()
    if any(lines):
        return label + " · " + lines[0][:50], label + "\n" + "\n".join(lines)[:1500]


def process():
    # One rollback-journal transaction covers the shared ledger and attached library.
    with review.state(ROOT, STORE) as con:
        cursor, enabled = con.execute("SELECT cursor,enabled FROM library.progress").fetchone()
        if not enabled:
            return
        state = json.loads(cursor) or {"last_file": "", "last_offset": 0}
        distill = con.execute("SELECT generation FROM schedules WHERE lane='thoughts'").fetchone()[0]
        for index in range(20):
            records, position = get_log_data(state)
            pending = ledger.batch(con, "local", records, repair=index == 0 or not records)
            for key, record in pending.items():
                if distill and record["tool_name"] == "conversation":
                    ledger.finish(con,"local",key,"delegated")
                    continue
                summary = summarize(record)
                if summary:
                    title, body = summary
                    inserted = con.execute("INSERT OR IGNORE INTO library.notes VALUES (?,?,?,?,?)",
                                ("auto-" + str(uuid4()), title, body, digest(body),
                                 record.get("timestamp") or datetime.now().isoformat()))
                    ledger.finish(con,"local",key,"saved" if inserted.rowcount else "duplicate")
                else:
                    ledger.finish(con,"local",key,"excluded")
            if state == position and not pending:
                break
            state = position
        con.execute("UPDATE library.progress SET cursor=?, last_run=?",
                    (json.dumps(state), datetime.now().isoformat()))


class Note(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(max_length=200000)


@router.get("")
def browse():
    with closing(sqlite3.connect(STORE)) as con:
        enabled, last = con.execute("SELECT enabled,last_run FROM progress").fetchone()
    return {"enabled": bool(enabled), "last": last, "notes": documents()}


@router.post("/sync")
def sync(enabled: bool):
    from syfu import maintenance
    maintenance.configure("local","resume" if enabled else "pause")
    if enabled and maintenance.tick("local", manual=True) == "failed":
        raise HTTPException(503,"Local processing failed. Check Jobs for retries.")
    return browse()


def check_version(expected, title, body):
    if expected != guard.version([title, body]):
        raise HTTPException(409, "This note changed. Refresh before editing it again.")


def store(key, note, expected=None):
    if key.startswith("md-"):
        for doc_id, name, path in markdown():
            if doc_id != key:
                continue
            old = guard.read(ROOT, name)
            if old is None:
                break
            check_version(expected, name, old)
            if note is None and name.startswith("brain/") and name != "brain/index.md":
                guard.reorganize(ROOT, name, store=STORE, expected=old)
            else:
                guard.change_files(ROOT, STORE, {name: old}, {name: note.body if note else ""}, name)
            return
        raise HTTPException(404, "Document not found")
    with closing(sqlite3.connect(STORE, timeout=10)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        now = datetime.now().isoformat()
        if note and (not note.title.strip() or not note.body.strip()):
            raise HTTPException(422, "Enter a title and content")
        try:
            if not key:
                con.execute("INSERT INTO notes VALUES (?,?,?,?,?)",
                            (str(uuid4()), note.title, note.body, digest(note.body), now))
                return
            old = sql_note(con, key)
            if not old or old[2] is None:
                raise HTTPException(404, "Memory not found")
            check_version(expected, old[1], old[2])
            if note:
                con.execute("UPDATE notes SET title=?,body=?,updated=? WHERE id=?",
                            (note.title, note.body, now, key))
            elif key.startswith("auto-"):
                con.execute("UPDATE notes SET title=NULL,body=NULL WHERE id=?", (key,))
            else:
                con.execute("DELETE FROM notes WHERE id=?", (key,))
            guard.record(con, "note", old[1], {"id": key, "row": old}, sql_note(con, key))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "This memory already exists or was forgotten") from None


def sql_note(con, key):
    return con.execute("SELECT id,title,body,fingerprint,updated FROM notes WHERE id=?", (key,)).fetchone()


@router.get("/safety")
def safety():
    with review.state(ROOT) as db:
        invalid = [r[0] for r in db.execute("SELECT DISTINCT source FROM outcomes WHERE status='invalid'")]
    with closing(sqlite3.connect(STORE)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT id,created,label,kind FROM memory_revisions ORDER BY rowid DESC")
        revisions = [dict(row) for row in rows]
    # Release the library reader before opening the shared scheduling database.
    return dict(invalid=invalid, enabled=bool(review.consent(ROOT)), drafts=review.inbox(ROOT),
                revisions=revisions)


@router.post("/safety/consent")
def consent(enabled: bool):
    review.set_consent(ROOT, enabled)
    return safety()


@router.post("/safety/preview")
def preview():
    from syfu import maintenance
    result = maintenance.tick("ai", manual=True)
    if result == "disabled":
        raise HTTPException(403, "Enable background AI previews first.")
    if result == "failed":
        raise HTTPException(503, "Preview failed. Check the provider and workspace.")
    return {"status": result}


@router.post("/safety/drafts/{key}")
def decide(key: str, approve: bool):
    review.decide(ROOT, STORE, key, approve)
    return safety()


@router.get("/safety/history/{key}")
def inspect_revision(key: str):
    with closing(sqlite3.connect(STORE)) as con:
        row = con.execute("SELECT kind,previous FROM memory_revisions WHERE id=?", (key,)).fetchone()
        if not row:
            raise HTTPException(404, "Version unavailable.")
        kind, previous = row[0], json.loads(row[1])
        if kind == "markdown":
            return previous
        old = previous["row"]
        return {old[1]: old[2]} if old and old[2] is not None else {"Note": None}


@router.post("/safety/history/{key}")
def restore(key: str):
    with closing(sqlite3.connect(STORE, timeout=10)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT kind,previous,expected,label FROM memory_revisions WHERE id=?", (key,)).fetchone()
        if not row:
            raise HTTPException(404, "Version unavailable.")
        kind, previous, expected, label = row[0], json.loads(row[1]), row[2], row[3]
        if kind == "note":
            target = previous["id"]
            current = sql_note(con, target)
            if guard.version(current) != expected:
                raise guard.Conflict("A newer edit exists. Restore the newest change first.")
            try:
                if previous["row"] is None:
                    con.execute("DELETE FROM notes WHERE id=?", (target,))
                else:
                    con.execute("""INSERT INTO notes VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                        title=excluded.title,body=excluded.body,fingerprint=excluded.fingerprint,
                        updated=excluded.updated""", previous["row"])
                guard.record(con, kind, label, {"id":target, "row":current}, sql_note(con, target))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "A duplicate memory exists.") from None
            return {"restored": True}
    current = {name: guard.read(ROOT, name) for name in previous}
    if guard.version(current) != expected:
        raise guard.Conflict("A newer edit exists. Review the current files before restoring.")
    guard.change_files(ROOT, STORE, current, previous, label)
    return {"restored": True}


@router.delete("/safety/history")
def clear_history():
    with guard.writer(ROOT), closing(sqlite3.connect(STORE)) as con, con:
        guard.recover_locked(ROOT, STORE)
        con.execute("DELETE FROM memory_revisions")
    return {"cleared": True}


@router.post("")
def create(note: Note):
    store("", note)


@router.put("/{key}")
def update(key: str, note: Note, version: str):
    store(key, note, version)


@router.delete("/{key}")
def forget(key: str, version: str):
    store(key, None, version)
