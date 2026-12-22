import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.integration


async def test_database_is_reachable(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1


async def test_database_is_postgres(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SHOW server_version"))
    assert result.scalar_one().startswith("17.")
