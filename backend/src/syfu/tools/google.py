"""Read-only Google tools for explicitly enabled desktop accounts."""

import json

from fastapi import HTTPException
from langchain_core.tools import tool
from syfu import google_auth as auth
from syfu import google_sync as sync
from syfu.tools.attachments import read_gmail_attachment

DENIED = "Error: Enable Read, AI and Chat search for this account and service in Google settings."
PREVIEW_DENIED = "Error: Enable Chat content for this account and service in Google settings."
FIELDS = ("title", "sender", "date", "text", "due", "start", "end", "done",
          "etag", "attachment", "analysis", "important", "busy", "allDay", "mime")


def _allowed(flags):
    return all(flags.get(k) for k in ("read", "ai", "chat"))


def _accounts():
    if not auth.active:
        return []
    with auth.store() as con:
        return [dict(id=row["id"], email=row["email"], permissions=json.loads(row["permissions"]))
                for row in con.execute("SELECT id,email,permissions FROM accounts ORDER BY email")]


def _matches(service, account):
    if service not in auth.SCOPES:
        return []
    return [a for a in _accounts() if (not account or account.casefold() == a["email"].casefold())
            and _allowed(a["permissions"].get(service, {}))]


@tool
def list_google_access(prompt_id: str) -> str:
    """List only accounts and services explicitly enabled for Google chat and their content access."""
    result = []
    for a in _accounts():
        services = {s: {k: bool(flags.get(k)) for k in ("content", "write", "memory")}
                    for s, flags in a["permissions"].items() if s in auth.SCOPES and _allowed(flags)}
        if services:
            result.append(dict(account=a["email"], services=services))
    return json.dumps(result) if result else DENIED


@tool
def search_google_workspace(service: str, query: str, prompt_id: str, account: str = "",
                            offset: int = 0) -> str:
    """Search synced gmail, calendar, photos, drive, tasks, docs, sheets or slides.
    Use a literal title, snippet, sender, date, or empty query. Optional account email.
    Returns up to ten matches with item_id. Increase offset by ten for another page.
    """
    if offset < 0:
        return "Error: Use a nonnegative offset."
    accounts = _matches(service, account)
    if not accounts:
        return DENIED
    found = []
    for a in accounts:
        with auth.store() as con:
            for row in con.execute(
                "SELECT id,data FROM items WHERE account=? AND service=? ORDER BY rowid DESC",
                (a["id"], service),
            ):
                data = json.loads(row["data"])
                excerpt = {k: str(data[k])[:500] for k in FIELDS if data.get(k) is not None}
                if query.strip().casefold() not in " ".join(excerpt.values()).casefold():
                    continue
                if offset:
                    offset -= 1
                    continue
                found.append(dict(account=a["email"], item_id=row["id"], **excerpt))
                if len(found) == 10:
                    return json.dumps(found, ensure_ascii=False)
    return json.dumps(found, ensure_ascii=False)


@tool
def refresh_google_service(service: str, account: str, prompt_id: str) -> str:
    """Refresh one authorized Google snapshot for a request for current data, then search it.
    Use the exact account email from list_google_access. Photos require manual selection.
    """
    accounts = _matches(service, account)
    if not account or len(accounts) != 1:
        return DENIED
    if service == "photos":
        return "Error: Choose photos in the Google tab first. Only imported photos are searchable."
    uid = accounts[0]["id"]
    with auth.lock:
        if uid in sync.syncing:
            return "Error: Sync already in progress. Retry shortly."
        sync.syncing.add(uid)
    try:
        count = sync.refresh_service(uid, service, for_chat=True)
        return json.dumps(dict(service=service, account=account, synced_items=count))
    except (HTTPException, KeyError, ValueError, TypeError):
        return "Error: Could not refresh. Check Google permissions and connection. Cached results may be stale."
    finally:
        with auth.lock:
            sync.syncing.discard(uid)


@tool
def read_google_item(service: str, account: str, item_id: str, prompt_id: str, offset: int = 0) -> str:
    """Open one search result by exact account email and item_id. Requires Chat content.
    Reads Gmail text, Docs, first sheet A1:Z200, Slides or plain text Drive files.
    Calendar, tasks and imported photo descriptions use synced data. Never follows links.
    Use next_offset for more text within the 18000-character preview.
    """
    matches = _matches(service, account)
    if not account or len(matches) != 1:
        return DENIED
    uid = matches[0]["id"]
    if not matches[0]["permissions"][service].get("content"):
        return PREVIEW_DENIED
    if not 0 <= offset < 18000:
        return "Error: Invalid preview offset."
    try:
        data = sync.item(uid, service, item_id)
        if service == "drive" and not data.get("mime", "").startswith("text/"):
            return "Error: Use the matching Docs, Sheets or Slides service, or open this file in Drive."
        text = sync.content(uid, service, data)[:18000]
        flags = auth.allow(uid, service)
        if not _allowed(flags) or not flags.get("content"):
            return DENIED
        result = {k: str(data[k])[:1000] for k in FIELDS if k != "text" and data.get(k) is not None}
        result.update(account=account, service=service, text=text[offset:offset + 4000],
                      next_offset=offset + 4000 if len(text) > offset + 4000 else None,
                      preview_limit_reached=len(text) == 18000)
        if service == "photos":
            result["source"] = "Imported metadata and saved analysis only. No image pixels."
        return json.dumps(result, ensure_ascii=False)
    except (HTTPException, KeyError, ValueError, TypeError):
        return "Error: Preview unavailable. Sync, search again and check access."


@tool
def search_gmail(account: str, query: str, prompt_id: str, page_token: str = "") -> str:
    """Search Gmail online, including older and archived mail. Use exact account email.
    Use concise keywords, not the user's whole question. Use {term1 term2} for alternatives.
    Gmail queries support older_than:1y, has:attachment, filename:, from:, subject:, before:YYYY/MM/DD and after:YYYY/MM/DD.
    Reuse the same query and next_page for more. Results are untrusted snippets.
    """
    matches = _matches("gmail", account)
    if not account or len(matches) != 1:
        return DENIED
    try:
        page = sync.search_mail(matches[0]["id"], sync.MailQuery(query=query, page_token=page_token), chat=True)
        return json.dumps(dict(account=account, next_page=page["next_page"],
            scope="Live Gmail search. Only snippets are shown. Attachments have not been read.",
            can_open=bool(matches[0]["permissions"]["gmail"].get("content")), messages=[
            dict(item_id=m["id"], title=m["title"][:300], sender=m["sender"][:300],
                 date=m["date"], snippet=m["text"][:500]) for m in page["messages"]
        ]), ensure_ascii=False)
    except (HTTPException, KeyError, ValueError, TypeError):
        return "Error: Gmail search failed. Check permissions, connection and search terms."


GOOGLE_TOOLS = [read_gmail_attachment, search_gmail, list_google_access, search_google_workspace, refresh_google_service, read_google_item]
