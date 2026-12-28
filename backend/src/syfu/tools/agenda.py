import json
import uuid

from langchain_core.tools import tool
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from syfu.core.db import db
from syfu.models.agenda import Agenda, AgendaPoint
from syfu.schemas.agenda import AgendaItem, UpdateAgendaSchema
from syfu.utils.file_handling import create_tool_log


def _dump(agendas) -> str:
    return json.dumps(
        [AgendaItem.model_validate(a).model_dump(mode="json") for a in agendas]
    )


@tool()
def get_agendas(prompt_id: str) -> str:
    """This function is used to get all the agendas (weekly / monthly / yearly goals).

    Returns:
        List[dict]: A list of all the agendas with their points.
    """
    print("[tool-invoke][get_agendas]")
    with Session(db) as session:
        agendas = session.scalars(select(Agenda).order_by(Agenda.createdAt)).all()
        res = _dump(agendas)
        create_tool_log("get_agendas", "None", res, prompt_id)
        return res


@tool()
def get_agendas_by_title(title: list[str], prompt_id: str) -> str:
    """This function is used to get all the agendas matching a certain title.
    Agrs:
        title (list[str]): Titles related to the agenda that you want to search.

    Returns:
        list[dict]: A list of all the agendas that match the title.
    """
    print("[tool-invoke][get_agendas_by_title]")
    if not title:
        return json.dumps([])
    with Session(db) as session:
        agendas = session.scalars(
            select(Agenda).where(or_(*[Agenda.title.ilike(f"%{t}%") for t in title]))
        ).all()
        res = _dump(agendas)
        create_tool_log("get_agendas_by_title", json.dumps(title), res, prompt_id)
        return res


@tool()
def get_agenda_by_id(id: str, prompt_id: str) -> str:
    """This function is used to get a single agenda with the matching id.
    Agrs:
        id (str): UUID as string of the agenda that you want to search.

    Returns:
        dict: The agenda that matches the given id.
    """
    print("[tool-invoke][get_agenda_by_id]")
    try:
        uid = uuid.UUID(id.strip())
    except Exception as err:
        return f"Error parsing agenda ID: {err}"
    with Session(db) as session:
        agenda = session.get(Agenda, uid)
        res = (
            json.dumps(AgendaItem.model_validate(agenda).model_dump(mode="json"))
            if agenda
            else json.dumps([])
        )
        create_tool_log("get_agenda_by_id", id, res, prompt_id)
        return res


@tool("create_agendas")
def create_agendas(agendas: list[AgendaItem], prompt_id: str) -> str:
    """this is the function which is used to create new agendas.

    args:
        agendas: [
            {
                id (optional[uuid.UUID], optional): unique identifier for the agenda. defaults to none.
                title (str): title of the agenda (max 40 chars).
                description (str): detailed description of the agenda (max 250 chars).
                timePeriod (str): one of weekly, monthly, yearly.
                project_id (optional[uuid], optional): uuid of the project this agenda is associated with. defaults to none.
                points (optional[list], optional): points of the agenda: [{title (str), description (str)}]. defaults to [].
            },
            ...
        ]

    returns:
        dict: the agendas that were just now created are returned
    """
    print("[tool-invoke][create_agendas]")
    input_log = json.dumps([a.model_dump(mode="json") for a in agendas])
    with Session(db) as session:
        rows = [
            Agenda(
                **a.model_dump(exclude={"points", "createdAt"}, exclude_none=True),
                agenda_points=[
                    AgendaPoint(**p.model_dump(exclude_none=True)) for p in a.points
                ],
            )
            for a in agendas
        ]
        session.add_all(rows)
        session.commit()
        for row in rows:
            session.refresh(row)
        res = _dump(rows)
        create_tool_log("create_agendas", input_log, res, prompt_id)
        return res


@tool("delete_agendas")
def delete_agendas(ids: list[str], prompt_id: str) -> str:
    """
    this function is used to delete all the agendas (and their points) with the given ids.
    args:
        ids (list[str]): uuids of all the agendas to be deleted

    returns: str
    """
    print("[tool-invoke][delete_agendas]")
    try:
        uuids = [uuid.UUID(i.strip()) for i in ids]
    except Exception as err:
        return f"Error occured: {err}"
    with Session(db) as session:
        if session.execute(delete(Agenda).where(Agenda.id.in_(uuids))).rowcount != len(set(uuids)):
            return "Error: record not found"
        session.commit()
        res = f"Successfully deleted agendas with IDs {ids}"
        create_tool_log("delete_agendas", json.dumps(ids), res, prompt_id)
        return res


@tool("update_agendas")
def update_agendas(agendas: list[UpdateAgendaSchema], prompt_id: str) -> str:
    """this is the function which is used to update agendas.

    args:
        agendas: [
            {
                id (uuid.UUID): unique identifier for the agenda.
                title (str | None): title of the agenda. defaults to none.
                description (str | None): detailed description of the agenda. defaults to none.
                timePeriod (str | None): one of weekly, monthly, yearly. defaults to none.
                project_id (uuid | None): uuid of the associated project; null removes the association. defaults to none.
            },
            ...
        ]

    returns: str
    """
    print("[tool-invoke][update_agendas]")
    mappings = [
        {
            k: v
            for k, v in a.model_dump(exclude_unset=True).items()
            if v is not None or k == "project_id"
        }
        for a in agendas
    ]
    with Session(db) as session:
        session.bulk_update_mappings(Agenda, mappings)
        session.commit()
    res = f"Successfully updated all the entries of the IDs {[str(x['id']) for x in mappings]}"
    create_tool_log("update_agendas", json.dumps(mappings, default=str), res, prompt_id)
    return res
