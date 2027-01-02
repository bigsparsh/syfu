"""Local-only archive browsing. OCR matching stays within the private archive."""
from datetime import date, datetime, time, timezone
from typing import Literal
from syfu import screen_query, screen_sessions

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
    status: Literal["","done","queued","failed","incomplete","gap","manual","automatic","review","reviewed"] = ""
    natural: bool = False
    marked: Literal["","starred","notes"] = ""
    activity: Literal["","idle","active"] = ""
    ocr: bool = False
    scope: Literal["all","context","raw"] = "all"
    grouped: bool = True
    oldest: bool = False
    page: int = Field(default=0,ge=0)


def timeline(archive, filters):
    hints = []
    if filters.natural and filters.scope!="raw":
        filters,hints = screen_query.interpret(filters)
    if filters.first and filters.last and filters.first>filters.last:
        raise HTTPException(422,"Choose an end date on or after the start date.")
    order = "ASC" if filters.oldest else "DESC"
    day = "date(c.utc/1000+c.offset_minutes*60,'unixepoch')"
    where = []
    gaps = ["result NOT IN ('Saved','Writing')"]
    args = {}
    for field,op in (("first",">="),("last","<=")):
        value = getattr(filters,field)
        if value:
            args[field] = value.isoformat()
            where.append(f"{day}{op}:{field}")
            gaps.append(f"date(slot,'unixepoch','localtime'){op}:{field}")
    if filters.display:
        args["display"] = filters.display
        where.append("c.display=:display")
        gaps.append("display=:display")
    if filters.app:
        args["app"] = filters.app
        where.append("c.app=:app")
        gaps.append("0")
    if filters.scope=="raw":
        where.append("EXISTS (SELECT 1 FROM frame_text WHERE capture=c.id AND length(body)>0)")
        gaps.append("0")
    elif filters.scope=="context":
        where.append("s.summary IS NOT NULL")
        gaps.append("0")
    if filters.status=="gap":
        where.append("0")
    elif filters.status:
        gaps.append("0")
    if filters.marked:
        where.append("m.starred=1" if filters.marked=="starred" else "length(m.note)>0")
        gaps.append("0")
    if filters.activity:
        where.append("i.idle=1" if filters.activity=="idle" else "i.idle=0")
        gaps.append("0")
    terms = filters.query.casefold().split()
    alternatives = [screen_query.ALIASES.get(t,(t,)) if filters.natural and filters.scope!="raw" else (t,) for t in terms]
    # IDs are hexadecimal. Leave short fragments, dates and status words to
    # the exact substring check so the index never removes a valid match.
    if getattr(archive,"indexed_search",False) and not filters.ocr and not filters.natural and filters.scope!="raw":
        metadata = "manual automatic waiting running deferred queued done incomplete failed"
        indexed = [t for t in terms if len(t)>=3 and t.isascii() and t.isalpha()
                   and t not in metadata and any(ch>"f" for ch in t)]
        if indexed:
            args["phrase"] = " AND ".join('"'+t+'"' for t in indexed)
            where.append("(m.note IS NOT NULL OR c.rowid IN (SELECT rowid FROM screen_terms WHERE screen_terms MATCH :phrase))")
    query = f"""
        WITH entries AS (
          SELECT c.id,c.utc,c.display,c.app,c.offset_minutes,c.digest,
            datetime(c.utc/1000+c.offset_minutes*60,'unixepoch') AS stamp,
            CASE WHEN c.slot LIKE 'manual-%' THEN 'manual' ELSE 'automatic' END AS mode,
            CASE WHEN c.state='stored' THEN p.state ELSE 'incomplete' END AS status,
            coalesce(s.summary,'') AS summary,o.confidence,o.source,o.reason,m.starred,coalesce(m.note,'') AS note
          FROM captures c LEFT JOIN processing p ON p.capture=c.id
          LEFT JOIN frame_marks m ON m.capture=c.id LEFT JOIN capture_info i ON i.capture=c.id
          LEFT JOIN observations o ON o.capture=c.id LEFT JOIN sessions s ON s.id=c.id WHERE {" AND ".join(where) or "1"}
          UNION ALL
          SELECT '',slot*1000,display,'',NULL,NULL,datetime(slot,'unixepoch','localtime'),
            '','gap',result,NULL,NULL,NULL,NULL,'' FROM ticks WHERE {" AND ".join(gaps)}
        ) SELECT * FROM entries WHERE 1"""
    if filters.status in ("review","reviewed"):
        args["level"] = "Low" if filters.status=="review" else "Reviewed"
        query += " AND confidence=:level AND status='done'"
    elif filters.status=="queued":
        query += " AND status IN ('waiting','running','deferred','queued')"
    elif filters.status:
        query += " AND (status=:status OR mode=:status)"
        args["status"] = filters.status
    times = []
    for name,op in (("start",">="),("end","<=")):
        value = getattr(filters,name)
        if value:
            args[name] = value.isoformat()
            times.append(f"(substr(stamp,12,5)||':00'){op}:{name}")
    if times:
        overnight = filters.start and filters.end and filters.start>filters.end
        query += " AND ("+(" OR " if overnight else " AND ").join(times)+")"
    if terms:
        raw = "coalesce((SELECT body FROM frame_text WHERE capture=entries.id),'')"
        fields = """app||' '||mode||' '||coalesce(status,'')||' '||
            summary||' '||display||' '||substr(stamp,1,16)||':00 '||note||' '||id"""
        if filters.scope=="raw":
            fields = raw
        elif filters.scope=="context":
            fields = "summary"
        elif filters.ocr:
            fields += "||' '||"+raw
        query += f" AND contains_terms({fields})"
    with archive.lock:
        db = archive.db
        if terms:
            def contains_terms(text):
                folded = text.casefold()
                return all(any(term in folded for term in group) for group in alternatives)
            db.create_function("contains_terms",1,contains_terms)
        try:
            result = _page(db,query,args,order,filters)
            result.update(terms=terms,hints=hints,textEnabled=archive.settings(5).get("enabled",False) if hasattr(archive,"settings") else False,
                indexed=db.execute("SELECT count(*) FROM frame_text").fetchone()[0],
                pending=db.execute("SELECT count(*) FROM text_queue WHERE failed=0").fetchone()[0],
                failed=db.execute("SELECT count(*) FROM text_queue WHERE failed=1").fetchone()[0])
            return result
        finally:
            if terms:
                db.create_function("contains_terms",1,None)


