import os
import hashlib
from pathlib import Path
import json

from platformdirs import user_cache_path

from background.utils.cache import ensure_cache_structure

ensure_cache_structure()
cache_path = Path(os.environ.get("SYFU_HOME") or user_cache_path("syfu"))

SYNC_FILE_PATH = cache_path / ".sync_state.json"
LOG_FILE_PATH = cache_path / "logs"
LOG_INGEST_THRESHOLD = 5

IGNORE_TOOLS = ["deep_search", "web_search"]


def check_log_path(path):
    if (path.is_symlink() or path.resolve().parent != LOG_FILE_PATH.resolve()
            or LOG_FILE_PATH.is_junction() or LOG_FILE_PATH.is_symlink()
            or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))):
        raise ValueError("Unexpected log link")


def parse(line, filename, number):
    location = f"{filename}:{number}"
    try:
        item = json.loads(line.decode("utf-8"))
        if not isinstance(item, dict):
            raise ValueError
        tool = item.get("tool_name")
        if not isinstance(tool, str) or not tool.strip() or len(tool) > 200:
            raise ValueError
        if "log_id" in item:
            key = item["log_id"]
            if not isinstance(key, str) or not key.strip() or len(key) > 256:
                raise ValueError
        if "timestamp" in item and not isinstance(item["timestamp"], str):
            raise ValueError
        if tool == "conversation" and ("result" not in item or "input" not in item):
            raise ValueError
        if tool.startswith(("create_", "complete_", "update_")) and "input" not in item:
            raise ValueError
        # Reject unpaired surrogates before they reach SQLite or the provider.
        json.dumps(item, ensure_ascii=False, allow_nan=False).encode()
        item["_source"] = location
        item["_invalid"] = False
        return item
    except (ValueError, RecursionError, OverflowError):
        return {"_source": location, "_invalid": True}


def boundary(stream, offset):
    """Fingerprint the consumed boundary to detect a truncate followed by regrowth."""
    stream.seek(max(0,offset-128))
    data = stream.read(min(offset,128))
    return hashlib.sha256(data).hexdigest()


def resume(stream, state):
    stat = os.fstat(stream.fileno())
    identity = f"{stat.st_dev}:{stat.st_ino}:{getattr(stat,'st_birthtime_ns',0)}"
    number = state.get("last_offset",0)
    offset = state.get("byte_offset")
    if offset is None:
        # Upgrade legacy line cursors once. A shorter replacement starts at zero.
        for _ in range(number):
            if not stream.readline().endswith(b"\n"):
                stream.seek(0)
                return identity,0
    elif (state.get("identity",identity) != identity or not isinstance(offset,int)
          or not 0 <= offset <= stat.st_size or boundary(stream,offset) != state.get("boundary")):
        stream.seek(0)
        return identity,0
    else:
        stream.seek(offset)
    return identity,number


def get_log_data(state=None):
    """Only consume complete physical lines, including quarantined and skipped events."""
    if state is None:
        raw = SYNC_FILE_PATH.read_text(encoding="utf-8").strip()
        state = json.loads(raw) if raw else {"last_file": "", "last_offset": 0}
    logs = []
    paths = sorted(LOG_FILE_PATH.glob("????-??-??.jsonl"))
    for path in paths:
        check_log_path(path)
        if path.name < state["last_file"]:
            continue
        with path.open("rb") as stream:
            identity, number = resume(stream, state if path.name == state["last_file"] else {})
            end = stream.tell()
            while len(logs) < LOG_INGEST_THRESHOLD:
                line = stream.readline()
                if not line or (not line.endswith(b"\n") and path == paths[-1]):
                    break
                number += 1
                end = stream.tell()
                if not line.endswith(b"\n"):
                    logs.append({"_source": f"{path.name}:{number}", "_tail": True})
                    break
                logs.append(parse(line,path.name,number))
            state = dict(last_file=path.name,last_offset=number,byte_offset=end,
                         identity=identity,boundary=boundary(stream,end))
            if len(logs) == LOG_INGEST_THRESHOLD:
                return logs,state
    return logs, state


def repaired(sources):
    """Recheck quarantined lines in place without retaining a copy of their content."""
    import re
    files = {}
    for source in sources:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.jsonl:[1-9][0-9]*", source):
            name, number = source.split(":")
            files.setdefault(name, set()).add(int(number))
    for name, numbers in files.items():
        path = LOG_FILE_PATH / name
        check_log_path(path)
        if not path.exists():
            continue
        with path.open("rb") as stream:
            for i, line in enumerate(stream, 1):
                if i in numbers and line.endswith(b"\n"):
                    row = parse(line, name, i)
                    if not row["_invalid"]:
                        yield row
                if i >= max(numbers):
                    break


def acknowledge(state):
    import tempfile
    with tempfile.NamedTemporaryFile(dir=cache_path, delete=False) as stream:
        stream.write(json.dumps(state).encode())
        pending = Path(stream.name)
    try:
        pending.replace(SYNC_FILE_PATH)
    finally:
        pending.unlink(missing_ok=True)
