"""CRUD tools for the "point" child tables (task-point, project-point, agenda-point).

All three tables share the same shape (id, title, description, <parent>_id), so
the tools are generated from a single factory instead of being copy-pasted.
"""

import json
import uuid

from langchain_core.tools import StructuredTool
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from syfu.core.db import db
from syfu.models.agenda import Agenda, AgendaPoint
from syfu.models.project import Project, ProjectPoint
from syfu.models.task import Task, TaskPoint
from syfu.schemas.point import PointItem, UpdatePointSchema
from syfu.utils.file_handling import create_tool_log


def _make_point_tools(entity: str, parent_model, point_model, fk: str):
    """Build add/update/delete tools for one kind of point."""

    def add_points(parent_id: str, points: list[PointItem], prompt_id: str) -> str:
        print(f"[tool-invoke][add_{entity}_points]")
        try:
            pid = uuid.UUID(parent_id.strip())
        except Exception as err:
            return f"Error parsing {entity} ID: {err}"

        input_log = json.dumps(
            {"parent_id": parent_id, "points": [p.model_dump(mode="json") for p in points]}
        )
        with Session(db) as session:
            if session.get(parent_model, pid) is None:
                res = f"Error: {entity} with id {parent_id} not found"
                create_tool_log(f"add_{entity}_points", input_log, res, prompt_id)
                return res
            rows = [
                point_model(**p.model_dump(exclude_none=True), **{fk: pid})
                for p in points
            ]
            session.add_all(rows)
            session.commit()
            for row in rows:
                session.refresh(row)
            res = json.dumps(
                [PointItem.model_validate(r).model_dump(mode="json") for r in rows]
            )
        create_tool_log(f"add_{entity}_points", input_log, res, prompt_id)
        return res

    def owns_points(session, parent_id, ids):
        if session.get(parent_model, parent_id) is None:
            return False
        owned = session.scalars(select(point_model.id).where(
            getattr(point_model, fk) == parent_id, point_model.id.in_(ids)
        ))
        return set(owned) == set(ids)

    def update_points(points: list[UpdatePointSchema], prompt_id: str, parent_id: uuid.UUID | None = None) -> str:
        print(f"[tool-invoke][update_{entity}_points]")
        mappings = [
            {k: v for k, v in p.model_dump(exclude_unset=True).items() if v is not None}
            for p in points
        ]
        with Session(db) as session:
            if parent_id and not owns_points(session, parent_id, [m["id"] for m in mappings]):
                return "Error: point or parent not found"
            session.bulk_update_mappings(point_model, mappings)
            session.commit()
        res = f"Successfully updated {entity} points with IDs {[str(m['id']) for m in mappings]}"
        create_tool_log(
            f"update_{entity}_points", json.dumps(mappings, default=str), res, prompt_id
        )
        return res

    def delete_points(ids: list[str], prompt_id: str, parent_id: uuid.UUID | None = None) -> str:
        print(f"[tool-invoke][delete_{entity}_points]")
        try:
            uuids = [uuid.UUID(i.strip()) for i in ids]
        except Exception as err:
            return f"Error occured: {err}"
        with Session(db) as session:
            if parent_id and not owns_points(session, parent_id, uuids):
                return "Error: point or parent not found"
            if session.execute(delete(point_model).where(point_model.id.in_(uuids))).rowcount != len(set(uuids)):
                return "Error: record not found"
            session.commit()
        res = f"Successfully deleted {entity} points with IDs {ids}"
        create_tool_log(f"delete_{entity}_points", json.dumps(ids), res, prompt_id)
        return res

    def get_points(parent_id: str, prompt_id: str) -> str:
        print(f"[tool-invoke][get_{entity}_points]")
        try:
            pid = uuid.UUID(parent_id.strip())
        except Exception as err:
            return f"Error parsing {entity} ID: {err}"
        with Session(db) as session:
            if session.get(parent_model, pid) is None:
                return "Error: parent not found"
            rows = session.scalars(
                select(point_model).where(getattr(point_model, fk) == pid)
            ).all()
            res = json.dumps(
                [PointItem.model_validate(r).model_dump(mode="json") for r in rows]
            )
        create_tool_log(f"get_{entity}_points", parent_id, res, prompt_id)
        return res

    return (
        StructuredTool.from_function(
            func=get_points,
            name=f"get_{entity}_points",
            description=(
                f"Get all the points (sub-items) of a single {entity}.\n"
                f"Args:\n    parent_id (str): UUID of the {entity}."
            ),
        ),
        StructuredTool.from_function(
            func=add_points,
            name=f"add_{entity}_points",
            description=(
                f"Add points (sub-items) to an existing {entity}.\n"
                f"Args:\n    parent_id (str): UUID of the {entity}.\n"
                "    points: [{title (str, max 40 chars), description (str, max 250 chars)}, ...]\n"
                "Returns the created points."
            ),
        ),
        StructuredTool.from_function(
            func=update_points,
            name=f"update_{entity}_points",
            description=(
                f"Update existing points of a {entity}.\n"
                "Args:\n    points: [{id (uuid), title (str | None), description (str | None)}, ...]"
            ),
        ),
        StructuredTool.from_function(
            func=delete_points,
            name=f"delete_{entity}_points",
            description=(
                f"Delete points of a {entity} by their ids.\n"
                "Args:\n    ids (list[str]): UUIDs of the points to delete."
            ),
        ),
    )


get_task_points, add_task_points, update_task_points, delete_task_points = (
    _make_point_tools("task", Task, TaskPoint, "task_id")
)
(
    get_project_points,
    add_project_points,
    update_project_points,
    delete_project_points,
) = _make_point_tools("project", Project, ProjectPoint, "project_id")
get_agenda_points, add_agenda_points, update_agenda_points, delete_agenda_points = (
    _make_point_tools("agenda", Agenda, AgendaPoint, "agenda_id")
)

POINT_TOOLS = [
    get_task_points,
    add_task_points,
    update_task_points,
    delete_task_points,
    get_project_points,
    add_project_points,
    update_project_points,
    delete_project_points,
    get_agenda_points,
    add_agenda_points,
    update_agenda_points,
    delete_agenda_points,
]