def _page(db,query,args,order,filters):
    size = 24
    total = db.execute("SELECT count(*) FROM captures").fetchone()[0]
    apps = sorted((r[0] for r in db.execute("SELECT DISTINCT app FROM captures")),key=str.casefold)
    displays = [r[0] for r in db.execute("""SELECT display FROM captures UNION SELECT display
        FROM ticks WHERE result NOT IN ('Saved','Writing') ORDER BY display""")]
    ordered = query+f" ORDER BY utc {order},id,display"
    matches = skipped = groups = 0
    page = filters.page
    if not filters.grouped:
        groups,skipped = db.execute("SELECT count(*),count(*) FILTER(WHERE status='gap') FROM ("+query+")",args).fetchone()
        matches = groups-skipped
        page = min(page,max(0,(groups-1)//size))
        ordered += " LIMIT :size OFFSET :skip"
        args.update(size=size,skip=page*size)
    events = []
    last = []
    previous = None
    for row in db.execute(ordered,args):
        day = row["stamp"][:10]
        utc = row["utc"]
        signature = (day,row["offset_minutes"],row["display"],row["app"],row["mode"],
                     row["status"],row["summary"],row["digest"],row["confidence"],row["source"],row["reason"],row["starred"],row["note"])
        if filters.grouped:
            if row["status"]=="gap":
                skipped += 1
            else:
                matches += 1
        if not filters.grouped or signature!=previous or abs(utc-prior)>360000:
            group = dict(day=day,display=row["display"],app=row["app"],mode=row["mode"],
                         confidence=row["confidence"],source=row["source"],reason=row["reason"],
                         starred=bool(row["starred"]),note=row["note"],state=row["status"],summary=row["summary"],items=[])
            if filters.grouped:
                if groups%size==0:
                    last = []
                last.append(group)
                if groups//size==page:
                    events.append(group)
                groups += 1
            else:
                events.append(group)
        group["items"].append(dict(id=row["id"],utc=utc,time=row["stamp"][11:]))
        previous,prior = signature,utc
    pages = max(1,(groups+size-1)//size)
    return dict(events=events or last,page=min(page,pages-1),pages=pages,
                matches=matches,skipped=skipped,total=total,apps=apps,displays=displays)


def filmstrip(archive,day=None):
    """Build one time axis across monitors, independently of gallery pagination."""
    local_day = "date(utc/1000 + offset_minutes*60,'unixepoch')"
    with archive.lock:
        days = [r[0] for r in archive.db.execute(
            f"SELECT DISTINCT {local_day} AS d FROM captures ORDER BY d DESC")]
        selected = day.isoformat() if day else days[0] if days else date.today().isoformat()
        rows = archive.db.execute(f"""
            SELECT c.id,c.utc,c.offset_minutes,c.display,c.app,c.slot,c.state,s.summary,i.role,i.idle,o.confidence,o.source,o.reason,m.starred,m.note
            FROM captures c LEFT JOIN frame_marks m ON m.capture=c.id LEFT JOIN sessions s ON s.id=c.id
            LEFT JOIN capture_info i ON i.capture=c.id LEFT JOIN observations o ON o.capture=c.id
            WHERE {local_day}=? ORDER BY c.utc,c.id""",(selected,)).fetchall()
        gaps = archive.db.execute("""SELECT slot,display,result FROM ticks
            WHERE result NOT IN ('Saved','Writing')
              AND date(slot,'unixepoch','localtime')=? ORDER BY slot""",(selected,)).fetchall()

    moments = {}
    previous = None
    displays = set()
    for row in rows:
        display,slot,utc = row["display"],row["slot"],row["utc"]
        displays.add(display)
        manual = slot.startswith("manual-")
        # Older manual captures had one random slot ID per monitor.
        if manual and not slot.startswith("manual-batch-"):
            if previous and utc-previous["utc"]<=2000 and display not in previous["frames"]:
                slot = previous["key"]
        stamp = utc if manual else int(slot)*1000
        group = moments.setdefault(slot,dict(key=slot,utc=stamp,offset=row["offset_minutes"],
                                             manual=manual,frames={}))
        group["frames"][display] = dict(id=row["id"],app=row["app"],starred=bool(row["starred"]),note=row["note"] or "",
                                        label="Idle" if row["idle"] else next(iter(screen_sessions.topics(row["summary"] or "")),row["app"]),
                                        confidence=row["confidence"],source=row["source"],reason=row["reason"],role=row["role"],idle=row["idle"],summary=row["summary"] or "",
                                        missing=row["state"]!="stored")
        previous = group if manual and not slot.startswith("manual-batch-") else None
    for gap in gaps:
        display,slot = gap["display"],gap["slot"]
        displays.add(display)
        group = moments.setdefault(str(slot),dict(key=str(slot),utc=slot*1000,manual=False,
            offset=int(datetime.fromtimestamp(slot).astimezone().utcoffset().total_seconds()/60),frames={}))
        group["frames"].setdefault(display,dict(id="",missing=True,app="",summary=gap["result"]))
    items = sorted(moments.values(),key=lambda row:row["utc"])
    for group in items:
        stamp = datetime.fromtimestamp(group["utc"]/1000+group["offset"]*60,timezone.utc)
        group["clock"] = stamp.strftime("%H:%M:%S")
    return dict(day=selected,days=days,displays=sorted(displays),items=items)
