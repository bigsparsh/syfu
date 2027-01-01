"""Chat tools for the same flexible schedule used in the dashboard."""

import json
from datetime import date
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from langchain_core.tools import tool

from syfu import quarters


@tool
def get_quarters(day: date, prompt_id: str) -> str:
    """Read daily Q1–Q4 hours, goals, flexible tasks and fixed appointments by ISO date."""
    data = quarters.read(day)
    for block in data["blocks"]:
        for row in block["fixed"]:
            if str(row["id"]).startswith("google-"):
                row["title"] = "Busy"
    blocks = data["settings"].blocks(day)
    return json.dumps(
        jsonable_encoder(
            [
                dict(quarter=i + 1, hours=b, goal=data["goals"][i], **data["blocks"][i])
                for i, b in enumerate(blocks)
            ]
        )
    )


@tool
def assign_quarter(
    day: date, task_id: UUID, quarter: int, prompt_id: str, minutes: int | None = None
) -> str:
    """Assign or move an existing flexible task to quarter 1–4 on a date. Use 0 to unassign."""
    try:
        item = quarters.Move(
            id=task_id, q=quarter - 1 if quarter else None, estimate=minutes
        )
        quarters.move(day, [item])
    except HTTPException as exc:
        return "Error: " + str(exc.detail)
    except ValueError:
        return "Error: Use quarters 1–4, or 0 to unassign, and positive minutes."
    return "Quarter assignment updated."
