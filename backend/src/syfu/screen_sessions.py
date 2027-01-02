"""Derive local activity sessions from sanitized observations and reviewed plan links."""
import re

# Ordered from specific to broad. Only fixed categories are inferred.
TOPICS = {
    "Coding practice": r"leet\s*code|hackerrank|codeforces|coding (challenge|practice|problem)s?|competitive programming|data structures|algorithm practice|dsa",
    "Interview preparation": r"(technical |coding |job )?interview (prep|preparation|practice)|prepar(e|ing) for (a |an |the )?(technical |coding )?interview|mock interviews?",
    "OCR & recognition": r"ocr|optical character recognition|text recognition|screen recognition",
    "Screen capture": r"screen capture|screenshot(s| timeline)?|screen privacy",
    "3D modelling": r"blender|3d (model\w*|render\w*|scene)|mesh|sculpting|material preview",
    "Interface design": r"figma|wireframes?|ui|ux|interface design|product design|design canvas|prototyping",
    "Video editing": r"video editing|media editing|premiere pro|davinci resolve|edit (a )?video",
    "Data analysis": r"charts?|data visualization|data analysis|spreadsheets?|excel|dashboards?|google sheets",
    "Diagramming": r"diagrams?|flowcharts?|mind maps?",
    "Debugging": r"debug\w*|bug fix(es)?|fix (a )?bug|troubleshooting",
    "Development": r"syfu development|software (code|development|engineering)|coding|programming|code (changes|editor|review)|github|visual studio code|pull requests?|development|coding assistant",
    "Planning": r"tasks?|agenda(s)?|calendars?|scheduling|timetable|planning|project management",
    "Email": r"gmail|e-?mails?|outlook|inbox",
    "Gaming": r"game(play|s)?|gaming",
    "Learning": r"tutorials?|stud(y|ying)|education|learning|online course|lectures?",
    "Video": r"youtube|video(s| player)?|video playback",
    "Research": r"research(ing)?|search results|technical documentation",
    "Writing": r"writing|documents?|google docs|drafting",
    "Communication": r"chatgpt|codex|conversations?|messag\w*|meetings?|communication",
}
PATTERNS = [(name,re.compile(r"\b(?:"+pattern+r")\b",re.I)) for name,pattern in TOPICS.items()]
RELATED = {
    "Coding practice": {"Interview preparation","Development"},
    "Debugging": {"Development"},
    "OCR & recognition": {"Screen capture"},
    "Diagramming": {"Interface design"},
    "Email": {"Communication"},
}
# These pairs can describe a single workflow even as the visible tools change.
FAMILIES = {"Debugging":"Development","Interview preparation":"Coding practice",
            "Screen capture":"OCR & recognition","Diagramming":"Interface design"}


def topics(text):
    return tuple(name for name,pattern in PATTERNS if pattern.search(text))


def relationship(activity, goals):
    if not activity:
        return ""
    main = activity[0]
    if main in goals:
        return "Shared topic · "+main
    related = RELATED.get(main,set()).intersection(goals)
    return main+" may support "+sorted(related)[0] if related else ""


def clock(value):
    return f"{value//60:02}:{value%60:02}"


def sessions(evidence, plans, elapsed):
    """Count each automatic slot once. Manual stills carry no inferred time."""
    titles = {p["id"]:p["title"] for p in plans}
    slots = {}
    for e in evidence:
        if not e["manual"] and e["slot"].isdigit():
            slots.setdefault(e["slot"],[]).append(e)
    groups = []
    previous = None
    for slot,rows in sorted(slots.items(),key=lambda pair:int(pair[0])):
        tick = int(slot)
        offset = rows[0]["offset"]
        minute = (tick//60+offset)%1440
        length = max(0,min(5,1440-minute,(elapsed-tick)//60))
        included = [e for e in rows if e["decision"]!="exclude"]
        chosen = ([e for e in included if e["decision"]!="auto"] or
                  [e for e in included if e["role"]=="active"] or included)
        if not chosen:
            previous = None
            continue
        def describe(e):
            if e["decision"]=="productive":
                return "Productive unplanned work"
            if e["decision"]=="break":
                return "Planned break"
            if e["decision"]=="off":
                return "Off plan"
            if e["decision"]=="unknown":
                return "Unresolved"
            if e["decision"]=="aligned" and e["key"]:
                return titles.get(e["key"],"Unresolved")
            if e["idle"]:
                return "Idle"
            if (e["progress"]!="done" or e["quality"]=="Low" or not e["summary"]
                    or e["summary"] in ("Activity unclear.","No usable text detected.")):
                return "Unresolved"
            return next(iter(topics(e["summary"])),e["summary"])
        labels = {describe(e) for e in chosen}
        label = next(iter(labels)) if len(labels)==1 else "Mixed displays"
        uncertain = label in ("Idle","Unresolved","Mixed displays")
        links = {e["key"] for e in chosen if e["key"] in titles}
        key = next(iter(links)) if len(links)==1 and not uncertain else ""
        linked = bool(key and all(e["state"]=="aligned" and e["key"]==key for e in chosen))
        signature = (offset,key,linked,key if linked else FAMILIES.get(label,label))
        if not linked and label in ("Idle","Unresolved","Off plan","Mixed displays"):
            signature += (label,)
        if previous!=(tick-300,signature):
            groups.append(dict(start=clock(minute),minutes=0,labels=[],samples=[],uncertain=uncertain,
                               plan=titles.get(key,""),linked=linked,reason=next(
                               (e["reason"] for e in chosen if key and e["key"]==key),"")))
        group = groups[-1]
        if label not in group["labels"]:
            group["labels"].append(label)
        group["minutes"] += length
        group["end"] = clock(minute+length)
        group["samples"].append(dict(time=clock(minute),id=chosen[0]["id"],frames=rows))
        previous = tick,signature
    return groups
