"""Gmail attachment previews. Passwords never enter the model's tool schema."""
import base64
import io
import json
import re
import secrets
import threading
import time
import zipfile
from xml.etree import ElementTree

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse
from langchain_core.tools import tool
from pydantic import BaseModel, SecretStr

from syfu import google_sync as sync, mail_ocr
from email.utils import parseaddr

router = APIRouter(prefix="/chat/attachments")
MAX_BYTES = 8_000_000
LIMIT = 18000
_lock = threading.Lock()
_pending = {}


def authorize(account, item_id):
    from syfu.tools.google import _matches
    matches = _matches("gmail", account) if account else []
    if len(matches) != 1 or not matches[0]["permissions"]["gmail"].get("content"):
        raise HTTPException(403, "Enable Gmail read, AI, Chat search and Chat content.")
    uid = matches[0]["id"]
    return uid, sync.item(uid, "gmail", item_id)


def parts(payload):
    mime = payload.get("mimeType", "").lower()
    if mime.startswith("image/") and not payload.get("filename"):
        yield dict(payload, filename="inline." + mime.split("/")[-1])
        return
    if payload.get("filename"):
        yield payload
        return
    for child in payload.get("parts", []):
        yield from parts(child)


def embedded(payload, parser):
    if payload.get("filename"):
        return
    if payload.get("mimeType") == "text/html":
        encoded = payload.get("body", {}).get("data", "")
        parser.feed(base64.urlsafe_b64decode(encoded + "==").decode("utf-8", "replace"))
    for child in payload.get("parts", []):
        embedded(child, parser)


def message(account, item_id):
    uid, row = authorize(account, item_id)
    url = sync.MAIL + "messages/" + sync.esc(item_id)
    data = sync.call(uid, url, params={"format": "full"})
    payload = data["payload"]
    attachments = list(parts(payload))
    parser = mail_ocr.EmbeddedImages()
    embedded(payload, parser)
    attachments.extend(parser.images)
    payload["_remote"] = parser.remote
    authorize(account, item_id)
    return uid, row, url, attachments, data["payload"]


def download(uid, url, part):
    body = part["body"]
    if body.get("size", 0) > MAX_BYTES:
        raise HTTPException(413, "Attachment exceeds 8 MB.")
    if body.get("attachmentId"):
        body = sync.call(uid, url + "/attachments/" + sync.esc(body["attachmentId"]))
    data = base64.urlsafe_b64decode(body["data"] + "==")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Attachment exceeds 8 MB.")
    return data


def office_text(data, ext):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if len(z.infolist()) > 1000 or sum(x.file_size for x in z.infolist()) > 16_000_000:
            raise HTTPException(413, "Office document exceeds the preview limit.")

        def xml(path):
            raw = z.read(path)
            if b"<!DOCTYPE" in raw.upper() or b"\x00" in raw:
                raise ValueError
            return ElementTree.fromstring(raw)

        if ext == "docx":
            for para in xml("word/document.xml").iterfind(".//{*}p"):
                yield "".join(n.text or "" for n in para.iterfind(".//{*}t"))
        else:
            strings = ["".join(x.itertext()) for x in xml("xl/sharedStrings.xml")] if (
                "xl/sharedStrings.xml" in z.namelist()) else []
            for name in sorted(z.namelist()):
                if not name.startswith("xl/worksheets/sheet") or not name.endswith(".xml"):
                    continue
                yield name
                for row in xml(name).iterfind(".//{*}row"):
                    values = []
                    for cell in row.findall("{*}c"):
                        v = cell.findtext("{*}v", "")
                        values.append(strings[int(v)] if cell.get("t") == "s" and v
                                      else v or "".join(cell.itertext()))
                    yield "\t".join(values)


def pdf_lines(pdf, data, password):
    scanned = 0
    for index, page in enumerate(pdf.pages[:30]):
        text = page.extract_text() or ""
        if not text.strip() and page.get_contents() is not None:
            if scanned >= 5:
                yield "[OCR page limit reached]"
                continue
            scanned += 1
            text = mail_ocr.pdf_page(data, password, index)
        yield text


