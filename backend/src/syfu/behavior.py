"""Read-only behavioral summaries from the same resolved slots as Accountability."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from syfu import accountability, quarters
from syfu.core.db import db


def bucket():
    return dict(sampled=0,productive=0,off=0,unknown=0,idle=0,rest=0,switches=0,deep=0)


def add(bucket,state,n):
    bucket["sampled"] += n
    key = {"aligned":"productive","break":"rest"}.get(state,state)
    bucket[key] += n


def clock(m):
    return f"{m//60:02}:{m%60:02}"


def report(archive,day,minimum):
    monday = day-timedelta(days=day.weekday())
    today = date.today()
    with Session(db) as session:
        templates = quarters.settings(session)
    weeks = []
    hours = [bucket() for _ in range(24)]
    blocks = [bucket() for _ in range(5)]
    apps = defaultdict(bucket)
    tasks = {}
    streaks = []
    distractions = []
    daily = []
    for back in range(3,-1,-1):
        start = monday-timedelta(weeks=back)
        week = dict(bucket(),day=start,days=0)
        weeks.append(week)
        samples = defaultdict(list)

        def observe(d,*sample):
            samples[d].append(sample)

        data = accountability.report(archive,start,True,False,observe=observe)
        for info in data["days"]:
            d = info["day"]
            if d>today:
                continue
            row = dict(bucket(),day=d,frozen=info["frozen"])
            if not back:
                daily.append(row)
                for plan in info["plans"]:
                    if plan["kind"]!="Task":
                        continue
                    task = tasks.setdefault(plan["id"],dict(title=plan["title"],minutes=0,
                        estimate=None,complete=False,day=d))
                    task.update(title=plan["title"],complete=plan["complete"])
                    if plan["estimate"] is not None:
                        task["estimate"] = plan["estimate"]
            if samples[d]:
                week["days"] += 1
            windows = [(accountability.minute(q.start),accountability.minute(q.end))
                       for q in templates.blocks(d)]
            previous = run = distraction = None
            for tick,minute,n,state,app,context,key,offset,label,target in sorted(samples[d]):
                productive = state in ("aligned","productive")
                contiguous = previous and previous[0]+300==tick and previous[1]==offset
                identity = context if state not in ("idle","break") else ""
                switched = bool(contiguous and identity and previous[2] and identity!=previous[2])
                previous = tick,offset,identity
                for dest in (week,row):
                    add(dest,state,n)
                    dest["switches"] += int(switched)
                if not back:
                    add(apps[app],state,n)
                    if switched:
                        apps[app]["switches"] += 1
                    for m in range(minute,min(1440,minute+n)):
                        add(hours[m//60],state,1)
                        q = next((i for i,(a,b) in enumerate(windows) if a<=m<b),4)
                        add(blocks[q],state,1)
                    if target in tasks:
                        tasks[target]["minutes"] += n
                        tasks[target]["day"] = d
                    if state=="off":
                        if not contiguous or not distraction or distraction["app"]!=app:
                            distraction = dict(day=d,start=clock(minute),app=app,minutes=0,id=key)
                            distractions.append(distraction)
                        distraction["minutes"] += n
                    else:
                        distraction = None
                if not productive or not identity:
                    run = None
                    continue
                if not contiguous or not run or run["context"]!=identity:
                    run = dict(day=d,start=clock(minute),minutes=0,id=key,context=identity,title=label)
                before = run["minutes"]
                run["minutes"] += n
                run["end"] = clock(minute+n)
                if run["minutes"]>=minimum:
                    credit = run["minutes"] if before<minimum else n
                    week["deep"] += credit
                    row["deep"] += credit
                    if not back and before<minimum:
                        streaks.append(run)
    return dict(day=monday,end=monday+timedelta(days=6),weeks=weeks,hours=hours,
                blocks=blocks,daily=daily,deep=sorted(streaks,key=lambda r:-r["minutes"]),
                apps=sorted([dict(v,name=k) for k,v in apps.items()],key=lambda r:-r["sampled"]),
                tasks=sorted(tasks.values(),key=lambda r:-r["minutes"]),distractions=distractions)
