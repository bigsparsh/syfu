import json
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from syfu.schemas.point import PointItem, UpdatePointSchema


class MessageResponse(BaseModel):
    """Structured response for mutations performed through the tools."""

    message: str


class DeleteRequest(BaseModel):
    """Request body for deleting one or more rows by id."""

    ids: list[str] = Field(description="UUIDs of the rows to be deleted.")


def loads(payload: str):
    """Safely parse a tool's JSON-string return value."""
    try:
        return raise_on_tool_error(json.loads(payload))
    except (json.JSONDecodeError, TypeError):
        return raise_on_tool_error(payload)


def new_prompt_id() -> str:
    """Tool calls are logged against a prompt id; API calls get their own."""
    return str(uuid4())


def raise_on_tool_error(result):
    """Tools report failures as plain strings starting with "Error"."""
    if isinstance(result, str) and result.startswith("Error"):
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in result
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=result)
    return result


def add_point_routes(router: APIRouter, entity: str, get_t, add_t, update_t, delete_t):
    """Register `/{id}/points` CRUD routes for a task / project / agenda router."""

    def _list(parent_id: str):
        return raise_on_tool_error(
            loads(get_t.func(parent_id, prompt_id=new_prompt_id()))
        )

    def _add(parent_id: str, points: list[PointItem]):
        return raise_on_tool_error(
            loads(add_t.func(parent_id, points, prompt_id=new_prompt_id()))
        )

    def _update(parent_id: UUID, points: list[UpdatePointSchema]):
        return MessageResponse(
            message=raise_on_tool_error(
                loads(update_t.func(points, parent_id=parent_id, prompt_id=new_prompt_id()))
            )
        )

    def _delete(parent_id: UUID, payload: DeleteRequest):
        return MessageResponse(
            message=raise_on_tool_error(
                loads(delete_t.func(payload.ids, parent_id=parent_id, prompt_id=new_prompt_id()))
            )
        )

    path = "/{parent_id}/points"
    router.add_api_route(
        path, _list, methods=["GET"], name=f"list_{entity}_points",
        summary=f"List the points of a {entity}",
    )
    router.add_api_route(
        path, _add, methods=["POST"], status_code=status.HTTP_201_CREATED,
        name=f"add_{entity}_points", summary=f"Add points to a {entity}",
    )
    router.add_api_route(
        path, _update, methods=["PATCH"], name=f"update_{entity}_points",
        summary=f"Update points of a {entity}",
    )
    router.add_api_route(
        path, _delete, methods=["DELETE"], name=f"delete_{entity}_points",
        summary=f"Delete points of a {entity}",
    )
