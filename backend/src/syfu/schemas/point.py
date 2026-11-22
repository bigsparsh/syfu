import uuid

from pydantic import BaseModel, ConfigDict, Field


class PointItem(BaseModel):
    """A single point (sub-item / bullet) that belongs to a task, project or agenda."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None = Field(
        default=None, description="Unique identifier for the point."
    )
    title: str = Field(max_length=40, description="Short title of the point.")
    description: str = Field(
        max_length=250, description="Detailed description of the point."
    )


class UpdatePointSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(description="Unique identifier for the point.")
    title: str | None = Field(
        default=None, max_length=40, description="Short title of the point."
    )
    description: str | None = Field(
        default=None, max_length=250, description="Detailed description of the point."
    )
