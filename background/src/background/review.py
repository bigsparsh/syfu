"""Local AI consent and draft inbox. Neither is exported in workspace backups."""
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime
from uuid import UUID, uuid4

from background import ledger
from background.protection import checked, change_files, Conflict, version

ACTIONS = {f"{verb}_{noun}" for verb in ("create", "update", "delete")
           for noun in ("tasks", "projects", "agendas", "timetables", "time_slots")}
ACTIONS.add("complete_task")


def counts(records):
    return dict(Counter(row["tool_name"] for row in records if row.get("tool_name") in ACTIONS
                        and not str(row.get("result", "")).startswith("Error")))


def validate(summary):
    if not isinstance(summary, str) or not 1 <= len(summary.strip()) <= 2000:
        raise ValueError("Invalid summary length")
    if re.search(r"[<>\[\]{}\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]|://", summary):
        raise ValueError("Expected plain text")
    return summary.strip()


@contextmanager
def state(root, store=None):
    path = root / ".memory-ai.db"
    if path.is_symlink() or path.resolve() != root.resolve() / path.name:
        raise ValueError("Invalid review storage")
    with closing(sqlite3.connect(path, timeout=10)) as con, con:
        con.row_factory = sqlite3.Row
        if store is not None:
            con.execute("ATTACH DATABASE ? AS library", (str(store),))
        con.execute("BEGIN IMMEDIATE")
        ledger.initialize(con)
        con.execute("CREATE TABLE IF NOT EXISTS consent(id INTEGER PRIMARY KEY, generation TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS drafts(
            id TEXT PRIMARY KEY, created TEXT, summary TEXT, counts TEXT, batch TEXT UNIQUE)""")
        yield con


def consent(root):
    with state(root) as con:
        row = con.execute("SELECT generation FROM consent WHERE id=1").fetchone()
        return row[0] if row else None


def set_consent(root, enabled):
    with state(root) as con:
        if enabled:
            con.execute("INSERT OR IGNORE INTO consent VALUES(1,?)", (str(uuid4()),))
        else:
            con.execute("DELETE FROM consent")
            con.execute("UPDATE outcomes SET status='revoked' WHERE lane='ai' AND status='draft'")
            con.execute("DELETE FROM drafts")


def stage(root, generation, summary, events, keys):
    summary = validate(summary)
    with state(root) as con:
        if not generation or not con.execute("SELECT 1 FROM consent WHERE generation=?", (generation,)).fetchone():
            raise Conflict("AI consent was withdrawn.")
        key = str(uuid4())
        con.execute("INSERT INTO drafts VALUES(?,?,?,?,?)",
                    (key, datetime.now().isoformat(), summary, json.dumps(events), version(sorted(keys))))
        for event in keys:
            ledger.finish(con, "ai", event, "draft", key)


def target(key):
    return "brain/Activity/" + str(UUID(key)) + ".md"


def inbox(root):
    with state(root) as con:
        return [dict(id=r["id"], created=r["created"], summary=r["summary"],
                     counts=json.loads(r["counts"]), path=target(r["id"]))
                for r in con.execute("SELECT * FROM drafts ORDER BY created DESC")]


def decide(root, store, key, approve):
    with state(root) as con:
        row = con.execute("SELECT * FROM drafts WHERE id=?", (key,)).fetchone()
        if not row:
            raise Conflict("Draft expired or already reviewed.")
        if approve:
            if not con.execute("SELECT 1 FROM consent WHERE id=1").fetchone():
                raise Conflict("AI consent is off.")
            name = target(key)
            value = validate(row["summary"])
            folder = checked(root, "brain/Activity", directory=True)
            folder.mkdir(exist_ok=True)
            change_files(root, store, {name: None}, {name: value}, name, operation=key)
        con.execute("UPDATE outcomes SET status=? WHERE draft=?", ("approved" if approve else "discarded",key))
        con.execute("DELETE FROM drafts WHERE id=?", (key,))
