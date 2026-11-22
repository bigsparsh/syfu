import enum
import uuid

from sqlalchemy import Boolean, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from syfu.models.base import Base


class SDLCModel(enum.Enum):
    CWTR = 'classic-waterfall'
    IWTR = 'interactive-waterfall'
    SPRL = 'spiral'


class Project(Base):
    __tablename__ = "project"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(
        String(40),
        nullable=False
    )
    description: Mapped[str] = mapped_column(
        String(250),
        nullable=True
    )
    sdlcModel: Mapped[SDLCModel] = mapped_column()
    # TODO: Add ideapoints and techstack for the project
    aiTickets: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True
    )
    project_points: Mapped[list["ProjectPoint"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f'Project(id={self.id}, title={self.title}, description={self.description}, sdlcModel={self.sdlcModel}, aiTickets={self.aiTickets})'


class ProjectPoint(Base):
    __tablename__ = "project-point"
    __table_args__ = {"extend_existing": True}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(250), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), nullable=False
    )
    project: Mapped["Project"] = relationship(back_populates="project_points")

    def __repr__(self) -> str:
        return f"ProjectPoint(id={self.id}, title={self.title}, description={self.description}, project_id={self.project_id})"
