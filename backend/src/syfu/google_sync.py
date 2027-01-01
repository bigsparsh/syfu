"""Bounded per-account Google snapshots. Cloud data stays outside workspace backups."""

import base64
import json
import time
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException, Response
from pydantic import BaseModel, Field
from syfu import google_auth as auth
from syfu.google_auth import account, allow, router, store

API = "https://www.googleapis.com/"
MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/"
CAL = API + "calendar/v3/calendars/primary/events"
FILES = API + "drive/v3/files"
TASKS = "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks"
PICKER = "https://photospicker.googleapis.com/v1/"
MIMES = {
    k: "application/vnd.google-apps." + v
    for k, v in dict(
        docs="document", sheets="spreadsheet", slides="presentation"
    ).items()
}
syncing = set()
sessions = {}


def esc(value):
    if not value or value in (".", ".."):
        raise HTTPException(422, "Missing Google item ID.")
    return quote(value, safe="")


def call(uid, url, method="GET", *, raw=False, **kwargs):
    headers = {
        **kwargs.pop("headers", {}),
        "Authorization": "Bearer " + auth.access(uid),
    }
    try:
        with httpx.stream(method, url, headers=headers, timeout=20, **kwargs) as r:
            if r.status_code == 401:
                auth.tokens.pop(uid, None)
            if not 200 <= r.status_code < 300:
                raise HTTPException(
                    502,
                    f"Google returned {r.status_code}. Check service access and sync again.",
                )
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf.extend(chunk)
                if len(buf) > 12_000_000:
                    raise HTTPException(413, "Google item exceeds 12 MB.")
            if raw:
                return bytes(buf)
            return json.loads(buf) if buf else {}
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Google is unreachable. Check your connection and retry."
        ) from None


def items(uid, service):
    allow(uid, service)
    with store() as con:
        return [
            json.loads(row[0])
            for row in con.execute(
                "SELECT data FROM items WHERE account=? AND service=? ORDER BY rowid DESC",
                (uid, service),
            )
        ]


def item(uid, service, key):
    allow(uid, service)
    with store() as con:
        row = con.execute(
            "SELECT data FROM items WHERE account=? AND service=? AND id=?",
            (uid, service, key),
        ).fetchone()
        if not row and service == "gmail":
            row = con.execute(
                "SELECT data FROM mail_results WHERE account=? AND id=?", (uid, key)
            ).fetchone()
    if not row:
        raise HTTPException(404, "Item no longer cached. Sync and retry.")
    return json.loads(row[0])


def put(con, uid, service, data, image=None, mime=None):
    con.execute(
        """INSERT INTO items VALUES(?,?,?,?,?,?) ON CONFLICT(account,service,id)
        DO UPDATE SET data=excluded.data""",
        (uid, service, data["id"], json.dumps(data), image, mime),
    )


def local(value):
    if "date" in value:
        return value["date"] + "T00:00"
    return (
        datetime.fromisoformat(value["dateTime"])
        .astimezone()
        .replace(tzinfo=None)
        .isoformat(timespec="minutes")
    )


def mail_headers(uid, messages):
    for entry in messages.get("messages", []):
        m = call(
            uid,
            MAIL + "messages/" + esc(entry["id"]),
            params={"format": "metadata"},
        )
        h = {x["name"].lower(): x["value"] for x in m.get("payload", {}).get("headers", [])}
        yield dict(
            id=m["id"],
            title=h.get("subject", "(No subject)"),
            text=m.get("snippet", ""),
            sender=h.get("from", ""),
            to=parseaddr(h.get("reply-to", h.get("from", "")))[1],
            thread=m["threadId"],
            message=h.get("message-id", ""),
            date=h.get("date", ""),
            important="IMPORTANT" in m.get("labelIds", []),
        )


class MailQuery(BaseModel):
    query: str = Field(default="", max_length=500)
    page_token: str = Field(default="", max_length=2048)


