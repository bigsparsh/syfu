from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text

from syfu.models.base import Base

DB_PATH = Path(__file__).resolve().parents[3] / "main.db"
db = create_engine(f"sqlite:///{DB_PATH}", echo=False)


@event.listens_for(db, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    # SQLite ignores FOREIGN KEY / ON DELETE CASCADE unless this is on per connection.
    # The tools delete with bulk `DELETE` statements, so the DB-level cascade is what
    # removes the child points / slots of a deleted task, project, agenda or timetable.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _migrate() -> None:
    """Additive migrations for tables that already existed before a column was added.

    `create_all` only creates missing tables; it never alters existing ones.
    """
    insp = inspect(db)
    tables = insp.get_table_names()
    if "time-slot" in tables:
        cols = {c["name"] for c in insp.get_columns("time-slot")}
        if "table_id" not in cols:
            with db.begin() as conn:
                conn.execute(
                    text(
                        'ALTER TABLE "time-slot" ADD COLUMN table_id CHAR(32) '
                        'REFERENCES "time-table" (id) ON DELETE CASCADE'
                    )
                )

    # Optional project association for tasks and agendas.
    for table in ("task", "agenda"):
        if table not in tables:
            continue
        cols = {c["name"] for c in insp.get_columns(table)}
        if "project_id" not in cols:
            with db.begin() as conn:
                conn.execute(
                    text(
                        f'ALTER TABLE "{table}" ADD COLUMN project_id CHAR(32) '
                        'REFERENCES "project" (id) ON DELETE SET NULL'
                    )
                )


def init_db() -> None:
    from syfu import models  # noqa: F401

    Base.metadata.create_all(bind=db)
    _migrate()
