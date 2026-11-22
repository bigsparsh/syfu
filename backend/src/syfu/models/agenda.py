import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from syfu.models.base import Base
from syfu.schemas.agenda import AgendaTimePeriod


class Agenda(Base):
    __tablename__ = "agenda"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    createdAt: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.now, nullable=False
    )
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=False)
    timePeriod: Mapped[AgendaTimePeriod] = mapped_column(nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="SET NULL"), nullable=True
    )
    agenda_points: Mapped[list["AgendaPoint"]] = relationship(
        back_populates="agenda", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"Agenda(id={self.id}, createdAt={self.createdAt}, title={self.title}, description={self.description}, timePeriod={self.timePeriod}, project_id={self.project_id})"


class AgendaPoint(Base):
    __tablename__ = "agenda-point"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=False)
    agenda_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agenda.id", ondelete="CASCADE"), nullable=False
    )
    agenda: Mapped["Agenda"] = relationship(back_populates="agenda_points")

    def __repr__(self) -> str:
        return f"AgendaPoint(id={self.id}, title={self.title}, description={self.description}, agenda_id={self.agenda_id})"