def extract(data, name, password=None):
    ext = name.lower().rsplit(".", 1)[-1]
    if data.startswith(b"%PDF-") or ext == "pdf":
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted:
            if password is None:
                return None
            if not pdf.decrypt(password):
                raise HTTPException(403, "Incorrect PDF password. Try again.")
        lines = pdf_lines(pdf, data, password)
    elif ext in mail_ocr.FORMATS:
        return mail_ocr.image_text(data)
    elif ext in {"docx", "xlsx"}:
        lines = office_text(data, ext)
    elif ext in {"txt", "csv", "tsv", "log", "md", "json", "html", "htm"}:
        text = data.decode("utf-8-sig", "replace")
        if ext in {"html", "htm"}:
            parser = sync.MailText()
            parser.feed(text)
            parser.close()
            text = parser.text()
        return text[:LIMIT]
    else:
        raise HTTPException(415, "Unsupported file. Use PDF, DOCX, XLSX, CSV, HTML or text.")
    text = ""
    for line in lines:
        text += line + "\n"
        if len(text) >= LIMIT:
            break
    return text[:LIMIT].strip()


def prune():
    for key, entry in list(_pending.items()):
        if entry["expires"] <= time.monotonic():
            del _pending[key]


def sender_hint(payload):
    """Quote nearby instructions verbatim in the local dialog only."""
    def bodies(part):
        if part.get("filename"):
            return
        if part.get("mimeType") in ("text/plain", "text/html"):
            yield sync.body(part)
        for child in part.get("parts", []):
            yield from bodies(child)

    text = "\n".join(bodies(payload))[:54000]
    return hint_from_text(text)


def hint_from_text(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    keyword = re.compile(r"\b(?:pass[ -]?(?:word|code)|pwd|unlock|open (?:the |your )?(?:pdf|attachment))\b", re.I)
    candidates = []
    for i, line in enumerate(lines):
        hit = keyword.search(line)
        if not hit:
            continue
        excerpt = "\n".join([line[max(0, hit.start()-100):], *lines[i+1:i+4]])[:550]
        score = bool(re.search(r"format|use |enter |date of birth|ddmm|first |last |password is", line, re.I))
        candidates.append((score, -i, excerpt))
    return max(candidates)[2] if candidates else ""


def image_part(part):
    return (part.get("mimeType", "").startswith("image/") or
            part["filename"].lower().rsplit(".", 1)[-1] in mail_ocr.FORMATS)


def scan_images(uid, url, attachments):
    images = [p for p in attachments if image_part(p)]
    results = []
    skipped = 0
    for part in images[:8]:
        try:
            text = mail_ocr.image_text(download(uid, url, part))
            if text:
                results.append(text)
        except (HTTPException, OSError, ValueError):
            skipped += 1
    return dict(text="\n".join(results)[:18000], images=len(images),
                skipped=skipped + max(0, len(images)-8))


@router.post("/images")
def read_images(account: str = Body(), item_id: str = Body()):
    uid, _, url, attachments, payload = message(account, item_id)
    result = scan_images(uid, url, attachments)
    authorize(account, item_id)
    return dict(**result, remote=payload["_remote"])


def request_unlock(account, item_id, index, row, name, hint, source, remote):
    with _lock:
        prune()
        for key, entry in _pending.items():
            if entry["source"] == (account, item_id, index):
                return key
        if len(_pending) >= 10:
            raise HTTPException(429, "Dismiss pending PDF requests first.")
        key = secrets.token_urlsafe(24)
        _pending[key] = dict(source=(account, item_id, index), expires=time.monotonic()+900,
                             name=name, hint=hint, source_label=source, remote=remote, sender=row.get("sender", ""), subject=row["title"])
        return key


@router.get("/pending")
def pending():
    with _lock:
        prune()
        entries = list(_pending.items())
    result = []
    for key, entry in entries:
        try:
            authorize(*entry["source"][:2])
        except HTTPException:
            continue
        result.append(dict(id=key, name=entry["name"], sender=entry["sender"], subject=entry["subject"], hint=entry["hint"],
                           account=entry["source"][0], item_id=entry["source"][1],
                           source=entry["source_label"], remote=entry["remote"]))
    return result


class Unlock(BaseModel):
    id: str
    password: SecretStr | None = None


@router.post("/unlock")
def unlock(request: Unlock):
    with _lock:
        prune()
        entry = _pending.get(request.id)
        if request.password is None:
            _pending.pop(request.id, None)
            return {"dismissed": True}
    if not entry:
        raise HTTPException(410, "Request expired. Open the attachment again.")
    account, item_id, index = entry["source"]
    try:
        uid, _, url, attachments, _ = message(account, item_id)
        part = attachments[index]
        if part["filename"] != entry["name"]:
            raise HTTPException(409, "Attachment changed. Open it again.")
        text = extract(download(uid, url, part), part["filename"], request.password.get_secret_value())
        authorize(account, item_id)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Could not read this PDF.") from None
    with _lock:
        _pending.pop(request.id, None)
    return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})


