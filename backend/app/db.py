from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection

from app.settings import settings

engine = create_engine(settings.database_url)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys = ON")


def fetch_all(sql: str, **params) -> list[dict]:
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def fetch_one(sql: str, **params) -> dict | None:
    rows = fetch_all(sql, **params)
    return rows[0] if rows else None


def execute(sql: str, **params) -> int:
    """Run one statement in its own transaction. Returns the number of rows changed."""
    with engine.begin() as conn:
        return conn.execute(text(sql), params).rowcount


def transaction():
    """Several statements that must all succeed or all fail: `with transaction() as conn: run(conn, ...)`."""
    return engine.begin()


def run(conn: Connection, sql: str, **params) -> int:
    return conn.execute(text(sql), params).rowcount
