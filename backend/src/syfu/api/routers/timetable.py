import json
from uuid import uuid4

from fastapi import APIRouter

from syfu.tools.timetable import get_time_slots, get_timetables

timetable_router = APIRouter(tags=["timetable"])


def _loads(payload: str):
    """Safely parse a tool's JSON-string return value."""
    try:
        return json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return payload


def _prompt_id() -> str:
    return str(uuid4())


@timetable_router.get("/timetables")
def list_timetables():
    """Get all timetable days (delegates to the `get_timetables` tool)."""
    return _loads(get_timetables.func(prompt_id=_prompt_id()))


@timetable_router.get("/time-slots")
def list_time_slots():
    """Get all time slots (delegates to the `get_time_slots` tool)."""
    return _loads(get_time_slots.func(prompt_id=_prompt_id()))
