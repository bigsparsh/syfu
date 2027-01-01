"""Local-time planner, weekly reporting and project research."""
from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from syfu.core.db import db
from syfu.models.base import Base
from syfu.models.project import Project
from syfu.models.task import Task
from syfu.models.timetable import TimeSlot, TimeTable

router = APIRouter(prefix="/automation")


class Research(Base):
    __tablename__ = "research"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    title: Mapped[str]
    body: Mapped[str]
    saved: Mapped[datetime] = mapped_column(default=datetime.now)


class Capture(BaseModel):
    project_id: UUID
    title: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=100000)


@router.post("/research")
def capture(item: Capture):
    with Session(db) as session:
        if not session.get(Project, item.project_id):
            raise HTTPException(404, "Project not found")
        row = Research(**item.model_dump())
        session.add(row)
        session.commit()
        return row.id


@router.get("/research/{project_id}")
def research(project_id: UUID):
    with Session(db) as session:
        return list(session.scalars(select(Research).where(
            Research.project_id == project_id).order_by(Research.saved.desc())))


@router.delete("/research/{key}")
def remove(key: UUID):
    with Session(db) as session:
        row = session.get(Research, key)
        if not row:
            raise HTTPException(404, "Note not found")
        session.delete(row)
        session.commit()


class Proposal(BaseModel):
    day: date
    start: time
    end: time
    accept: list[dict] | None = None


def bookings(session):
    return session.execute(select(TimeSlot, TimeTable).join(TimeTable, TimeSlot.table_id == TimeTable.id))


def draft(session, request, now):
    day = request.day
    tables = [t for t in session.scalars(select(TimeTable)) if t.dayStartTime.date() == day]
    if len(tables) > 1:
        raise HTTPException(422, "Merge timetable days for this date before planning.")
    table = tables[0] if tables else None
    start = table.dayStartTime if table else datetime.combine(day, request.start)
    end = table.dayEndTime if table else datetime.combine(day, request.end)
    if end <= start or end.date() != day or end <= now:
        raise HTTPException(422, "Choose a working day with time remaining.")
    if start < now:
        start = now.replace(second=0, microsecond=0) + timedelta(minutes=5-now.minute % 5)
    from syfu.google_sync import events
    busy, assigned = [(a,b) for a,b,_ in events(day)], set()
    for slot, owner in bookings(session):
        when = owner.dayStartTime.date()
        finish = datetime.combine(when, slot.timeTo)
        if finish > now or when == day:
            assigned.update(slot.task_ids)
        if when == day:
            busy.append((datetime.combine(day, slot.timeFrom), finish))
    from syfu.quarters import Assignment, reserve
    reserve(session, day, start, busy, assigned)
    assigned.update(session.scalars(select(Assignment.task_id)))
    pending = [t for t in session.scalars(select(Task).where(Task.completed.is_(False)))
               if t.id not in assigned and (not t.assocDate or t.assocDate < end)]
    priority = {"important": 0, "do_it": 1, "chill": 2}
    pending.sort(key=lambda t: (t.deadline or datetime.max, priority[t.priority.value], str(t.id)))
    planned, skipped = [], []
    for task in pending:
        cursor = max(start, task.assocDate or start)
        duration = timedelta(minutes=task.minutes)
        for left, right in sorted(busy):
            if cursor + duration <= left:
                break
            if right > cursor:
                cursor = right
        finish = cursor + duration
        if finish > end or (task.deadline and finish > task.deadline):
            reason = "Deadline passed" if task.deadline and task.deadline <= now else "No free block before cutoff"
            skipped.append(f"{task.title} · {reason}")
            continue
        busy.append((cursor, finish))
        planned.append(dict(id=str(task.id), title=task.title, start=cursor.time().isoformat(),
                            end=finish.time().isoformat(), deadline=task.deadline.isoformat() if task.deadline else None))
    return table, start, end, planned, skipped


