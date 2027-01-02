"""Screen-specific OCR. Optional private text retention is handled by the screen processor."""
import io
import re

from PIL import Image, ImageOps, ImageStat

from syfu.mail_ocr import recognize


def regions(data, allowed):
    """Split wide desktops before scaling so text from separate windows stays legible."""
    with Image.open(io.BytesIO(data),formats=["PNG","WEBP"]) as frame:
        gray = frame.convert("L")
    width,height = gray.size
    cols = max((width+1599)//1600, 2 if width>=1280 and width>=height*1.4 else 1)
    rows = (height+1599)//1600
    for y in range(rows):
        for x in range(cols):
            if not allowed():
                return
            tile = gray.crop((x*width//cols,y*height//rows,(x+1)*width//cols,(y+1)*height//rows))
            if ImageStat.Stat(tile.resize((64,64))).median[0]<110:
                tile = ImageOps.invert(tile)
            text = recognize(tile)
            if len(text.strip())<24 and allowed():
                alternate = recognize(ImageOps.invert(tile))
                if sum(c.isalnum() for c in alternate)>sum(c.isalnum() for c in text):
                    text = alternate
            if len(text.strip())<24 and allowed() and max(tile.size)<=1600:
                # Small labels can fall below the recognizer's minimum character height.
                enlarged = tile.resize((tile.width*2,tile.height*2),Image.Resampling.LANCZOS)
                alternative = recognize(ImageOps.autocontrast(enlarged))
                if sum(c.isalnum() for c in alternative)>sum(c.isalnum() for c in text):
                    text = alternative
            yield text
    if rows*cols>1 and allowed():
        # Full-width lines that crossed a tile edge may contain the only useful context.
        yield recognize(gray)


# Use visible UI signals even if classification fails. Never copy matched strings to Markdown.
SIGNALS = (
    ("screen capture and privacy settings", (r"screen privacy", r"capture boundaries", r"capture (?:enabled|now)", r"excluded windows applications")),
    ("scheduled screenshots", (r"automatic (?:screen|capture|session)", r"screenshots?", r"every (?:5|five) min")),
    ("OCR-based memory summaries", (r"\bocr\b",r"memory summar",r"screen context",r"local processing")),
    ("code changes", (r"git (?:commit|push|diff)",r"pull request",r"changed files",r"code review",r"source control")),
    ("calendar and scheduling", (r"calendar",r"event details",r"schedule",r"week view")),
    ("email", (r"inbox",r"compose",r"sent mail",r"gmail")),
    ("video playback", (r"youtube",r"subscri(?:be|ptions)",r"watch later",r"up next")),
    ("tasks and planning", (r"tasks?",r"agenda",r"due date",r"timetable")),
)
APPS = ((r"\bcodex\b","Codex"),(r"\bsyfu\b","SYFU"),(r"visual studio code","Visual Studio Code"),
        (r"\bgithub\b","GitHub"),(r"\bobsidian\b","Obsidian"),(r"\bgmail\b","Gmail"),
        (r"\byoutube\b","YouTube"),(r"\bchatgpt\b","ChatGPT"))


def listing(labels):
    if len(labels)<=2:
        return " and ".join(labels)
    return ", ".join(labels[:-1])+", and "+labels[-1]


def interface(panes):
    """Identify the visible interface using multiple cues from this frame only."""
    text = " ".join(" ".join(panes).casefold().split())
    def hits(*patterns):
        return sum(bool(re.search(pattern,text)) for pattern in patterns)

    # Distinguish an assistant discussing the interface from the interface itself.
    chat = (hits(r"\bcodex\b",r"\bchatgpt\b") and
            hits(r"\bnew chat\b",r"\brecents\b",r"\bworked for\b",r"\bfollow.up\b")>=2)
    settings = hits(r"\bappearance\b",r"\bgeneral\b",r"google accounts",r"backup",r"screen privacy")>=4
    if chat:
        app = "Codex" if re.search(r"\bcodex\b",text) else "ChatGPT"
        topics = []
        if hits(r"\btimeline\b",r"gallery",r"thumbnails?",r"search screenshots")>=2:
            topics.append("the screenshot timeline")
        if hits(r"\bocr\b",r"local processing",r"memory summar")>=1:
            topics.append("local OCR")
        if hits(r"screenshots?",r"capture",r"monitors?",r"displays?")>=2:
            topics.append("screen capture")
        if "accountability" in text:
            topics.append("accountability")
        result = f"A {app} conversation"
        if topics:
            result += " about "+listing(topics[:3])
        if settings and "capture boundaries" in text:
            result += " alongside screen privacy settings"
        return result+"."
    if hits(r"\bleet\s*code\b",r"\bhackerrank\b",r"\bcodeforces\b") and hits(
            r"\bsubmissions?\b",r"\btest\s*cases?\b",r"\bconstraints\b",r"\brun code\b",
            r"\baccepted\b",r"\bsubmit\b",r"\bsolutions\b")>=2:
        return "A coding practice problem with solution or test case controls."
    if "daily observations" in text and "screen context" in text:
        return "Reviewing daily screen observations in SYFU memory."
    if hits(r"screenshot timeline",r"private archive",r"search (?:archive|screenshots)",
            r"show on timeline",r"group repeats",r"all monitors")>=2:
        return "Browsing the screenshot timeline and saved captures."
    if hits(r"capture boundaries",r"excluded windows applications",r"save capture settings",
            r"capture always",r"start manual session",r"keep for how many days")>=2:
        return "Reviewing screen capture and privacy settings."
    if settings and "syfu" in text:
        if "preferences" in text and "compact" in text:
            return "Reviewing SYFU workspace preferences and layout options."
        return "Reviewing SYFU settings."
    media = hits(r"\bsubscri(?:be|bed|bers)\b",r"\bviews\b",r"\bshare\b",r"\bcomments\b",
                 r"\bremix\b",r"\bup next\b",r"\bwatch later\b",r"\bshorts\b",r"\bautoplay\b",
                 r"\b\d+ (?:hours?|days?|months?|years?) ago\b")
    youtube = bool(re.search(r"\byou\s*tube\b|youtube\.com",text))
    if (youtube and media>=2) or media>=5:
        page = "A YouTube video page" if youtube else "A video page"
        if hits(r"\bsuspend(?:ed|ion)\b",r"\b(?:cheating|banned|ban|suspension)\b",
                r"\b(?:matchmaking|gameplay|player|game|gaming|restart)\b")>=2 and "suspen" in text:
            return page+" shows a game suspension notice."
        return page+" with video controls and recommendations."
    return ""


def signals(panes):
    descriptions = []
    for pane in panes:
        text = " ".join(pane.lower().split())
        apps = [name for pattern,name in APPS if re.search(pattern,text)]
        topics = [name for name,patterns in SIGNALS if sum(bool(re.search(p,text)) for p in patterns)>=2]
        if not topics:
            continue
        if ("Codex" in apps or "ChatGPT" in apps) and re.search(r"new chat|follow.up|worked for|recents",text):
            app = "Codex" if "Codex" in apps else "ChatGPT"
            descriptions.append(f"A {app} conversation mentions {listing(topics[:3])}.")
        elif "SYFU" in apps and re.search(r"screen privacy|capture boundaries|screen context",text):
            descriptions.append(f"SYFU shows {topics[0]}.")
    if descriptions:
        return " ".join(dict.fromkeys(descriptions))
    text = " ".join(" ".join(panes).lower().split())
    apps = [name for pattern,name in APPS if re.search(pattern,text)]
    topics = [name for name,patterns in SIGNALS if sum(bool(re.search(p,text)) for p in patterns)>=2]
    labels = []
    if apps:
        labels.append("Visible references: "+listing(apps[:3]))
    if topics:
        labels.append("On screen: "+listing(topics[:3]))
    return ". ".join(labels) + ("." if labels else "")
