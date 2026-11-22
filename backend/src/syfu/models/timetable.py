import uuid
from datetime import datetime, time

from sqlalchemy import Column, DateTime, String, Table, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.schema import ForeignKey

from syfu.models.base import Base


time_slot_task = Table(
    "time-slot-task",
    Base.metadata,
    Column(
        "time_slot_id",
        Uuid,
        ForeignKey("time-slot.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "task_id",
        Uuid,
        ForeignKey("task.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class TimeTable(Base):
    __tablename__ = "time-table"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dayStartTime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    dayEndTime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    time_table_slots: Mapped[list["TimeSlot"]] = relationship(
        back_populates="table", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"TimeTable(id={self.id}, dayStartTime={self.dayStartTime}, dayEndTime={self.dayEndTime})"


# TODO: Add the working days in the timetable


class TimeSlot(Base):
    __tablename__ = "time-slot"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    timeFrom: Mapped[time] = mapped_column(Time, nullable=False)
    timeTo: Mapped[time] = mapped_column(Time, nullable=False)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=True)
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("time-table.id", ondelete="CASCADE"), nullable=True
    )
    table: Mapped["TimeTable | None"] = relationship(back_populates="time_table_slots")
    tasks: Mapped[list["Task"]] = relationship(
        secondary=time_slot_task, backref="time_slots"
    )

    @property
    def task_ids(self) -> list[uuid.UUID]:
        """IDs of the tasks associated with this slot (for the API schemas)."""
        return [task.id for task in self.tasks]

    def __repr__(self) -> str:
        return f"TimeSlot(id={self.id}, title={self.title}, description={self.description}, timeTo={self.timeTo}, timeFrom={self.timeFrom})"
