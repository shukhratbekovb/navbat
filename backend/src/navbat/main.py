import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from navbat.api.problems import PROBLEM_RESPONSES, install_problem_handlers
from navbat.core.db import dispose_engine, get_engine

HEALTH_DB_TIMEOUT = 2  # seconds


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Navbat API",
        version="0.1.0",
        lifespan=lifespan,
        responses=PROBLEM_RESPONSES,
    )
    install_problem_handlers(app)

    @app.get("/health")
    async def health() -> JSONResponse:
        try:
            async with asyncio.timeout(HEALTH_DB_TIMEOUT):
                async with get_engine().connect() as conn:
                    await conn.execute(text("SELECT 1"))
        except (OSError, TimeoutError, SQLAlchemyError):
            return JSONResponse({"status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    return app


app = create_app()