@router.post("/plan")
def plan(request: Proposal):
    if request.start.tzinfo or request.end.tzinfo:
        raise HTTPException(422, "Use local time")
    with Session(db) as session:
        if request.accept is not None:
            session.execute(text("BEGIN IMMEDIATE"))
        table, start, end, planned, skipped = draft(session, request, datetime.now())
        if request.accept is not None:
            if not planned or planned != request.accept:
                raise HTTPException(409, "Schedule changed. Preview again.")
            if not table:
                table = TimeTable(dayStartTime=datetime.combine(request.day, request.start), dayEndTime=end)
                session.add(table)
            for item in planned:
                session.add(TimeSlot(title=item["title"], table=table,
                                     timeFrom=time.fromisoformat(item["start"]),
                                     timeTo=time.fromisoformat(item["end"]),
                                     tasks=[session.get(Task, UUID(item["id"]))]))
            session.commit()
        return dict(planned=planned, skipped=skipped, start=start.time(), end=end.time())


@router.get("/alerts")
def alerts():
    now = datetime.now()
    with Session(db) as session:
        return [dict(id=t.id, title=t.title, deadline=t.deadline) for t in session.scalars(
            select(Task).where(Task.completed.is_(False), Task.reminder.is_not(None),
                               Task.deadline.is_not(None)).order_by(Task.deadline))
            if t.deadline - timedelta(minutes=t.reminder) <= now]


@router.get("/week")
def week(day: date):
    monday = day - timedelta(days=day.weekday())
    days = [dict(day=monday + timedelta(days=i), minutes=0, completed=0) for i in range(7)]
    finished, due = [], []
    projects = {}
    with Session(db) as session:
        titles = {p.id: p.title for p in session.scalars(select(Project))}
        for task in session.scalars(select(Task)):
            if task.completedAt:
                index = (task.completedAt.date() - monday).days
                if 0 <= index < 7:
                    days[index]["completed"] += 1
                    finished.append(task.title)
                    title = titles.get(task.project_id, "Unassigned")
                    projects[title] = projects.get(title, 0) + 1
            if task.deadline and 0 <= (task.deadline.date() - monday).days < 7:
                due.append(dict(title=task.title, completed=task.completed))
        for slot, table in bookings(session):
            index = (table.dayStartTime.date() - monday).days
            if 0 <= index < 7:
                duration = datetime.combine(day, slot.timeTo) - datetime.combine(day, slot.timeFrom)
                days[index]["minutes"] += max(0, int(duration.total_seconds() / 60))
    return dict(days=days, finished=finished, due=due, projects=projects)


@router.post("/week/review")
def review_week(day: date):
    """Only summarize aggregate metrics on explicit request."""
    import json
    import os
    from google import genai
    from google.genai import types
    from syfu import provider
    from syfu.agents.agent import GEMINI_LITE_MODELS

    token = provider.read_key() or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not token:
        raise HTTPException(503, "Configure Gemini to generate a weekly review.")
    report = week(day)
    metrics = dict(days=report["days"], still_due=sum(not t["completed"] for t in report["due"]))
    prompt = (
        "Review these seven days in under 120 words. Give a concrete observation and two "
        "practical planning suggestions. Minutes are scheduled, not worked. Do not infer "
        "productivity or reasons for gaps. If data is sparse, acknowledge that. Plain text. "
        + json.dumps(metrics, default=str)
    )
    try:
        with genai.Client(api_key=token, http_options=types.HttpOptions(timeout=45000)) as client:
            result = client.models.generate_content(model=provider.models(GEMINI_LITE_MODELS)[0],
                                                    contents=prompt)
            answer = (result.text or "").strip()
    except Exception:
        raise HTTPException(502, "Gemini review failed. Check the model, connection and quota.") from None
    if not answer:
        raise HTTPException(502, "Gemini returned an empty review.")
    return {"review": answer}
