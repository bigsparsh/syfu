import uuid
from datetime import datetime, time

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class TimeTableItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(
        default=None, description="Unique identifier for the timetable entry."
    )
    dayStartTime: datetime = Field(
        description="Start datetime (ISO 8601) of the working day."
    )
    dayEndTime: datetime = Field(
        description="End datetime (ISO 8601) of the working day."
    )
    slots: list["TimeSlotItem"] = Field(
        default_factory=list,
        validation_alias=AliasChoices("slots", "time_table_slots"),
        description="Time slots that belong to this timetable day.",
    )


class TimeTableSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timetables: list[TimeTableItem] = Field(
        default_factory=list, description="List of timetable entries."
    )


class UpdateTimeTableSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(
        description="Unique identifier for the timetable entry."
    )
    dayStartTime: datetime | None = Field(
        default=None, description="Start datetime (ISO 8601) of the working day."
    )
    dayEndTime: datetime | None = Field(
        default=None, description="End datetime (ISO 8601) of the working day."
    )


class TimeSlotItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(
        default=None, description="Unique identifier for the time slot."
    )
    timeFrom: time = Field(
        description="Start time (HH:MM:SS) of the time slot."
    )
    timeTo: time = Field(
        description="End time (HH:MM:SS) of the time slot."
    )
    title: str = Field(
        description="Title of the time slot."
    )
    description: str | None = Field(
        default=None, description="Detailed description of the time slot."
    )
    table_id: uuid.UUID | None = Field(
        default=None,
        description="UUID of the timetable day this slot belongs to (optional).",
    )
    task_ids: list[uuid.UUID] = Field(
        default_factory=list,
        description="UUIDs of the tasks associated with this time slot (optional).",
    )


class TimeSlotSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timeSlots: list[TimeSlotItem] = Field(
        default_factory=list, description="List of time slots."
    )


class UpdateTimeSlotSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(
        description="Unique identifier for the time slot."
    )
    timeFrom: time | None = Field(
        default=None, description="Start time (HH:MM:SS) of the time slot."
    )
    timeTo: time | None = Field(
        default=None, description="End time (HH:MM:SS) of the time slot."
    )
    title: str | None = Field(
        default=None, description="Title of the time slot."
    )
    description: str | None = Field(
        default=None, description="Detailed description of the time slot."
    )
    table_id: uuid.UUID | None = Field(
        default=None,
        description="UUID of the timetable day this slot belongs to (optional).",
    )
    task_ids: list[uuid.UUID] | None = Field(
        default=None,
        description=(
            "UUIDs of the tasks associated with this time slot. "
            "Send an empty list to remove all associations."
        ),
    )


TimeTableItem.model_rebuild()