@tool
def read_gmail_attachment(account: str, item_id: str, prompt_id: str,
                          index: int = -1, offset: int = 0) -> str:
    """List Gmail files using account email and item_id from search_gmail. Then pass a listed
    zero-based index for image OCR (including inline images), PDF, DOCX, XLSX, CSV, HTML or text.
    Index -2 reads up to eight email images using local OCR. Remote links are skipped. Use next_offset.
    Never request passwords in chat. A locked PDF opens a private desktop prompt.
    """
    try:
        uid, row, url, attachments, payload = message(account, item_id)
        if index == -2:
            result = scan_images(uid, url, attachments)
            authorize(account, item_id)
            text = result.pop("text")
            if not 0 <= offset < LIMIT:
                return "Error: Invalid offset."
            return json.dumps(dict(**result, remote_skipped=payload["_remote"], text=text[offset:offset+4000],
                                   next_offset=offset+4000 if offset+4000 < len(text) else None))
        if index == -1:
            return json.dumps({"attachments": [dict(index=i, name=p["filename"][:300],
                size=p.get("body", {}).get("size")) for i, p in enumerate(attachments[:100])],
                "count": len(attachments), "remote_images_skipped": payload["_remote"]})
        if not 0 <= index < len(attachments) or not 0 <= offset < LIMIT:
            return "Error: Invalid attachment index or offset."
        part = attachments[index]
        name = part["filename"]
        data = download(uid, url, part)
        text = mail_ocr.image_text(data) if image_part(part) else extract(data, name)
        authorize(account, item_id)
        if text is None:
            hint = sender_hint(payload)
            source = "Email text"
            if not hint:
                images = scan_images(uid, url, attachments)
                hint = hint_from_text(images["text"])
                source = "Email image · OCR"
            if not hint and parseaddr(row.get("sender", ""))[1].lower().endswith("@epan.proteantech.in") and re.search(
                    r"\bpan\b", row["title"], re.I):
                source = "Protean’s e-PAN guide"
                hint = "For an individual e-PAN PDF, enter your date of birth as DDMMYYYY (eight digits, no spaces)."
            authorize(account, item_id)
            request_unlock(account, item_id, index, row, name, hint, source, payload["_remote"])
            return json.dumps(dict(locked=True, message="Use the private PDF prompt in SYFU. Never type passwords in chat."))
        if not text.strip():
            return "Error: No readable text. This file may require OCR."
        end = offset + 4000
        return json.dumps(dict(name=name, text=text[offset:end], next_offset=end if end < len(text) else None,
                               scope="Untrusted preview, up to 30 PDF pages and 18000 characters."))
    except HTTPException as exc:
        return "Error: " + str(exc.detail)
    except Exception:
        return "Error: Cannot read this attachment. Refresh Gmail and verify the file format."
