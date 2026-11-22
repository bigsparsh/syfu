import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from syfu.schemas.point import PointItem


class AgendaTimePeriod(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class AgendaItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(
        default=None, description="Unique identifier for the agenda."
    )
    createdAt: datetime | None = Field(
        default=None, description="Creation datetime of the agenda (set by the server)."
    )
    title: str = Field(max_length=40, description="Title of the agenda.")
    description: str = Field(
        max_length=250, description="Detailed description of the agenda."
    )
    timePeriod: AgendaTimePeriod = Field(
        description="Time period the agenda covers (one of: weekly, monthly, yearly)."
    )
    project_id: uuid.UUID | None = Field(
        default=None,
        description="UUID of the project this agenda is associated with (optional).",
    )
    points: list[PointItem] = Field(
        default_factory=list,
        validation_alias=AliasChoices("points", "agenda_points"),
        description="Points / goals that make up the agenda.",
    )


class AgendaSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agendas: list[AgendaItem] = Field(
        default_factory=list, description="List of agendas."
    )


class UpdateAgendaSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(description="Unique identifier for the agenda.")
    title: str | None = Field(
        default=None, max_length=40, description="Title of the agenda."
    )
    description: str | None = Field(
        default=None, max_length=250, description="Detailed description of the agenda."
    )
    timePeriod: AgendaTimePeriod | None = Field(
        default=None,
        description="Time period the agenda covers (one of: weekly, monthly, yearly).",
    )
    project_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "UUID of the project this agenda is associated with. "
            "Send null to remove the association."
        ),
    )
