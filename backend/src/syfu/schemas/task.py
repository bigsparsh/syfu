import uuid
from typing import Literal
from datetime import datetime
from enum import StrEnum

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from syfu.schemas.point import PointItem


class TaskPriority(StrEnum):
    IMP = "important"
    DOT = "do_it"
    CHL = "chill"


class PlanningFields(BaseModel):
    minutes: int = Field(default=30, ge=1, le=720)
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"
    reminder: int | None = Field(default=None, ge=0, le=10080, description="Minutes before deadline")


class TaskItem(PlanningFields):
    completedAt: datetime | None = None
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(
        default=None, description="Unique identifier for the task."
    )
    title: str = Field(description="Title of the task.")
    description: str | None = Field(
        default=None, description="Detailed description of the task."
    )
    assocDate: datetime | None = Field(
        default=None, description="Associated date with the task."
    )
    deadline: datetime | None = Field(
        default=None, description="Last date and time to finish that task."
    )
    priority: TaskPriority = Field(
        default=TaskPriority.CHL,
        description="Priority of the task according to the importance.",
    )
    completed: bool = Field(
        default=False,
        description="Defaults to False and is the indicator of task completion.",
    )
    project_id: uuid.UUID | None = Field(
        default=None,
        description="UUID of the project this task is associated with (optional).",
    )
    points: list[PointItem] = Field(
        default_factory=list,
        validation_alias=AliasChoices("points", "task_points"),
        description="Sub-points / checklist items of the task.",
    )


class TaskSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tasks: list[TaskItem] = Field(default_factory=list, description="List of tasks.")


class UpdateTaskSchema(PlanningFields):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(description="Unique identifier for the task.")
    title: str | None = Field(default=None, description="Title of the task.")
    description: str | None = Field(
        default=None, description="Detailed description of the task."
    )
    assocDate: datetime | None = Field(
        default=None, description="Associated date with the task."
    )
    deadline: datetime | None = Field(
        default=None, description="Last date and time to finish that task."
    )
    priority: TaskPriority | None = Field(
        default=None,
        description="Priority of the task according to the importance.",
    )
    completed: bool | None = Field(
        default=None,
        description="Defaults to False and is the indicator of task completion.",
    )
    project_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "UUID of the project this task is associated with. "
            "Send null to remove the association."
        ),
    )
