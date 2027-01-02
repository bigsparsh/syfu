"""Read-only, local activity memory. Never send archive content to a model."""
import calendar
import http.client
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from syfu import accountability, quarters
from syfu.core.db import db
from syfu.models.project import Project
from syfu.models.task import Task


class Request(BaseModel):
    day: date
    period: Literal["day","week","month"]
    question: str = Field(default="",max_length=400)


def bounds(day,period):
    if not 1900<=day.year<=9998:
        raise HTTPException(422,"Choose a date between 1900 and 9998.")
    if period=="week":
        first = day-timedelta(days=day.weekday())
        return first,first+timedelta(days=6)
    if period=="month":
        return day.replace(day=1),day.replace(day=calendar.monthrange(day.year,day.month)[1])
    return day,day


def duration(n):
    return f"{n//60}h {n%60}m" if n>=60 else f"{n} min"


def intent(question):
    """Prefer predictable routes. Only an unfamiliar question goes to local Ollama."""
    q = question.casefold()
    choices = {"plan":"suggest tomorrow's schedule","delayed":"overdue or postponed tasks",
               "quarter":"quarter performance","time":"time spent on an activity or project",
               "recap":"accomplishments and activity summary"}
    for key,pattern in (("plan",r"tomorrow|plan my day|plan next"),
                        ("delayed",r"procrastinat|delayed|overdue|putting off|postpon|avoiding|behind on"),
                        ("quarter",r"\bq[1-4]\b|quarter"),
                        ("time",r"how (much|long)|spent|spend|minutes|hours|time on"),
                        ("recap",r"accomplish|recap|finish|complete|summary|summari[sz]e|what did")):
        if re.search(pattern,q):
            return key
    client = http.client.HTTPConnection("127.0.0.1",11434,timeout=25)
    try:
        body = dict(model="qwen3:4b",stream=False,think=False,options=dict(temperature=0,num_predict=48),
                    format=dict(type="object",properties={"tool":dict(type="string",enum=list(choices))},
                                required=["tool"],additionalProperties=False),
                    messages=[dict(role="system",content="Choose one read-only question category. "+json.dumps(choices)),
                              dict(role="user",content=question)])
        client.request("POST","/api/chat",json.dumps(body),{"Content-Type":"application/json"})
        result = json.loads(client.getresponse().read(65536))
        tool = json.loads(result["message"]["content"])["tool"]
        if tool in choices:
            return tool
    except (OSError,ValueError,TypeError,KeyError,http.client.HTTPException):
        pass
    finally:
        client.close()
    return "recap"


def period_for(req,tool):
    q,today = req.question.casefold(),date.today()
    if "yesterday" in q:
        return today-timedelta(days=1),"day"
    if "today" in q:
        return today,"day"
    if "last week" in q:
        return today-timedelta(days=7),"week"
    if "last month" in q:
        return today.replace(day=1)-timedelta(days=1),"month"
    if "this week" in q:
        return today,"week"
    if "this month" in q:
        return today,"month"
    if tool=="plan":
        return today,"month"
    return req.day,req.period


def tomorrow(session,config,open_tasks,hours):
    day = date.today()+timedelta(days=1)
    slots = quarters.fixed(session,day)
    busy = quarters.intervals(day,slots)
    assigned = {k for slot in slots for k in slot.task_ids}
    quarters.reserve(session,day,datetime.combine(day,datetime.min.time()),busy,assigned)
    available = []
    for block in config.blocks(day):
        for left,right in quarters.gaps(datetime.combine(day,block.start),datetime.combine(day,block.end),sorted(busy)):
            while left<right:
                if right-left>=timedelta(minutes=15):
                    available.append((hours[left.hour],left,right))
                left += timedelta(minutes=15)
    proposed = []
    for task in open_tasks:
        if task.id in assigned or (task.assocDate and task.assocDate.date()>day):
            continue
        length = timedelta(minutes=min(60,max(5,task.minutes)))
        for _,left,right in sorted(available,key=lambda x:(-x[0],x[1])):
            end = left+length
            if end>right or any(left<b and end>a for a,b in busy):
                continue
            busy.append((left,end))
            proposed.append(f"{left:%H:%M}–{end:%H:%M}  {task.title}")
            break
        if len(proposed)==4:
            break
    if not proposed:
        return "No suitable free blocks for unassigned open tasks tomorrow. Existing commitments were left in place."
    basis = "recent productive hours" if hours else "available time because there is no productive history"
    return "Draft for "+day.isoformat()+" using "+basis+". No changes saved.\n"+"\n".join(sorted(proposed))


