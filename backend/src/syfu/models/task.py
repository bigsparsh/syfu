import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from syfu.models.base import Base
from syfu.schemas.task import TaskPriority


class Task(Base):
    __tablename__ = "task"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=True)
    assocDate: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    deadline: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    priority: Mapped[TaskPriority] = mapped_column(nullable=False)
    completed: Mapped[bool] = mapped_column(default=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="SET NULL"), nullable=True
    )
    minutes: Mapped[int] = mapped_column(default=30)
    recurrence: Mapped[str] = mapped_column(default="none")
    reminder: Mapped[int | None] = mapped_column()
    completedAt: Mapped[datetime | None] = mapped_column()
    spawned: Mapped[bool] = mapped_column(default=False)
    anchor: Mapped[int | None] = mapped_column()
    task_points: Mapped[list["TaskPoint"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"Task(id={self.id}, title={self.title}, description={self.description}, assocDate: {self.assocDate}, deadline: {self.deadline}, priority: {self.priority}, completed: {self.completed}, project_id: {self.project_id})"


class TaskPoint(Base):
    __tablename__ = "task-point"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("task.id", ondelete="CASCADE"), nullable=False
    )
    task: Mapped["Task"] = relationship(back_populates="task_points")

    def __repr__(self) -> str:
        return f"TaskPoint(id={self.id}, title={self.title}, description={self.description}, task_id={self.task_id})"


class Youtube(Base):
    __tablename__ = "youtube"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    channelName: Mapped[str] = mapped_column(String(30), nullable=False)

    def __repr__(self) -> str:
        return f"Youtube(id={self.id}, channelName={self.channelName})"


class Interest(Base):
    __tablename__ = "interest"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    interestName: Mapped[str] = mapped_column(String(30), nullable=False)
    
    def __repr__(self) -> str:
        return f"Interest(id={self.id}, interestName={self.interestName})"
