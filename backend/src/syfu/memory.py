"""Local activity summaries, Markdown retrieval and user-managed memory."""
import asyncio
import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from background.utils.log import get_log_data
from syfu.core.db import db
from syfu.utils.file_handling import LOG_LOCATION

ROOT = LOG_LOCATION.parent
STORE = Path(db.url.database).with_name("memory.db")
router = APIRouter(prefix="/memory", tags=["memory"])


def initialize():
    with closing(sqlite3.connect(STORE)) as con:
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
                name = path.relative_to(ROOT).as_posix()
                yield "md-" + digest(name), name, path


def documents():
    with closing(sqlite3.connect(STORE)) as con:
        con.row_factory = sqlite3.Row
        rows = [dict(row) for row in con.execute(
            "SELECT id,title,body,updated FROM notes WHERE body IS NOT NULL ORDER BY updated DESC"
        )]
    for key, title, path in markdown():
        try:
            rows.append(dict(id=key, title=title, body=path.read_text(encoding="utf-8"),
                             updated=datetime.fromtimestamp(path.stat().st_mtime).isoformat()))
        except (OSError, UnicodeError):
            logging.warning("Unreadable memory document %s", key)
    return rows


def recall(query):
    words = set(re.findall(r"\w{3,}", query.casefold())) - {
        "the", "what", "about", "and", "can", "you", "for", "that", "with", "from"
    }
    context, matches = [], []
    for doc in documents():
        body = doc["body"].strip()
        if not body:
            continue
        title = doc["title"]
        if doc["id"].startswith("md-") and title in (
            "context/short-term-context.md", "context/long-term-context.md"
        ):
            context.append(body[:1200])
            continue
        tokens = set(re.findall(r"\w+", (title + " " + body).casefold()))
        score = len(words & tokens)
        if score:
            # Extract a matching passage even when a Markdown file is long.
            offset = min((body.casefold().find(word) for word in words
                          if word in body.casefold()), default=0)
            start = max(0, offset - 180)
            matches.append((score, title + "\n" + body[start:start + 950]))
            continue
        if doc["id"].startswith("auto-") and len(context) < 2:
            context.append(body[:450])
    return "\n\n".join(context + [text for _, text in sorted(
        matches, key=lambda pair: -pair[0])[:4]])[:7000]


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
    # The transaction covers cursor and notes together, including on retry.
    with closing(sqlite3.connect(STORE, timeout=10)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        cursor, enabled = con.execute("SELECT cursor,enabled FROM progress").fetchone()
        if not enabled:
            return
        state = json.loads(cursor) or {"last_file": "", "last_offset": 0}
        for _ in range(20):
            records, position = get_log_data(state)
            if state == position:
                break
            for record in records:
                summary = summarize(record)
                if summary:
                    title, body = summary
                    con.execute("INSERT OR IGNORE INTO notes VALUES (?,?,?,?,?)",
                                ("auto-" + str(uuid4()), title, body, digest(body),
                                 record.get("timestamp") or datetime.now().isoformat()))
            state = position
        con.execute("UPDATE progress SET cursor=?, last_run=?",
                    (json.dumps(state), datetime.now().isoformat()))


async def schedule():
    while True:
        try:
            await asyncio.to_thread(process)
        except Exception:
            logging.exception("Memory sync failed. Retrying next minute.")
        await asyncio.sleep(60)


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
    with closing(sqlite3.connect(STORE)) as con, con:
        con.execute("UPDATE progress SET enabled=?", (enabled,))
    process()
    return browse()


def store(key, note):
    if key.startswith("md-"):
        for doc_id, name, path in markdown():
            if doc_id != key:
                continue
            if note is None and name.startswith("brain/") and name != "brain/index.md":
                from background.tools.brain import delete_brain_file
                result = delete_brain_file.invoke({"file_path": name.removeprefix("brain/")})
                if result.startswith("Error:"):
                    raise HTTPException(409, result)
            else:
                temp = path.with_name(str(uuid4()) + ".tmp")
                temp.write_text(note.body if note else "", encoding="utf-8")
                temp.replace(path)
            return
        raise HTTPException(404, "Document not found")
    with closing(sqlite3.connect(STORE)) as con, con:
        now = datetime.now().isoformat()
        if note and (not note.title.strip() or not note.body.strip()):
            raise HTTPException(422, "Enter a title and content")
        try:
            if not key:
                con.execute("INSERT INTO notes VALUES (?,?,?,?,?)",
                            (str(uuid4()), note.title, note.body, digest(note.body), now))
                return
            if note:
                result = con.execute(
                    "UPDATE notes SET title=?,body=?,updated=? WHERE id=? AND body IS NOT NULL",
                    (note.title, note.body, now, key))
            else:
                # Retain only a fingerprint for generated notes to prevent re-import.
                sql = ("UPDATE notes SET title=NULL,body=NULL WHERE id=? AND body IS NOT NULL"
                       if key.startswith("auto-") else "DELETE FROM notes WHERE id=?")
                result = con.execute(sql, (key,))
            if not result.rowcount:
                raise HTTPException(404, "Memory not found")
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "This memory already exists or was forgotten") from exc


@router.post("")
def create(note: Note):
    store("", note)


@router.put("/{key}")
def update(key: str, note: Note):
    store(key, note)


@router.delete("/{key}")
def forget(key: str):
    store(key, None)
