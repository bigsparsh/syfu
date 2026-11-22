from fastapi import APIRouter, HTTPException, Query, status

from syfu.api.routers._common import (
    DeleteRequest,
    MessageResponse,
    add_point_routes,
    loads,
    new_prompt_id,
)
from syfu.schemas.agenda import AgendaSchema, UpdateAgendaSchema
from syfu.tools.agenda import (
    create_agendas,
    delete_agendas,
    get_agenda_by_id,
    get_agendas,
    get_agendas_by_title,
    update_agendas,
)
from syfu.tools.points import (
    add_agenda_points,
    delete_agenda_points,
    get_agenda_points,
    update_agenda_points,
)

agendas_router = APIRouter(prefix="/agendas", tags=["agendas"])


@agendas_router.get("")
def list_agendas():
    """Get all agendas with their points (delegates to the `get_agendas` tool)."""
    return loads(get_agendas.func(prompt_id=new_prompt_id()))


@agendas_router.get("/search")
def search_agendas(title: list[str] = Query(...)):
    """Search agendas by title (delegates to the `get_agendas_by_title` tool)."""
    return loads(get_agendas_by_title.func(title, prompt_id=new_prompt_id()))


@agendas_router.get("/{agenda_id}")
def get_agenda(agenda_id: str):
    """Get a single agenda by ID (delegates to the `get_agenda_by_id` tool)."""
    result = loads(get_agenda_by_id.func(agenda_id, prompt_id=new_prompt_id()))
    if not result or isinstance(result, str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agenda with id {agenda_id} not found",
        )
    return result


@agendas_router.post("", status_code=status.HTTP_201_CREATED)
def create_new_agendas(payload: AgendaSchema):
    """Create agendas, optionally with nested `points` (delegates to `create_agendas`)."""
    return loads(create_agendas.func(payload.agendas, prompt_id=new_prompt_id()))


@agendas_router.patch("")
def update_existing_agendas(payload: list[UpdateAgendaSchema]):
    """Update existing agendas (delegates to the `update_agendas` tool)."""
    return MessageResponse(
        message=loads(update_agendas.func(payload, prompt_id=new_prompt_id()))
    )


@agendas_router.delete("")
def delete_agendas_by_ids(payload: DeleteRequest):
    """Delete agendas (and their points) by IDs (delegates to `delete_agendas`)."""
    return MessageResponse(
        message=loads(delete_agendas.func(payload.ids, prompt_id=new_prompt_id()))
    )


add_point_routes(
    agendas_router,
    "agenda",
    get_agenda_points,
    add_agenda_points,
    update_agenda_points,
    delete_agenda_points,
)