def search_mail(uid, request, *, chat=False):
    def check():
        flags = allow(uid, "gmail")
        if chat and not (flags.get("ai") and flags.get("chat")):
            raise HTTPException(403, "Chat search is disabled.")

    check()
    params = {"maxResults": 10}
    if request.query.strip():
        params["q"] = request.query.strip()
    if request.page_token:
        params["pageToken"] = request.page_token
    page = call(uid, MAIL + "messages", params=params)
    results = list(mail_headers(uid, page))
    with auth.lock, store() as con:
        check()
        # Keep live results separate from inbox sync, reminders and daily briefings.
        for row in results:
            con.execute("INSERT OR REPLACE INTO mail_results VALUES(?,?,?)",
                        (uid, row["id"], json.dumps(row)))
        con.execute("""DELETE FROM mail_results WHERE account=? AND rowid NOT IN
            (SELECT rowid FROM mail_results WHERE account=? ORDER BY rowid DESC LIMIT 100)""",
            (uid, uid))
    return {"messages": results, "next_page": page.get("nextPageToken", "")}


@router.post("/{uid}/gmail/search")
def gmail_search(uid: str, request: MailQuery):
    return search_mail(uid, request)


def fetch(uid, service):
    allow(uid, service)
    if service == "gmail":
        messages = call(
            uid, MAIL + "messages", params={"labelIds": "INBOX", "maxResults": 20}
        )
        yield from mail_headers(uid, messages)
    elif service == "calendar":
        now = (
            datetime.now()
            .astimezone()
            .replace(hour=0, minute=0, second=0, microsecond=0)
        )
        params = dict(
            timeMin=now.isoformat(),
            timeMax=(now + timedelta(days=31)).isoformat(),
            singleEvents="true",
            orderBy="startTime",
            maxResults=250,
        )
        for _ in range(10):
            page = call(uid, CAL, params=params)
            for e in page.get("items", []):
                if e.get("status") == "cancelled":
                    continue
                yield dict(
                    id=e["id"],
                    title=e.get("summary", "Busy"),
                    text=e.get("description", ""),
                    start=local(e["start"]),
                    end=local(e["end"]),
                    etag=e.get("etag"),
                    busy=e.get("transparency") != "transparent",
                    allDay="date" in e["start"],
                    meet=e.get("hangoutLink", ""),
                    attendees=bool(e.get("attendees")),
                )
            if not page.get("nextPageToken"):
                return
            params["pageToken"] = page["nextPageToken"]
        raise HTTPException(413, "Too many calendar events for the 31-day sync window.")
    elif service == "tasks":
        page = call(uid, TASKS, params=dict(maxResults=100, showHidden="true"))
        for task in page.get("items", []):
            yield dict(
                id=task["id"],
                title=task.get("title", "Untitled"),
                text=task.get("notes", ""),
                due=task.get("due", "")[:10],
                done=task.get("status") == "completed",
                etag=task.get("etag"),
            )
    elif service in {"drive", *MIMES}:
        query = "trashed = false"
        if service in MIMES:
            query += " and mimeType = '" + MIMES[service] + "'"
        page = call(
            uid,
            FILES,
            params=dict(
                q=query,
                orderBy="modifiedTime desc",
                pageSize=100,
                fields="files(id,name,mimeType,modifiedTime,webViewLink,description)",
            ),
        )
        for f in page.get("files", []):
            link = f.get("webViewLink", "")
            yield dict(
                id=f["id"],
                title=f["name"],
                mime=f["mimeType"],
                date=f["modifiedTime"][:10],
                modified=f["modifiedTime"],
                text=f.get("description", ""),
                link=link
                if link.startswith(
                    ("https://drive.google.com/", "https://docs.google.com/")
                )
                else "",
            )


