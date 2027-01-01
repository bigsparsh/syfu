import os
import json
from pathlib import Path
from threading import Lock
from uuid import uuid4
from datetime import date, datetime
from platformdirs import user_cache_path
from background.utils.cache import ensure_cache_structure

_log_lock = Lock()
LOG_LOCATION = Path(os.environ.get("SYFU_HOME") or user_cache_path("syfu")) / "logs"

ensure_cache_structure()

def create_tool_log(tool_name, input, result, prompt_id):
    dt = str(date.today())
    path = LOG_LOCATION / f"{dt}.jsonl"
    if (LOG_LOCATION.is_symlink() or LOG_LOCATION.is_junction() or path.is_symlink()
            or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))):
        raise ValueError("Unexpected log link")
    with _log_lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            'log_id': str(uuid4()),
            'prompt_id': prompt_id,
            'tool_name': tool_name,
            'result': result,
            'input': input,
            'timestamp': str(datetime.now())
        }) + "\n")