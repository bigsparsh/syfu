"""On-demand local comparison. No screenshots, OCR, model calls or planner writes."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from syfu import quarters
from syfu.core.db import db
from syfu.models.agenda import Agenda
from syfu.models.task import Task


class Correction(BaseModel):
    capture: UUID
    decision: Literal["auto","aligned","off","exclude","unknown"]
    target: str = Field(default="",max_length=100)


STOP = set("""and for the with from that this about some into today tomorrow work time
plan working start finish complete new make review visible references conversation
mentions shows screen content reading editing other unclear only settings automatic""".split())
SYNONYMS = {
    "coding":"code","programming":"code","debugging":"debug","debugger":"debug",
    "emails":"email","gmail":"email","mail":"email","outlook":"email",
    "screenshots":"screenshot","videos":"video","tasks":"task","projects":"project",
    "studying":"study","learning":"study","learn":"study","meetings":"meeting",
    "scheduling":"schedule","scheduled":"schedule","calendar":"schedule",
    "documents":"document","docs":"document","spreadsheet":"sheets","excel":"sheets",
    "presentations":"presentation","slides":"presentation","summaries":"summary",
}


def terms(text):
    return {SYNONYMS.get(t,t) for t in re.findall(r"[^\W_]+",text.casefold())
            if len(t)>2 and not t.isdigit() and t not in STOP}


def minute(t):
    return t.hour*60+t.minute


def current_agenda(a,day):
    created = a.createdAt.date()
    if created>day:
        return False
    if a.timePeriod.value=="weekly":
        return created.isocalendar()[:2]==day.isocalendar()[:2]
    if a.timePeriod.value=="monthly":
        return (created.year,created.month)==(day.year,day.month)
    return created.year==day.year


def plans(days):
    result = {}
    with Session(db) as session:
        tasks = list(session.scalars(select(Task).options(selectinload(Task.task_points))))
        agendas = list(session.scalars(select(Agenda).options(selectinload(Agenda.agenda_points))))
        config = quarters.settings(session)
        for day in days:
            items = {}
            result[day] = items

            def add(kind,key,title,detail="",window=None,points=()):
                ident = f"{kind}:{key}"
                words = terms(title+" "+(detail or "")+" "+" ".join(p.title for p in points))
                if ident not in items:
                    items[ident] = dict(id=ident,kind=kind,title=title,words=words,
                                        title_words=terms(title),windows=[],hits=0)
                if window and window not in items[ident]["windows"]:
                    items[ident]["windows"].append(window)

            for slot in quarters.fixed(session,day):
                window = (minute(slot.timeFrom),minute(slot.timeTo))
                add("Slot",slot.id,slot.title,slot.description,window)
                for task in slot.tasks:
                    add("Task",task.id,task.title,task.description,window,task.task_points)
            blocks = config.blocks(day)
            goals = session.get(quarters.Objectives,day)
            if goals:
                for i,title in enumerate(goals.goals[:4]):
                    if title and title.strip():
                        add("Quarter",f"{day}-{i}",f"Q{i+1} · {title}",window=(
                            minute(blocks[i].start),minute(blocks[i].end)))
            for assignment,task in session.execute(select(quarters.Assignment,Task).join(Task)
                    .where(quarters.Assignment.day==day)):
                block = blocks[assignment.q]
                add("Task",task.id,task.title,task.description,
                    (minute(block.start),minute(block.end)),task.task_points)
            for t in tasks:
                dates = [v.date() for v in (t.assocDate,t.deadline) if v]
                if dates and min(dates)<=day<=max(dates):
                    add("Task",t.id,t.title,t.description,points=t.task_points)
            for a in agendas:
                if current_agenda(a,day):
                    add("Agenda",a.id,a.title,a.description,points=a.agenda_points)
    return result


def assess(row,items,clock):
    decision = row["decision"] or "auto"
    target = row["target"] or ""
    if decision!="auto":
        if target and target not in items:
            return "unknown","","Plan changed. Review your previous link.","Low"
        return decision,target,"Your correction","Manual"
    if row["progress"]!="done" or not row["summary"]:
        return "unknown","","Processing "+(row["progress"] or "unavailable"),"None"
    words = terms(row["summary"])
    if row["summary"] in ("No usable text detected.","Activity unclear."):
        return "unknown","","No clear observation","None"
    options = []
    for key,item in items.items():
        overlap = words & item["words"]
        if not overlap:
            continue
        timed = any(a<=clock<b for a,b in item["windows"])
        in_scope = timed or not item["windows"]
        title_hit = bool(item["title_words"] & overlap)
        strong = in_scope and title_hit and (len(overlap)>=2 or
                 (timed and max(map(len,overlap))>=5))
        rank = (strong,timed,title_hit,len(overlap),item["kind"]=="Task")
        reason = ", ".join(sorted(overlap)[:5])
        if timed:
            reason += " · inside planned window"
        elif not in_scope:
            reason += " · outside planned window"
        options.append((rank,key,reason))
    if not options:
        return "unknown","","No shared terms" if items else "No plan for this date","None"
    options.sort(reverse=True)
    rank,key,reason = options[0]
    if len(options)>1 and rank==options[1][0]:
        return "unknown","","Multiple possible matches · "+reason,"Low"
    if rank[0]:
        return "aligned",key,reason,"High" if rank[1] and rank[3]>=2 else "Medium"
    return "unknown",key,reason,"Low"


def correct(archive,edit):
    with archive.transaction() as conn:
        key = edit.capture.hex
        if not conn.execute("SELECT 1 FROM captures WHERE id=? AND state='stored'",(key,)).fetchone():
            raise HTTPException(409,"Screenshot removed. Refresh the report.")
        if edit.decision=="auto":
            conn.execute("DELETE FROM alignment_reviews WHERE capture=?",(key,))
        else:
            conn.execute("INSERT OR REPLACE INTO alignment_reviews VALUES(?,?,?)",
                         (key,edit.decision,edit.target if edit.decision=="aligned" else ""))


def report(archive,day,week,enabled):
    first = day-timedelta(days=day.weekday()) if week else day
    days = [first+timedelta(days=i) for i in range(7 if week else 1)]
    by_day = plans(days)
    start = int(datetime.combine(first,datetime.min.time(),timezone.utc).timestamp()*1000)
    with archive.lock:
        rows = archive.db.execute("""SELECT c.id,c.utc,c.offset_minutes,c.slot,c.app,c.display,
            s.summary,p.state AS progress,r.decision,r.target FROM captures c
            LEFT JOIN summaries s ON s.capture=c.id LEFT JOIN processing p ON p.capture=c.id
            LEFT JOIN alignment_reviews r ON r.capture=c.id
            WHERE c.state='stored' AND c.utc>=? AND c.utc<? ORDER BY c.utc DESC""",
            (start-86400000,start+(len(days)+1)*86400000)).fetchall()
    counts = dict(aligned=0,off=0,unknown=0,exclude=0)
    output = []
    for d in days:
        items = by_day[d]
        planned = {m for item in items.values() if item["kind"]=="Slot"
                   for a,b in item["windows"] for m in range(a,b)}
        now = datetime.now()
        if d>=now.date():
            planned = {m for m in planned if d==now.date() and m<minute(now)}
        buckets = {}
        evidence = []
        for row in rows:
            stamp = datetime.fromtimestamp(row["utc"]/1000+row["offset_minutes"]*60,timezone.utc)
            if stamp.date()!=d:
                continue
            clock = minute(stamp)
            state,key,reason,confidence = assess(row,items,clock)
            counts[state]+=1
            if state=="aligned" and key:
                items[key]["hits"]+=1
            manual = row["slot"].startswith("manual-")
            if not manual:
                for m in range(clock-clock%5,clock-clock%5+5):
                    if m in planned:
                        buckets.setdefault(m,set()).add(state)
            evidence.append(dict(id=row["id"],time=stamp.strftime("%H:%M:%S"),app=row["app"],display=row["display"],
                                 manual=manual,summary=row["summary"] or "",state=state,
                                 key=key,reason=reason,confidence=confidence,
                                 decision=row["decision"] or "auto",target=row["target"] or ""))
        # A minute belongs to one time interval, even with simultaneous displays.
        minutes = dict.fromkeys(counts,0)
        for outcomes in buckets.values():
            included = outcomes - {"exclude"}
            result = "exclude" if not included else next(iter(included)) if len(included)==1 else "unknown"
            minutes[result]+=1
        minutes.update(planned=len(planned),missing=len(planned)-len(buckets))
        choices = [dict(id=p["id"],title=p["title"],kind=p["kind"],hits=p["hits"],
                        hours=[f"{a//60:02}:{a%60:02}–{b//60:02}:{b%60:02}" for a,b in p["windows"]])
                   for p in items.values()]
        output.append(dict(day=d,minutes=minutes,plans=choices,evidence=evidence))
    scored = counts["aligned"]+counts["off"]
    score = round(100*counts["aligned"]/scored) if enabled and scored else None
    return dict(enabled=enabled,counts=counts,score=score,days=output)