def refresh_service(uid, service, *, for_chat=False):
    rows = list(fetch(uid, service))
    with auth.lock, store() as con:
        flags = allow(uid, service)
        if for_chat and not (flags.get("ai") and flags.get("chat")):
            raise HTTPException(403, "Chat access disabled.")
        old = {v["id"]: v for v in items(uid, service)}
        con.execute(
            "DELETE FROM items WHERE account=? AND service=?",
            (uid, service),
        )
        for data in reversed(rows):
            previous = old.get(data["id"], {})
            for k in ("attachment", "analysis"):
                if k in previous and (
                    k != "analysis"
                    or all(previous.get(field) == data.get(field)
                           for field in ("date", "etag", "title", "text", "modified"))
                ):
                    data[k] = previous[k]
            put(con, uid, service, data)
    return len(rows)


@router.post("/{uid}/sync")
def sync(uid: str):
    with auth.lock:
        if uid in syncing:
            raise HTTPException(409, "Already syncing this account.")
        syncing.add(uid)
    errors = []
    try:
        for service in account(uid)["permissions"]:
            if service == "photos":
                continue
            try:
                refresh_service(uid, service)
            except (HTTPException, KeyError, ValueError, TypeError) as exc:
                errors.append(
                    service + ": " + getattr(exc, "detail", "Invalid response")
                )
        with store() as con:
            con.execute(
                "UPDATE accounts SET synced=?,error=? WHERE id=?",
                (time.time(), " · ".join(errors), uid),
            )
        return account(uid)
    finally:
        with auth.lock:
            syncing.discard(uid)


def due_sync():
    with store() as con:
        due = list(
            con.execute(
                "SELECT id FROM accounts WHERE auto=1 AND synced<?",
                (time.time() - 900,),
            )
        )
    for row in due:
        try:
            sync(row[0])
        except HTTPException:
            continue


@router.get("/{uid}/items/{service}")
def browse(uid: str, service: str):
    rows = items(uid, service)
    if service == "calendar":
        for row in rows:
            row["conflict"] = any(
                r["id"] != row["id"]
                and r["busy"]
                and row["busy"]
                and r["start"] < row["end"]
                and r["end"] > row["start"]
                for r in rows
            )
    return rows


def events(day: date):
    if not auth.active:
        return []
    left = datetime.combine(day, datetime.min.time())
    right = left + timedelta(days=1)
    result = []
    with store() as con:
        for row in con.execute("SELECT data FROM items WHERE service='calendar'"):
            data = json.loads(row[0])
            start, end = (
                datetime.fromisoformat(data["start"]),
                datetime.fromisoformat(data["end"]),
            )
            if data["busy"] and start < right and end > left:
                result.append((max(left, start), min(right, end), data["title"]))
    return result


class MailText(HTMLParser):
    """Extract readable text locally without loading remote resources or rendering HTML."""
    hidden = {"head", "style", "script", "template", "noscript"}
    breaks = {"br", "div", "p", "tr", "li", "hr", "h1", "h2", "h3", "td"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.depth += 1
        if tag in self.breaks and not self.depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.depth = max(0, self.depth - 1)
        if tag in self.breaks and not self.depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)

    def text(self):
        lines = (" ".join(line.split()) for line in "".join(self.parts).splitlines())
        return "\n".join(filter(None, lines))


def body(payload):
    if payload.get("filename"):
        return ""
    mime = payload.get("mimeType", "").lower()
    if mime in ("text/plain", "text/html"):
        encoded = payload.get("body", {}).get("data", "")
        try:
            text = base64.urlsafe_b64decode(encoded + "==").decode("utf-8", "replace")
            if mime == "text/html":
                parser = MailText()
                parser.feed(text)
                parser.close()
                text = parser.text()
            return text[:18000]
        except (ValueError, AssertionError):
            return ""
    parts = payload.get("parts", [])
    if mime == "multipart/alternative":
        for part in sorted(parts, key=lambda p: p.get("mimeType") != "text/plain"):
            text = body(part)
            if text.strip():
                return text
        return ""
    return "\n".join(filter(None, (body(p) for p in parts)))[:18000]


