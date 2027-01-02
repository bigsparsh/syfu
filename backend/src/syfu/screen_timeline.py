"""Local-only archive browsing. Never search OCR text or decrypt images here."""
from datetime import date, datetime, time, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field


class Filters(BaseModel):
    query: str = Field(default="",max_length=180)
    display: str = Field(default="",max_length=100)
    app: str = Field(default="",max_length=512)
    first: date | None = None
    last: date | None = None
    start: time | None = None
    end: time | None = None
    status: Literal["","done","queued","failed","incomplete","gap","manual","automatic"] = ""
    grouped: bool = True
    oldest: bool = False
    page: int = Field(default=0,ge=0)


def timeline(archive, filters):
    if filters.first and filters.last and filters.first>filters.last:
        raise HTTPException(422,"Choose an end date on or after the start date.")
    with archive.lock:
        frames = archive.db.execute("""
            SELECT c.id,c.utc,c.offset_minutes,c.display,c.app,c.state,c.slot,c.digest,
                   p.state AS progress,s.summary
            FROM captures c LEFT JOIN processing p ON p.capture=c.id
            LEFT JOIN summaries s ON s.capture=c.id
        """).fetchall()
        gaps = archive.db.execute("""SELECT slot*1000 AS utc,display,result FROM ticks
            WHERE result NOT IN ('Saved','Writing')""").fetchall()
    terms = filters.query.casefold().split()
    apps = sorted({f["app"] for f in frames},key=str.casefold)
    displays = sorted({r["display"] for r in [*frames,*gaps]})
    events = []
    matches = skipped = 0
    previous = None
    for row in sorted([*frames,*gaps],key=lambda r:r["utc"],reverse=not filters.oldest):
        if filters.display and filters.display!=row["display"]:
            continue
        gap = "result" in row.keys()
        utc = row["utc"]
        offset = (int(datetime.fromtimestamp(utc/1000).astimezone().utcoffset().total_seconds()/60)
                  if gap else row["offset_minutes"])
        stamp = datetime.fromtimestamp(utc/1000+offset*60,timezone.utc)
        day,clock = stamp.date(),stamp.time().replace(second=0,microsecond=0)
        if filters.first and day<filters.first or filters.last and day>filters.last:
            continue
        if filters.start and filters.end and filters.start>filters.end:
            if filters.end<clock<filters.start:
                continue
        elif filters.start and clock<filters.start or filters.end and clock>filters.end:
            continue
        app = "" if gap else row["app"]
        mode = "" if gap else "manual" if row["slot"].startswith("manual-") else "automatic"
        state = "gap" if gap else row["progress"] if row["state"]=="stored" else "incomplete"
        summary = row["result"] if gap else row["summary"] or ""
        searchable = " ".join((app,mode,state or "",summary,row["display"],str(day),str(clock),
                               "" if gap else row["id"])).casefold()
        if (filters.app and filters.app!=app or
                filters.status and filters.status not in (state,mode) and
                not (filters.status=="queued" and state in ("deferred","waiting","running")) or
                not all(word in searchable for word in terms)):
            previous = None
            continue
        signature = (day,offset,row["display"],app,mode,state,summary,None if gap else row["digest"])
        if (filters.grouped and signature==previous and
                abs(utc-events[-1]["items"][-1]["utc"])<=360000):
            group = events[-1]
        else:
            group = dict(day=str(day),display=row["display"],app=app,mode=mode,state=state,
                         summary=summary,items=[])
            events.append(group)
        group["items"].append(dict(id="" if gap else row["id"],utc=utc,time=stamp.strftime("%H:%M:%S")))
        previous = signature
        if gap:
            skipped += 1
        else:
            matches += 1
    size = 24
    pages = max(1,(len(events)+size-1)//size)
    page = min(filters.page,pages-1)
    return dict(events=events[page*size:(page+1)*size],page=page,pages=pages,
                matches=matches,skipped=skipped,total=len(frames),apps=apps,displays=displays)
