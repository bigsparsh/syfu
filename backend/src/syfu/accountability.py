"""On-demand local comparison. No screenshots, OCR, model calls or planner writes."""
import re
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from syfu import quarters, screen_sessions
from syfu.core.db import db
from syfu.models.agenda import Agenda
from syfu.models.task import Task


class Correction(BaseModel):
    capture: UUID
    decision: Literal["auto","aligned","off","exclude","unknown","productive","break"]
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
                                        title_words=terms(title),topics=screen_sessions.topics(title+" "+(detail or "")+" "+" ".join(p.title for p in points)),windows=[],hits=0)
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
                items[f"Task:{task.id}"]["estimate"] = assignment.estimate or task.minutes
            for t in tasks:
                dates = [v.date() for v in (t.assocDate,t.deadline) if v]
                if dates and min(dates)<=day<=max(dates):
                    add("Task",t.id,t.title,t.description,points=t.task_points)
                key = f"Task:{t.id}"
                if key in items:
                    items[key].setdefault("estimate",t.minutes)
                    items[key]["complete"] = bool(t.completed and (
                        t.completedAt.date()<=day if t.completedAt else day==date.today()))
            for a in agendas:
                if current_agenda(a,day):
                    add("Agenda",a.id,a.title,a.description,points=a.agenda_points)
    return result


def is_break(item):
    return item["kind"]=="Slot" and bool(re.fullmatch(
        r"(?:planned |lunch |coffee |tea |short |long )?break|lunch|rest",item["title"].strip(),re.I))


def assess(row,items,clock):
    decision = row["decision"] or "auto"
    target = row["target"] or ""
    if decision!="auto":
        if target and target not in items:
            return "unknown","","Plan changed. Review your previous link.","Low"
        return decision,target,"Your correction","Manual"
    if any(is_break(item)
            and any(a<=clock<b for a,b in item["windows"]) for item in items.values()):
        return "break","","Scheduled break in timetable","High"
    if row["idle"]:
        return "unknown","","No recent input. Passive activity is possible.","Low"
    if row["progress"]!="done" or not row["summary"]:
        return "unknown","","Processing "+(row["progress"] or "unavailable"),"None"
    if "confidence" in row.keys() and row["confidence"]=="Low":
        return "unknown","","Low confidence. Review the screenshot in Timeline.","Low"
    words = terms(row["summary"])
    if row["summary"] in ("No usable text detected.","Activity unclear."):
        return "unknown","","No clear observation","None"
    options = []
    activity = screen_sessions.topics(row["summary"])
    for key,item in items.items():
        overlap = words & item["words"]
        semantic = screen_sessions.relationship(activity,item.get("topics",()))
        if not overlap and not semantic:
            continue
        timed = any(a<=clock<b for a,b in item["windows"])
        in_scope = timed or not item["windows"]
        title_hit = bool(item["title_words"] & overlap)
        strong = in_scope and title_hit and (len(overlap)>=2 or
                 (timed and max(map(len,overlap))>=5))
        rank = (strong,timed,title_hit,len(overlap),bool(semantic),item["kind"]=="Task")
        reason = ", ".join(sorted(overlap)[:5])
        if semantic:
            reason = " · ".join(filter(None,(reason,semantic)))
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


def snapshot(archive,day):
    """Keep the most recent observed plan per captured day, without raw descriptions."""
    items = plans([day])[day]
    payload = json.dumps(items,default=sorted,sort_keys=True)
    with archive.transaction() as conn:
        conn.execute("""INSERT INTO day_plans SELECT ?,unixepoch(),?
            WHERE EXISTS(SELECT 1 FROM captures WHERE date(utc/1000+offset_minutes*60,'unixepoch')=?)
            ON CONFLICT(day) DO UPDATE SET recorded=excluded.recorded,payload=excluded.payload
            WHERE day_plans.payload!=excluded.payload""",(day.isoformat(),payload,day.isoformat()))


def learned_links(conn,end):
    links = defaultdict(list)
    for app,summary,slot,utc,decision,target in conn.execute("""
        SELECT c.app,s.summary,c.slot,c.utc,r.decision,r.target FROM alignment_reviews r
        JOIN captures c ON c.id=r.capture JOIN sessions s ON s.id=c.id
        WHERE c.utc<? AND c.state='stored' ORDER BY c.utc""",(end,)):
        links[app,summary].append((utc,slot,target if decision=="aligned" else ""))
    return links


def suggestion(row,items,links):
    prior = [(slot,target) for utc,slot,target in links.get((row["app"],row["summary"]),())
             if utc<row["utc"] and slot!=row["slot"]]
    if len(prior)>=2 and prior[-1][1] in items and prior[-1][1]==prior[-2][1] and prior[-1][0]!=prior[-2][0]:
        return prior[-1][1]
    return ""


def ratio(a,b):
    return round(100*a/b) if b else None


