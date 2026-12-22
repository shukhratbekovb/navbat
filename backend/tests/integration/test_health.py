import pytest
from httpx import AsyncClient

from tests.conftest import SetAppEnv

pytestmark = pytest.mark.integration


async def test_health_ok_with_real_db(
    client: AsyncClient, set_app_env: SetAppEnv, database_url: str
) -> None:
    set_app_env(database_url)

    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
