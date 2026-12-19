from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added after a table first shipped. create_all() doesn't alter existing tables, so a
# database from an earlier version gets them here (SQLite and Postgres). Use Alembic in prod.
ADDED_COLUMNS = {
    "tasks": {"effort_hours": "FLOAT"},
    "deployments": {"change_type": "VARCHAR(20) DEFAULT '' NOT NULL"},
    "agent_runs": {
        "model_plan": "VARCHAR(60) DEFAULT 'mix' NOT NULL",
        "current_step": "VARCHAR(200) DEFAULT '' NOT NULL",
    },
}


def ensure_columns(bind=None) -> None:
    bind = bind or engine
    insp = inspect(bind)
    with bind.begin() as conn:
        for table, cols in ADDED_COLUMNS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