def grade(days,enabled):
    tasks,agendas = {},set()
    agenda_hits = set()
    reliable = aligned = classified = observed = scheduled = covered = adherent = pairs = sustained = 0
    for d in days:
        if d["day"]>date.today():
            d.pop("_samples")
            continue
        for plan in d["plans"]:
            if plan["kind"]=="Task":
                tasks[plan["id"]] = plan["complete"]
            elif plan["kind"]=="Agenda":
                agendas.add(plan["id"])
                if plan["actual"]:
                    agenda_hits.add(plan["id"])
        m = d["minutes"]
        scheduled += m["planned"]-m["exclude"]-m["break"]
        covered += m["planned"]-m["missing"]-m["exclude"]-m["break"]
        adherent += d["adherent"]
        previous = None
        for tick,state,focus,confirmed in sorted(d.pop("_samples")):
            if state in ("break","exclude"):
                previous = None
                continue
            observed += 1
            classified += state!="unknown"
            reliable += confirmed and state!="unknown"
            aligned += state=="aligned"
            if previous and tick-previous[0]==300:
                pairs += 1
                sustained += bool(focus and focus==previous[1])
            previous = tick,focus
    metrics = [
        ("Task execution",30,ratio(sum(tasks.values()),len(tasks)),f"{sum(tasks.values())} of {len(tasks)} planned tasks completed"),
        ("Plan alignment",25,ratio(aligned,observed),f"{aligned} of {observed} work samples matched"),
        ("Schedule adherence",20,ratio(adherent,covered),f"{adherent} of {covered} observed scheduled minutes on target"),
        ("Focus consistency",15,ratio(sustained,pairs),f"{sustained} of {pairs} adjacent pairs stayed on the same productive activity"),
        ("Agenda progress",10,ratio(len(agenda_hits),len(agendas)),f"{len(agenda_hits)} of {len(agendas)} agendas with matched time"),
    ]
    weight = sum(w for _,w,v,_ in metrics if v is not None)
    reason = ""
    if not enabled:
        reason = "Scoring is paused. Enable it for this session to see the weighted score."
    elif observed<3:
        reason = "At least three automatic work observations are needed."
    elif scheduled and covered*2<scheduled:
        reason = "Less than half of elapsed planned time has evidence."
    elif classified*2<observed:
        reason = "Review unresolved activity until at least half of the observations are classified."
    score = None if reason else round(sum(w*v for _,w,v,_ in metrics if v is not None)/weight)
    return dict(score=score,reason=reason,confidence=ratio(classified,observed),observed=observed,
                reliable=reliable,metrics=[dict(name=n,weight=w,value=v,detail=t) for n,w,v,t in metrics])


