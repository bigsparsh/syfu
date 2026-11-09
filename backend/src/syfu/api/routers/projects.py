import json
from uuid import uuid4

from fastapi import APIRouter

from syfu.tools.projects import get_projects

projects_router = APIRouter(prefix="/projects", tags=["projects"])


def _loads(payload: str):
    """Safely parse a tool's JSON-string return value."""
    try:
        return json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return payload


def _prompt_id() -> str:
    return str(uuid4())


@projects_router.get("")
def list_projects():
    """Get all projects (delegates to the `get_projects` tool)."""
    return _loads(get_projects.func(prompt_id=_prompt_id()))
