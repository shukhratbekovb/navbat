from httpx import AsyncClient

from tests.conftest import SetAppEnv

# Nothing listens on port 1: connection is refused immediately, no Docker needed.
UNREACHABLE_DB = "postgresql+asyncpg://user:pass@127.0.0.1:1/db"


async def test_health_returns_503_when_db_unavailable(
    client: AsyncClient, set_app_env: SetAppEnv
) -> None:
    set_app_env(UNREACHABLE_DB)

    response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "db": "unavailable"}