def report(archive,day,week,enabled,include_sessions=False,observe=None):
    first = day-timedelta(days=day.weekday()) if week else day
    days = [first+timedelta(days=i) for i in range(7 if week else 1)]
    by_day = plans(days)
    start = int(datetime.combine(first,datetime.min.time(),timezone.utc).timestamp()*1000)
    with archive.lock:
        saved = dict(archive.db.execute("SELECT day,payload FROM day_plans WHERE day BETWEEN ? AND ?",
                                        (first.isoformat(),days[-1].isoformat())))
        links = learned_links(archive.db,start+(len(days)+1)*86400000)
        rows = archive.db.execute("""SELECT c.id,c.utc,c.offset_minutes,c.slot,c.app,c.display,
            s.summary,o.confidence,p.state AS progress,r.decision,r.target,i.role,i.idle FROM captures c
            LEFT JOIN capture_info i ON i.capture=c.id
            LEFT JOIN observations o ON o.capture=c.id LEFT JOIN sessions s ON s.id=c.id LEFT JOIN processing p ON p.capture=c.id
            LEFT JOIN alignment_reviews r ON r.capture=c.id
            WHERE c.state='stored' AND c.utc>=? AND c.utc<? ORDER BY c.utc DESC""",
            (start-86400000,start+(len(days)+1)*86400000)).fetchall()
    counts = dict.fromkeys(("aligned","productive","break","off","unknown","exclude"),0)
    output = []
    for d in days:
        items = by_day[d]
        frozen = d<date.today() and d.isoformat() in saved
        if frozen:
            items = json.loads(saved[d.isoformat()])
            for item in items.values():
                for field in ("words","title_words"):
                    item[field] = set(item[field])
        breaks = {m for item in items.values() if is_break(item)
                  for a,b in item["windows"] for m in range(a,b)}
        planned = {m for item in items.values()
                   for a,b in item["windows"] for m in range(a,b)}
        now = datetime.now()
        if d>=now.date():
            planned = {m for m in planned if d==now.date() and m<minute(now)}
        actual = defaultdict(set)
        adherence = set()
        samples = []
        periods = {}
        buckets = {}
        evidence = []
        for row in rows:
            stamp = datetime.fromtimestamp(row["utc"]/1000+row["offset_minutes"]*60,timezone.utc)
            if stamp.date()!=d:
                continue
            clock = minute(stamp)
            state,key,reason,confidence = assess(row,items,clock)
            if (state=="unknown" and not row["decision"] and not row["idle"] and row["progress"]=="done"
                    and row["confidence"]!="Low" and row["summary"]):
                learned = suggestion(row,items,links)
                if learned:
                    key,reason,confidence = learned,"Suggested by two prior reviews for this app and observation","Low"
            manual = row["slot"].startswith("manual-")
            period = periods.setdefault(row["slot"],[])
            period.append((state,key,row["role"],confidence=="Manual",clock,manual,row["app"],row["summary"] or "",
                           confidence=="Manual" or (confidence=="High" and row["confidence"] in ("High","Reviewed")),
                           row["id"],row["idle"],row["offset_minutes"],row["progress"],row["confidence"]))
            evidence.append(dict(slot=row["slot"],offset=row["offset_minutes"],quality=row["confidence"],progress=row["progress"],id=row["id"],time=stamp.strftime("%H:%M:%S"),app=row["app"],display=row["display"],
                                 role=row["role"],idle=row["idle"],manual=manual,summary=row["summary"] or "",state=state,
                                 key=key,reason=reason,confidence=confidence,
                                 decision=row["decision"] or "auto",target=row["target"] or ""))
        for slot,period in periods.items():
            included = [entry for entry in period if entry[0]!="exclude"]
            reviewed = [entry for entry in included if entry[3]]
            focused = [entry for entry in included if entry[2]=="active"]
            candidates = reviewed or focused or included
            results = {entry[0] for entry in candidates}
            result = "exclude" if not results else next(iter(results)) if len(results)==1 else "unknown"
            targets = {e[1] for e in candidates if e[1]}
            if result=="aligned" and len(targets)>1:
                result = "unknown"
            counts[result]+=1
            target = next(iter(targets)) if result=="aligned" and targets else ""
            if target:
                items[target]["hits"]+=1
            clock,manual = period[0][4:6]
            if manual or not slot.isdigit():
                continue
            tick = int(slot)
            focus = ""
            if result in ("aligned","productive"):
                names = {next(iter(screen_sessions.topics(e[7])),e[6]) for e in candidates}
                focus = target or (next(iter(names)) if len(names)==1 else "")
            samples.append((tick,result,focus,all(e[8] for e in candidates)))
            elapsed = max(0,min(5,(int(now.timestamp())-tick)//60))
            if observe and candidates and elapsed:
                apps = {e[6] for e in candidates}
                app = next(iter(apps)) if len(apps)==1 else "Multiple displays"
                idle = all(e[10] for e in candidates) and not reviewed and result!="break"
                reliable = all(e[12]=="done" and e[13]!="Low" for e in candidates)
                topics = {next(iter(screen_sessions.topics(e[7])),"") for e in candidates}
                topic = next(iter(topics)) if reliable and len(topics)==1 else ""
                context = target or topic or (app if len(apps)==1 and app!="Desktop" else "")
                observe(d,tick,clock-clock%5,elapsed,"idle" if idle else result,app,
                        context,candidates[0][9],candidates[0][11],
                        items[target]["title"] if target else context,target)
            for m in range(clock-clock%5,min(1440,clock-clock%5+elapsed)):
                if target:
                    actual[target].add(m)
                    if any(a<=m<b for a,b in items[target]["windows"]):
                        adherence.add(m)
                if m in planned:
                    buckets.setdefault(m,set()).add(result)
        for m in breaks & planned:
            buckets.setdefault(m,{"break"})
        # A minute belongs to one time interval, even with simultaneous displays.
        minutes = dict.fromkeys(counts,0)
        for outcomes in buckets.values():
            included = outcomes - {"exclude"}
            result = "exclude" if not included else next(iter(included)) if len(included)==1 else "unknown"
            minutes[result]+=1
        minutes.update(planned=len(planned),missing=len(planned)-len(buckets))
        choices = [dict(estimate=p.get("estimate"),complete=p.get("complete",False),actual=len(actual[p["id"]]),
                        planned=len({m for a,b in p["windows"] for m in range(a,b)}),id=p["id"],title=p["title"],kind=p["kind"],hits=p["hits"],
                        hours=[f"{a//60:02}:{a%60:02}–{b//60:02}:{b%60:02}" for a,b in p["windows"]])
                   for p in items.values()]
        result = dict(day=d,minutes=minutes,plans=choices,evidence=evidence,frozen=frozen,
                      adherent=sum(buckets.get(m)=={"aligned"} for m in adherence),_samples=samples)
        if include_sessions:
            result["sessions"] = screen_sessions.sessions(evidence,choices,int(now.timestamp()))
        output.append(result)
    return dict(enabled=enabled,counts=counts,days=output,**grade(output,enabled))
