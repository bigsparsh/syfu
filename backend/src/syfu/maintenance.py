"""Persistent memory schedules, independent of the reminder delivery path."""
import asyncio
import json
import logging
from functools import lru_cache
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
import background
from background import review
from background.utils import log
from syfu import memory

router = APIRouter(prefix="/maintenance")
Lane = Literal["local", "ai", "thoughts"]
Action = Literal["pause", "resume", "run", "retry"]
INTERVAL = {"local": 60, "ai": 900, "thoughts": 60}
BACKOFF = (30, 60, 120)
POLL = 2


def state():
    return review.state(memory.ROOT, memory.STORE)


def initialize():
    with state() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS schedules(
            lane TEXT PRIMARY KEY, generation TEXT, due REAL DEFAULT 0,
            success REAL, attempts INTEGER DEFAULT 0, owner TEXT, result TEXT DEFAULT '',
            expires REAL DEFAULT 0)""")
        if "expires" not in {r["name"] for r in con.execute("PRAGMA table_info(schedules)")}:
            con.execute("ALTER TABLE schedules ADD COLUMN expires REAL DEFAULT 0")
        con.execute("CREATE TABLE IF NOT EXISTS thought_progress(id INTEGER PRIMARY KEY,cursor TEXT)")
        con.execute("""INSERT OR IGNORE INTO thought_progress VALUES(1,'{"last_file":"","last_offset":0}')""")
        for lane in INTERVAL:
            con.execute("INSERT OR IGNORE INTO schedules(lane) VALUES(?)", (lane,))
        # The desktop lifespan starts once per workspace. A killed run keeps its due time.
        con.execute("UPDATE schedules SET owner=NULL WHERE owner IS NOT NULL")


def settings(con, lane):
    row = dict(con.execute("SELECT * FROM schedules WHERE lane=?", (lane,)).fetchone())
    if lane == "local":
        enabled, last = con.execute("SELECT enabled,last_run FROM library.progress").fetchone()
        if last:
            from datetime import datetime
            row["success"] = datetime.fromisoformat(last).timestamp()
        row.update(allowed=True, enabled=bool(enabled))
    elif lane == "thoughts":
        row.update(allowed=True,enabled=row["generation"]=="local")
    else:
        consent = con.execute("SELECT generation FROM consent WHERE id=1").fetchone()
        row.update(allowed=bool(consent), enabled=bool(consent and row["generation"] == consent[0]))
    return row


def configure(lane, action):
    with state() as con:
        row = settings(con,lane)
        if action != "pause" and not row["allowed"]:
            raise HTTPException(403, "Enable AI previews in Memory first.")
        if action in ("retry","run") and not row["enabled"]:
            raise HTTPException(409, "Resume the schedule first.")
        if row["owner"] and action != "pause":
            raise HTTPException(409, "This job is already running.")
        if action in ("resume","pause"):
            if lane == "local":
                con.execute("UPDATE library.progress SET enabled=?", (action == "resume",))
            elif lane == "thoughts":
                con.execute("UPDATE schedules SET generation=? WHERE lane='thoughts'",
                            ("local" if action == "resume" else None,))
            else:
                con.execute("""UPDATE schedules SET generation=CASE WHEN ? THEN
                    (SELECT generation FROM consent WHERE id=1) ELSE NULL END WHERE lane='ai'""",
                    (action == "resume",))
        con.execute("""UPDATE schedules SET due=0, attempts=0, result='', owner=NULL
                       WHERE lane=?""", (lane,))


def active(lane, owner):
    with state() as con:
        row = settings(con,lane)
        return row["enabled"] and row["owner"] == owner


def tick(lane, manual=False):
    """Claim under SQLite, then release the transaction before any provider I/O."""
    with state() as con:
        row = settings(con,lane)
        if not row["allowed"] or (not manual and not row["enabled"]):
            return "disabled"
        if row["owner"] and row["expires"] > time():
            return "busy"
        if not manual and (row["due"] is None or row["due"] > time()):
            return "waiting"
        owner = str(uuid4())
        # If the final DB write fails, a later poll can reclaim the abandoned job.
        con.execute("UPDATE schedules SET owner=?, expires=? WHERE lane=?", (owner,time()+180,lane))
    try:
        if lane == "local":
            memory.process()
            result = "synced"
        elif lane == "thoughts":
            from syfu import thoughts
            result = thoughts.process(lambda: active(lane,owner))
        else:
            result = asyncio.run(background.process_batch(
                permitted=None if manual else lambda: active(lane,owner)))
    except Exception:
        result = "failed"
    with state() as con:
        current = settings(con,lane)
        if current["owner"] != owner:
            return "paused"
        now = time()
        attempts = 0
        due = now + INTERVAL[lane]
        success = row["success"]
        if result == "failed":
            attempts = row["attempts"] + 1
            due = now + BACKOFF[attempts-1] if attempts <= len(BACKOFF) else None
        elif result in ("busy","disabled"):
            due = now + 10
            attempts = row["attempts"]
        else:
            success = now
        con.execute("""UPDATE schedules SET owner=NULL, due=?, attempts=?, result=?, success=?
                       WHERE lane=?""", (due,attempts,result,success,lane))
    return result


async def schedule(lane):
    while True:
        try:
            await asyncio.to_thread(tick,lane)
        except Exception:
            logging.warning("Memory scheduler unavailable. Will recheck.")
        await asyncio.sleep(POLL)


@lru_cache(maxsize=512)
def lines(path, size, modified):
    with path.open("rb") as stream:
        return sum(1 for _ in stream)


def unread(cursor, files):
    name, offset = cursor.get("last_file",""), cursor.get("last_offset",0)
    return sum(max(0, count - (offset if filename == name else 0))
               for filename,count in files.items() if filename >= name)


@router.get("")
def status():
    files = {}
    for path in log.LOG_FILE_PATH.glob("????-??-??.jsonl"):
        log.check_log_path(path)
        stat = path.stat()
        files[path.name] = lines(path,stat.st_size,stat.st_mtime_ns)
    result = []
    with state() as con:
        for lane,interval in INTERVAL.items():
            row = settings(con,lane)
            if lane == "local":
                raw = con.execute("SELECT cursor FROM library.progress").fetchone()[0]
            elif lane == "thoughts":
                raw = con.execute("SELECT cursor FROM thought_progress").fetchone()[0]
            else:
                raw = log.SYNC_FILE_PATH.read_text(encoding="utf-8").strip()
            try:
                cursor = json.loads(raw or "{}")
                pending = unread(cursor,files)
            except (ValueError, AttributeError, TypeError):
                # A damaged cursor must not hide the other schedule or its controls.
                cursor = {}
                pending = None
            failed = 0
            for source,status_name in con.execute("""SELECT source,status FROM outcomes
                    WHERE lane=? AND status IN ('invalid','tail','pending')""",(lane,)):
                filename,_,number = source.partition(":")
                ahead = (filename,int(number or 0)) > (cursor.get("last_file",""),cursor.get("last_offset",0))
                if pending is not None and ahead and filename in files:
                    pending = max(0,pending-1)
                if status_name == "invalid" or (row["attempts"] and status_name == "pending"):
                    failed += 1
                elif pending is not None:
                    pending += 1
            result.append(dict(lane=lane, interval=interval, allowed=row["allowed"], enabled=row["enabled"],
                running=bool(row["owner"]), last=row["success"], next=row["due"] if row["enabled"] else None,
                attempts=row["attempts"], result=row["result"], pending=pending, failed=failed,
                drafts=con.execute("SELECT count(*) FROM drafts").fetchone()[0] if lane=="ai" else 0))
    return result


@router.post("/{lane}/{action}")
def control(lane: Lane, action: Action):
    configure(lane,action)
    return status()
