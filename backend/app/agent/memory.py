"""Where LangGraph keeps each conversation's state between turns."""

import asyncio
import sys
from contextlib import asynccontextmanager

from app.settings import settings


def _psycopg_url(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _check_windows_loop() -> None:
    """psycopg's async mode can't use Windows' default event loop; fail with the fix instead of a stack trace."""
    if sys.platform == "win32" and isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop):
        raise RuntimeError("PostgreSQL on Windows needs the selector event loop. Start the server with: "
                           "uv run uvicorn app.main:app --reload --loop asyncio:SelectorEventLoop")


@asynccontextmanager
async def agent_memory():
    if settings.uses_postgres:
        _check_windows_loop()
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        async with AsyncPostgresSaver.from_conn_string(_psycopg_url(settings.database_url)) as memory:
            await memory.setup()
            yield memory
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_path) as memory:
            yield memory
