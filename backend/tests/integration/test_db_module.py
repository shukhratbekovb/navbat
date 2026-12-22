import pytest
from sqlalchemy import text

from navbat.core.db import get_session
from tests.conftest import SetAppEnv

pytestmark = pytest.mark.integration


async def test_get_session_executes_query(set_app_env: SetAppEnv, database_url: str) -> None:
    set_app_env(database_url)

    async for session in get_session():
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1
