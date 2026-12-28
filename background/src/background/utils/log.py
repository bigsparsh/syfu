import os
from pathlib import Path
import json
from itertools import islice

from platformdirs import user_cache_path

from background.utils.cache import ensure_cache_structure

ensure_cache_structure()
cache_path = Path(os.environ.get("SYFU_HOME") or user_cache_path("syfu"))

SYNC_FILE_PATH = cache_path / ".sync_state.json"
LOG_FILE_PATH = cache_path / "logs"
LOG_INGEST_THRESHOLD = 5

IGNORE_TOOLS = ["deep_search", "web_search"]


def get_log_data(state=None):
    """Read a batch without acknowledging it. Offsets count physical lines."""
    if state is None:
        raw = SYNC_FILE_PATH.read_text(encoding="utf-8").strip()
        state = json.loads(raw) if raw else {"last_file": "", "last_offset": 0}
    logs = []
    for path in sorted(LOG_FILE_PATH.glob("????-??-??.jsonl")):
        if path.name < state["last_file"]:
            continue
        offset = state["last_offset"] if path.name == state["last_file"] else 0
        with path.open(encoding="utf-8") as stream:
            for line in islice(stream, offset, None):
                if not line.endswith("\n"):
                    return logs, state  # writer still appending
                record = json.loads(line)
                offset += 1
                state = {"last_file": path.name, "last_offset": offset}
                if record["tool_name"] not in IGNORE_TOOLS:
                    logs.append(record)
                    if len(logs) == LOG_INGEST_THRESHOLD:
                        return logs, state
    return logs, state


def acknowledge(state):
    pending = SYNC_FILE_PATH.with_suffix(".tmp")
    pending.write_text(json.dumps(state), encoding="utf-8")
    pending.replace(SYNC_FILE_PATH)
