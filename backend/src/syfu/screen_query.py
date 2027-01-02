"""Local English timeline filters. No model calls or external search."""
import re
from datetime import date, time, timedelta

from fastapi import HTTPException

HOURS = {"morning":(5,11),"afternoon":(12,16),"evening":(17,20),"night":(21,4)}
CLOCK = r"(\d{1,2}(?::\d\d)?\s*(?:am|pm)?)"
ALIASES = {
    "coding":("code editor","software code","coding","programming","development","vscode","code.exe"),
    "gaming":("gaming","gameplay","game scene","game interface"),
    "design":("figma","design","illustration","graphics canvas"),
    "blender":("blender","3d render","3d modelling"),
    "youtube":("youtube","video player","video page","video tutorial"),
    "email":("gmail","email","outlook","inbox"),
    "leetcode":("leetcode","coding practice"),
    "videos":("video","youtube"),
}


def clock(value):
    t = value.replace(" ","")
    suffix = t[-2:] if t.endswith(("am","pm")) else ""
    hour,_,minute = t.removesuffix(suffix).partition(":")
    h = int(hour)
    if suffix:
        if not 1<=h<=12:
            raise ValueError()
        h = h%12 + (12 if suffix=="pm" else 0)
    return time(h,int(minute or 0))


def interpret(filters):
    f = filters.model_copy()
    q = f.query.casefold().strip(" ?.")
    hints = []
    today = date.today()
    def take(pattern):
        nonlocal q
        found = re.search(r"\b(?:"+pattern+r")\b",q)
        if found:
            q = q[:found.start()]+" "+q[found.end():]
        return found
    if not f.first and not f.last:
        when = take(r"yesterday|today|last night|this week|last week|last \d{1,2} days|(?:last )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)")
        if when:
            name = when[0]
            first = last = today
            if name in ("yesterday","last night"):
                first = last = today-timedelta(days=1)
                if name=="last night":
                    f.start,f.end = time(18),time(23,59)
            elif "week" in name:
                first = today-timedelta(days=today.weekday())
                if name=="last week":
                    last,first = first-timedelta(days=1),first-timedelta(days=7)
            elif name.endswith("days"):
                first = today-timedelta(days=max(0,int(name.split()[1])-1))
            elif name!="today":
                index = "monday tuesday wednesday thursday friday saturday sunday".split().index(name.split()[-1])
                delta = (today.weekday()-index)%7
                first = last = today-timedelta(days=delta or (7 if name.startswith("last ") else 0))
            f.first,f.last = first,last
            hints.append(str(first) if first==last else f"{first} to {last}")
    try:
        span = take(r"(?:between|from) "+CLOCK+r"\s*(?:and|to|-)\s*"+CLOCK)
        part = take("morning|afternoon|evening|night")
        if span:
            f.start,f.end = f.start or clock(span[1]),f.end or clock(span[2])
        elif (at := take("at "+CLOCK)):
            moment = clock(at[1])
            f.start = f.start or moment
            f.end = f.end or (moment if ":" in at[1] else moment.replace(minute=59))
        elif part:
            a,b = HOURS[part[0]]
            f.start,f.end = f.start or time(a),f.end or time(b,59)
        for keyword,field in (("after","start"),("before","end")):
            found = take(keyword+" "+CLOCK)
            if found and not getattr(filters,field):
                setattr(f,field,clock(found[1]))
    except ValueError:
        raise HTTPException(422,"Use a time such as 14:30 or 2 pm.") from None
    if f.start or f.end:
        hints.append(f"{(f.start or time()).strftime('%H:%M')} to {(f.end or time(23,59)).strftime('%H:%M')}")
    if take("bookmarked|bookmarks|starred"):
        f.marked = "starred"
    elif take("annotated|with notes"):
        f.marked = "notes"
    if f.marked:
        hints.append(f.marked)
    display = take(r"(?:monitor|display|screen) (\d+)")
    if display and not f.display:
        f.display = r"\\.\DISPLAY"+display[1]
        hints.append(display[0])
    if take("idle"):
        f.activity = "idle"
    elif take("active"):
        f.activity = "active"
    if f.activity:
        hints.append(f.activity)
    for word,status in (("manual","manual"),("automatic","automatic"),("failed","failed"),("unclear","review")):
        if not f.status and take(word):
            f.status = status
            hints.append(status)
    q = re.sub(r"\b(show|find|give|me|my|all|screenshots?|captures?|frames?|of|for|on|from|the|where|when|was|were|did|i|a|an|in|at|this|during|using|working|watching|playing|with|please)\b"," ",q)
    f.query = " ".join(q.split())
    if f.query:
        hints.append(f.query)
    return f,hints
