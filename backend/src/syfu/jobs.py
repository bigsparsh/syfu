"""Local wall-clock alerts. Reconcile source records so edits and deletes follow the schedule."""
import json
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column, selectinload

from syfu import quarters, google_auth
from syfu.core import db as database
from syfu.models.base import Base
from syfu.models.task import Task
from syfu.models.timetable import TimeTable

router = APIRouter(prefix="/jobs")
DAY = timedelta(days=1)


class CustomJob(Base):
    __tablename__ = "custom_job"
    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    at: Mapped[datetime]
    repeat: Mapped[str]


class AlertState(Base):
    __tablename__ = "alert_state"
    id: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str]
    at: Mapped[datetime]
    changed: Mapped[datetime]


class Job(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    at: datetime
    repeat: Literal["once", "daily", "weekdays", "weekly"] = "once"


def calendar():
    if not google_auth.active:
        return
    with google_auth.store() as con:
        for uid, key, raw in con.execute("""
            SELECT i.account,i.id,i.data FROM items i JOIN accounts a ON i.account=a.id
            WHERE i.service='calendar' AND json_extract(a.permissions,'$.calendar.read')=1
        """):
            event = json.loads(raw)
            if not event.get("allDay") and event.get("start") and event.get("end"):
                yield uid + ":" + key, event


def occurrences(job, now):
    at = job.at
    if job.repeat == "once":
        yield at
        return
    step = 7 if job.repeat == "weekly" else 1
    at += DAY * (max(0, (now - at).days - 1) // step * step)
    for _ in range(15):
        if job.repeat != "weekdays" or at.weekday() < 5:
            yield at
            if at > now:
                break
        at += DAY * step


def snapshot(s, now):
    states = {a.id: a for a in s.scalars(select(AlertState))}
    alerts = []
    # A first run must not fire every historical calendar or timetable entry.
    baseline = states.get("baseline")
    if not baseline:
        baseline = AlertState(id="baseline", status="start", at=now-timedelta(minutes=1), changed=now)
        s.add(baseline)

    def add(kind, key, title, at, route="", job=None, explicit=False):
        token = sha256(f"{kind}|{key}|{at.isoformat()}".encode()).hexdigest()
        state = states.get(token)
        if not state and at < max(baseline.at, now-DAY) and not explicit:
            return
        if not state and at <= now:
            state = AlertState(id=token, status="due", at=at, changed=now)
            s.add(state)
            states[token] = state
        if state and state.status == "snoozed" and state.at <= now:
            state.status, state.changed = "due", now
        when = state.at if state else at
        alerts.append(dict(id=token, title=title, kind=kind, at=when, original=at,
                           route=route, status=state.status if state else "queued",
                           job=job.id if job else None, repeat=job.repeat if job else "once"))

    for job in s.scalars(select(CustomJob)):
        for at in occurrences(job, now):
            add("Focus" if job.id == "focus" else "Custom", job.id, job.title, at,
                job=job, explicit=job.repeat == "once")
    for task in s.scalars(select(Task).where(Task.completed.is_(False))):
        route = "/dashboard/tasks?id=" + str(task.id)
        if task.assocDate and task.assocDate != task.deadline:
            add("Task start", task.id, task.title, task.assocDate, route)
        if task.deadline:
            if task.reminder:
                add("Reminder", task.id, task.title, task.deadline-timedelta(minutes=task.reminder),
                    route, explicit=True)
            if not task.reminder or task.deadline >= baseline.at:
                add("Deadline", task.id, task.title, task.deadline, route, explicit=task.reminder == 0)
    for table in s.scalars(select(TimeTable).options(selectinload(TimeTable.time_table_slots)).where(
            TimeTable.dayEndTime >= now-2*DAY)):
        route = "/dashboard/timetable?table=" + str(table.id)
        add("Day starts", table.id, "Working day", table.dayStartTime, route)
        add("Day ends", table.id, "Working day", table.dayEndTime, route)
        for slot in table.time_table_slots:
            for label, clock in (("Slot starts", slot.timeFrom), ("Slot ends", slot.timeTo)):
                add(label, slot.id, slot.title, datetime.combine(table.dayStartTime.date(), clock),
                    route + "&id=" + str(slot.id))
    if s.get(quarters.Config, 1):
        cfg = quarters.settings(s)
        if cfg.notify:
            for offset in range(-1, 8):
                day = (now + DAY*offset).date()
                for i, block in enumerate(cfg.blocks(day)):
                    for label, clock in (("Quarter starts", block.start), ("Quarter ends", block.end)):
                        add(label, i, f"Q{i+1} · {block.name}", datetime.combine(day, clock),
                            "/dashboard/timetable")
    for key, event in calendar():
        for field in ("start", "end"):
            add("Calendar " + field, key, event.get("title") or "Event",
                datetime.fromisoformat(event[field]), "/dashboard/google")
    return sorted(alerts, key=lambda a: a["at"])


@router.get("")
def queue():
    with Session(database.db) as s, s.begin():
        s.execute(text("BEGIN IMMEDIATE"))
        return snapshot(s, datetime.now())


@router.post("")
def create(job: Job, focus: bool = False):
    if not job.title.strip() or job.at.tzinfo or job.at <= datetime.now():
        raise HTTPException(422, "Enter a title and a future local time.")
    key = "focus" if focus else str(uuid4())
    with Session(database.db) as s, s.begin():
        s.merge(CustomJob(id=key, title=job.title.strip(), at=job.at,
                          repeat="once" if focus else job.repeat))
    return {"id": key}


@router.delete("/{key}")
def cancel(key: str):
    with Session(database.db) as s, s.begin():
        s.execute(delete(CustomJob).where(CustomJob.id == key))
    return {"cancelled": True}


@router.post("/{key}/{action}")
def update(key: str, action: Literal["dismiss", "snooze", "restore"]):
    with Session(database.db) as s, s.begin():
        s.execute(text("BEGIN IMMEDIATE"))
        now = datetime.now()
        row = next((a for a in snapshot(s, now) if a["id"] == key), None)
        if not row:
            raise HTTPException(404, "This schedule changed. Refresh and try again.")
        if action == "restore":
            s.execute(delete(AlertState).where(AlertState.id == key))
        else:
            at = now + timedelta(minutes=10) if action == "snooze" else row["at"]
            s.merge(AlertState(id=key, status="snoozed" if action == "snooze" else "dismissed",
                               at=at, changed=now))
    return {"updated": True}
