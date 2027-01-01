"""Installed-app OAuth. Only mounted by the authenticated desktop launcher."""

import base64
import hashlib
import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from syfu.core import db as database
from syfu.provider import vault

router = APIRouter(prefix="/google")
PREFIX = "https://www.googleapis.com/auth/"
SCOPES = {
    "gmail": ("gmail.readonly", "gmail.send"),
    "calendar": ("calendar.events.readonly", "calendar.events"),
    "photos": ("photospicker.mediaitems.readonly", None),
    "drive": ("drive.readonly", "drive.file"),
    "tasks": ("tasks.readonly", "tasks"),
    "docs": ("documents.readonly", "documents"),
    "sheets": ("spreadsheets.readonly", "spreadsheets"),
    "slides": ("presentations.readonly", "presentations"),
}
SERVICE = "SYFU Google"
TOKEN = "https://oauth2.googleapis.com/token"
lock = threading.RLock()
tokens = {}
pending = {}
active = False


@contextmanager
def store():
    path = database.DATA / "google.db"
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS accounts(
                id TEXT PRIMARY KEY, email TEXT, permissions TEXT, auto INTEGER DEFAULT 0,
                synced REAL DEFAULT 0, error TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS mail_results(
                account TEXT REFERENCES accounts(id) ON DELETE CASCADE, id TEXT, data TEXT,
                PRIMARY KEY(account,id));
            CREATE TABLE IF NOT EXISTS items(
                account TEXT REFERENCES accounts(id) ON DELETE CASCADE, service TEXT, id TEXT,
                data TEXT, image BLOB, mime TEXT, PRIMARY KEY(account,service,id));
            """)
            yield con
    finally:
        con.close()


def secret(key, value=None):
    try:
        if value is None:
            return vault().get_password(SERVICE, key)
        if value:
            vault().set_password(SERVICE, key, value)
        elif vault().get_password(SERVICE, key):
            vault().delete_password(SERVICE, key)
    except Exception:
        raise HTTPException(
            503, "Unlock the OS credential store and try again."
        ) from None


def account(uid):
    with store() as con:
        row = con.execute("SELECT * FROM accounts WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "Connect this Google account first.")
    return {**row, "permissions": json.loads(row["permissions"])}


def allow(uid, service, permission="read"):
    flags = account(uid)["permissions"].get(service, {})
    if not flags.get("read") or not flags.get(permission):
        raise HTTPException(403, "Enable this permission in Google settings first.")
    return flags


class Permissions(BaseModel):
    read: bool = False
    write: bool = False
    ai: bool = False
    memory: bool = False
    chat: bool = False
    content: bool = False


class Choices(BaseModel):
    permissions: dict[str, Permissions]
    auto: bool = False


class ClientFile(BaseModel):
    client_id: str = Field(
        pattern=r"^[\w-]+\.apps\.googleusercontent\.com$", max_length=200
    )
    client_secret: str = Field(min_length=1, max_length=256)


@router.put("/client")
def configure(data: ClientFile):
    with store() as con:
        if (
            con.execute("SELECT 1 FROM accounts").fetchone()
            and secret("client") != data.model_dump_json()
        ):
            raise HTTPException(
                409, "Disconnect accounts before replacing the OAuth client."
            )
    secret("client", data.model_dump_json())
    return {"configured": True}


def client():
    raw = secret("client")
    if not raw:
        raise HTTPException(409, "Import a Desktop OAuth client in Google settings.")
    return json.loads(raw)


def requested(choices):
    scopes = {"openid", "email"}
    for name, flags in choices.permissions.items():
        if name not in SCOPES or not flags.read:
            continue
        read, write = SCOPES[name]
        scopes.add(
            PREFIX
            + (
                write
                if flags.write and write and name not in ("gmail", "drive")
                else read
            )
        )
        if flags.write and write:
            scopes.add(PREFIX + write)
        if name in ("docs", "sheets", "slides"):
            scopes.add(PREFIX + "drive.metadata.readonly")
    if len(scopes) == 2:
        raise HTTPException(422, "Select at least one Google service.")
    return scopes


def exchange(fields):
    try:
        response = httpx.post(TOKEN, data={**client(), **fields}, timeout=15)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            401, "Google authorization failed. Reconnect this account."
        ) from None


def cache(uid, data):
    tokens[uid] = (
        data["access_token"],
        time.time() + int(data.get("expires_in", 3600)) - 90,
    )


def access(uid):
    with lock:
        account(uid)
        if uid not in tokens or tokens[uid][1] < time.time():
            refresh = secret(uid)
            if not refresh:
                raise HTTPException(401, "Reconnect this account.")
            cache(
                uid, exchange(dict(grant_type="refresh_token", refresh_token=refresh))
            )
        return tokens[uid][0]


def finish(code, uri, verifier, choices, expected):
    data = exchange(
        dict(
            code=code,
            redirect_uri=uri,
            code_verifier=verifier,
            grant_type="authorization_code",
        )
    )
    granted = set(data.get("scope", "").split())
    if not requested(choices).difference({"openid", "email"}).issubset(granted):
        raise HTTPException(
            403,
            "Google did not grant all requested scopes. Select fewer services and retry.",
        )
    res = httpx.get(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": "Bearer " + data["access_token"]},
        timeout=15,
    )
    res.raise_for_status()
    info = res.json()
    uid = info["sub"]
    if not info.get("email_verified") or (expected and uid != expected):
        raise HTTPException(403, "Choose the matching verified Google account.")
    if not data.get("refresh_token"):
        raise HTTPException(
            401, "Offline access was unavailable. Reconnect with consent."
        )
    flags = {
        k: v.model_dump()
        for k, v in choices.permissions.items()
        if k in SCOPES and v.read
    }
    with lock, store() as con:
        secret(uid, data["refresh_token"])
        cache(uid, data)
        con.execute(
            """INSERT INTO accounts(id,email,permissions,auto) VALUES(?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET permissions=excluded.permissions,email=excluded.email,
            auto=excluded.auto,error='',synced=0""",
            (uid, info["email"], json.dumps(flags), choices.auto),
        )
        if "gmail" not in flags:
            con.execute("DELETE FROM mail_results WHERE account=?", (uid,))
        for service in SCOPES.keys() - flags.keys():
            con.execute(
                "DELETE FROM items WHERE account=? AND service=?", (uid, service)
            )


@router.post("/connect")
def connect(choices: Choices, uid: str = ""):
    scopes = requested(choices)
    config = client()
    hint = account(uid)["email"] if uid else ""
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    ticket = secrets.token_urlsafe(24)

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            params = parse_qs(urlsplit(self.path).query)
            if not secrets.compare_digest(
                params.get("state", [""])[0].encode(), state.encode()
            ):
                self.send_error(400)
                return
            try:
                if not params.get("code"):
                    raise HTTPException(400, "Sign-in canceled.")
                finish(params["code"][0], uri, verifier, choices, uid)
                result = "Connected"
            except HTTPException as exc:
                result = exc.detail
            except Exception:
                result = "Could not complete sign-in. Check your OAuth settings."
            pending[ticket] = result
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write((result + ". Return to SYFU.").encode())

    server = HTTPServer(("127.0.0.1", 0), Callback)
    server.timeout = 1
    uri = f"http://127.0.0.1:{server.server_port}/"
    pending[ticket] = ""

    def listen():
        until = time.monotonic() + 300
        with server:
            while time.monotonic() < until and pending.get(ticket) == "":
                server.handle_request()
        if pending.get(ticket) == "":
            pending[ticket] = "Sign-in expired."
        threading.Timer(120, lambda: pending.pop(ticket, None)).start()

    threading.Thread(target=listen, daemon=True).start()
    fields = dict(
        client_id=config["client_id"],
        redirect_uri=uri,
        state=state,
        response_type="code",
        scope=" ".join(sorted(scopes)),
        access_type="offline",
        prompt="select_account consent",
        code_challenge=challenge,
        code_challenge_method="S256",
    )
    if hint:
        fields["login_hint"] = hint
    return dict(
        ticket=ticket,
        url="https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(fields),
    )


@router.get("/sign-in/{ticket}")
def result(ticket: str):
    return {"status": pending.get(ticket, "Sign-in expired.")}


@router.get("")
def status():
    with store() as con:
        ids = [r[0] for r in con.execute("SELECT id FROM accounts ORDER BY email")]
    try:
        configured = bool(secret("client"))
    except HTTPException:
        configured = False
    return dict(configured=configured, accounts=[account(uid) for uid in ids])


@router.put("/{uid}/preferences")
def preferences(uid: str, data: Choices):
    old = account(uid)["permissions"]
    flags = {}
    for service, entry in data.permissions.items():
        if not entry.read:
            continue
        if service not in old or (entry.write and not old[service]["write"]):
            raise HTTPException(
                403, "Reconnect with Google to grant additional access."
            )
        flags[service] = entry.model_dump()
    with lock, store() as con:
        con.execute(
            "UPDATE accounts SET permissions=?,auto=? WHERE id=?",
            (json.dumps(flags), data.auto, uid),
        )
        if "gmail" not in flags:
            con.execute("DELETE FROM mail_results WHERE account=?", (uid,))
        for service in old.keys() - flags.keys():
            con.execute(
                "DELETE FROM items WHERE account=? AND service=?", (uid, service)
            )


@router.delete("/{uid}")
def disconnect(uid: str):
    with lock:
        account(uid)
        secret(uid, "")
        tokens.pop(uid, None)
        with store() as con:
            con.execute("DELETE FROM accounts WHERE id=?", (uid,))
    return {"disconnected": True}