def content(uid, service, data):
    key = esc(data["id"])
    if service == "gmail":
        m = call(uid, MAIL + "messages/" + key, params={"format": "full"})
        return body(m["payload"]) or data["text"]
    if service == "docs":
        doc = call(uid, "https://docs.googleapis.com/v1/documents/" + key)
        return "".join(
            x.get("textRun", {}).get("content", "")
            for p in doc.get("body", {}).get("content", [])
            for x in p.get("paragraph", {}).get("elements", [])
        )[:18000]
    if service == "sheets":
        sheet = call(
            uid,
            "https://sheets.googleapis.com/v4/spreadsheets/" + key + "/values/A1:Z200",
        )
        return "\n".join("\t".join(map(str, row)) for row in sheet.get("values", []))[
            :18000
        ]
    if service == "slides":
        deck = call(uid, "https://slides.googleapis.com/v1/presentations/" + key)
        return "\n".join(
            t.get("textRun", {}).get("content", "")
            for slide in deck.get("slides", [])
            for shape in slide.get("pageElements", [])
            for t in shape.get("shape", {}).get("text", {}).get("textElements", [])
        )[:18000]
    if service == "drive" and data["mime"].startswith("text/"):
        return call(uid, FILES + "/" + key, params={"alt": "media"}, raw=True).decode(
            "utf8", "replace"
        )[:18000]
    return data.get("text", "")


@router.get("/{uid}/content/{service}/{key}")
def open_content(uid: str, service: str, key: str):
    return {"text": content(uid, service, item(uid, service, key))}


@router.post("/{uid}/picker")
def pick(uid: str):
    allow(uid, "photos")
    result = call(uid, PICKER + "sessions", "POST", json={})
    if not result["pickerUri"].startswith("https://photos.google.com/"):
        raise HTTPException(502, "Unexpected picker URL.")
    sessions[uid] = result["id"]
    return {"url": result["pickerUri"]}


@router.post("/{uid}/import-photos")
def import_photos(uid: str):
    allow(uid, "photos")
    sid = sessions.get(uid)
    if not sid or not call(uid, PICKER + "sessions/" + esc(sid)).get("mediaItemsSet"):
        raise HTTPException(409, "Finish your selection in Google Photos first.")
    page = call(uid, PICKER + "mediaItems", params=dict(sessionId=sid, pageSize=50))
    if page.get("nextPageToken"):
        raise HTTPException(422, "Select at most 50 photos per import.")
    count = 0
    for obj in page.get("mediaItems", []):
        f = obj["mediaFile"]
        url = urlsplit(f["baseUrl"])
        if (
            obj["type"] != "PHOTO"
            or url.scheme != "https"
            or not (url.hostname or "").endswith(".googleusercontent.com")
        ):
            continue
        image = call(uid, f["baseUrl"] + "=w1600-h1600", raw=True)
        mime = (
            "image/png"
            if image.startswith(b"\x89PNG")
            else "image/jpeg"
            if image.startswith(b"\xff\xd8")
            else ""
        )
        if not mime:
            continue
        with auth.lock, store() as con:
            allow(uid, "photos")
            put(
                con,
                uid,
                "photos",
                dict(
                    id=obj["id"],
                    title=f.get("filename", "Photo"),
                    date=obj.get("createTime", "")[:10],
                    text="",
                ),
                image,
                mime,
            )
        count += 1
    sessions.pop(uid, None)
    return {"count": count}


@router.get("/{uid}/photo/{key}")
def photo(uid: str, key: str):
    allow(uid, "photos")
    with store() as con:
        row = con.execute(
            "SELECT image,mime FROM items WHERE account=? AND service='photos' AND id=?",
            (uid, key),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Photo unavailable.")
    return Response(content=row[0], media_type=row[1])