def consolidate(archive,req,allowed):
    question = req.question.strip()
    tool = intent(question) if question else "recap"
    day,period = period_for(req,tool)
    first,last = bounds(day,period)
    if tool=="plan":
        last = date.today()
        first = last-timedelta(days=27)
    until = min(last,date.today())
    if not allowed():
        raise HTTPException(403,"Activity memory access is off.")
    daily = {}
    groups = defaultdict(Counter)
    hours,activities = Counter(),Counter()
    sources = {}
    frames = []
    mentions = []
    goal_days,goal_hits = Counter(),Counter()
    frozen = 0
    with Session(db) as session:
        config = quarters.settings(session)
        projects = {str(k):v for k,v in session.execute(select(Project.id,Project.title))}
        tasks = list(session.scalars(select(Task)))
        project_of = {"Task:"+str(t.id):projects.get(str(t.project_id),"") for t in tasks}
        completed = sorted((t for t in tasks if t.completed and t.completedAt and
                            first<=t.completedAt.date()<=until),key=lambda t:t.completedAt,reverse=True)
        pending = sorted((t for t in tasks if not t.completed),
                         key=lambda t:(t.deadline or datetime.max,t.assocDate or datetime.max,t.title))
        done = [dict(title=t.title,day=t.completedAt.date()) for t in completed]
        def observe(d,tick,minute,n,state,app,context,key,offset,label,target):
            if d<first or d>until:
                return
            row = daily.setdefault(d,Counter())
            row["sampled"] += n
            row[state] += n
            productive = state in ("aligned","productive")
            if productive:
                row["work"] += n
                hours[minute//60] += n
            block = next((i for i,x in enumerate(config.blocks(d),1)
                          if accountability.minute(x.start)<=minute<accountability.minute(x.end)),0)
            if block:
                bucket = groups[block]
                bucket[state] += n
                bucket["total"] += n
                bucket["work"] += n if productive else 0
                bucket["days:"+str(d)] = 1
            if state=="unknown":
                mentions.append((key,n))
            if state in ("idle","unknown","break"):
                return
            name = label or app or "Unspecified"
            project = project_of.get(target,"")
            if productive:
                activities[name] += n
                sources.setdefault(name,key)
            frames.append((name,project,app,n,key,target,state))
        summaries = {}
        cursor = first
        while cursor<=until:
            if not allowed():
                raise HTTPException(403,"Activity memory access was revoked.")
            data = accountability.report(archive,cursor,True,False,observe=observe)
            for item in data["days"]:
                if first<=item["day"]<=until:
                    frozen += int(item["frozen"])
                    for plan in item["plans"]:
                        if plan["kind"]=="Quarter":
                            q = int(plan["id"].rsplit("-",1)[1])+1
                            goal_days[q] += 1
                            goal_hits[q] += int(plan["actual"]>0)
                    if tool=="time":
                        summaries.update({e["id"]:e["summary"].casefold() for e in item["evidence"]
                                          if e["progress"]=="done" and e["quality"]!="Low"})
            cursor += timedelta(days=7)
        totals = sum(daily.values(),Counter())
        linked = Counter()
        for _,_,_,n,_,target,state in frames:
            if target and state=="aligned":
                linked[target] += n
        delayed = [dict(title=t.title,due=t.deadline.date(),minutes=linked["Task:"+str(t.id)])
                   for t in pending if t.deadline and t.deadline<datetime.now() and
                   t.deadline.date()<=until]
        quarter_rows = [dict(name=f"Q{i}",total=groups[i]["total"],work=groups[i]["work"],
                        idle=groups[i]["idle"],off=groups[i]["off"],unknown=groups[i]["unknown"],
                        days=sum(k.startswith("days:") for k in groups[i])) for i in range(1,5)]
        answer = (f"{len(done)} recorded task completions. "+(f"{duration(totals['work'])} of "
                  f"{duration(totals['sampled'])} sampled time was matched or marked productive."
                  if totals["sampled"] else "No elapsed automatic samples for this period."))
        evidence = []
        if tool=="recap":
            if done:
                answer += "\nCompleted: "+", ".join(x["title"] for x in done[:6])+"."
            if activities:
                answer += "\nMost time: "+", ".join(f"{k} ({duration(v)})" for k,v in activities.most_common(3))+"."
                evidence = [sources[k] for k,_ in activities.most_common(3)]
        elif tool=="time":
            ignore = set("how much long did have spend spent time hours minutes this last week month yesterday today developing working doing project during".split())
            tokens = accountability.terms(question)-ignore
            names = [name for name in projects.values() if name.casefold() in question.casefold()]
            if names:
                tokens = {max(names,key=len).casefold()}
            matches = [(name,n,key) for name,project,app,n,key,_,state in frames
                       if state!="off" and any(t in (name+" "+project+" "+app).casefold() for t in tokens)]
            by_name = Counter()
            for name,n,key in matches:
                by_name[name] += n
            if matches:
                answer = duration(sum(by_name.values()))+" matched across "+str(len(matches))+" observations. "+", ".join(
                    f"{k} ({duration(v)})" for k,v in by_name.most_common(4))+"."
                evidence = [key for _,_,key in matches[:3]]
            elif tokens:
                answer = "No attributed time matched those terms. Unlinked or unresolved activity may be missing."
            else:
                answer = "Total productive time: "+duration(totals["work"])+". Ask about a specific task or project to narrow this down."
            visible = [(key,n) for key,n in mentions if any(t in summaries.get(key,"") for t in tokens)]
            if visible:
                answer += "\nAn additional "+duration(sum(n for _,n in visible))+" contained related references without a plan match. This is excluded from attributed time."
                evidence += [key for key,_ in visible[:max(0,3-len(evidence))]]
        elif tool=="quarter":
            found = re.search(r"\bq([1-4])\b",question,re.I)
            rows = [quarter_rows[int(found[1])-1]] if found else quarter_rows
            answer = "\n".join(f"{r['name']} · {r['days']} sampled days · {duration(r['work'])} productive, "
                     f"{duration(r['off'])} confirmed distractions, {duration(r['idle'])} idle and "
                     f"{duration(r['unknown'])} unresolved." for r in rows)
            for r in rows:
                i = int(r["name"][1])
                if goal_days[i]:
                    answer += f"\n{r['name']} had direct goal matches on {goal_hits[i]} of {goal_days[i]} goal days."
                elif found:
                    answer += "\nNo saved quarter goals for these dates."
                if found and r["total"]:
                    label = max(("idle","off","unknown"),key=lambda k:r[k])
                    if r[label]:
                        cause = {"idle":"idle time","off":"confirmed distractions","unknown":"unresolved activity"}[label]
                        answer += f" Largest gap to review: {cause} ({duration(r[label])})."
            answer += "\nThese patterns cannot establish why a goal was missed."
        elif tool=="delayed":
            answer = "Open tasks overdue as of today with deadlines through this period. A missing match does not establish avoidance.\n"
            answer += "\n".join(f"{t['title']} · due {t['due']} · {duration(t['minutes'])} linked" for t in delayed[:8]) or "No overdue tasks found."
        elif tool=="plan":
            answer = tomorrow(session,config,pending,hours)
    if not allowed():
        raise HTTPException(403,"Activity memory access was revoked.")
    return dict(first=first,last=last,period=period,tool=tool,answer=answer,evidence=evidence,
                work=totals["work"],sampled=totals["sampled"],unknown=totals["unknown"],
                days=len(daily),frozen=frozen,completed=done,delayed=delayed,quarters=quarter_rows,
                activities=[dict(name=k,minutes=v,id=sources[k]) for k,v in activities.most_common(12)],
                history=[dict(day=d,work=v["work"],sampled=v["sampled"]) for d,v in sorted(daily.items())])
