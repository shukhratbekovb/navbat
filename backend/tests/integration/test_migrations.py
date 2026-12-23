"""Migrations run against real Postgres and stay in sync with models."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from navbat.core.settings import get_settings

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def alembic_config(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Config]:
    """Alembic config pointed at the test Postgres container.

    Sync fixture on purpose: env.py calls asyncio.run(), which needs
    no running event loop. Leaves the DB at `base` afterwards.
    """
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    get_settings.cache_clear()
    config = Config(
        BACKEND_DIR / "alembic.ini",
        toml_file=BACKEND_DIR / "pyproject.toml",
        attributes={"configure_logger": False},
    )
    yield config
    command.downgrade(config, "base")
    get_settings.cache_clear()


def test_single_head(alembic_config: Config) -> None:
    heads = ScriptDirectory.from_config(alembic_config).get_heads()

    assert len(heads) <= 1, f"multiple heads, run `alembic merge`: {heads}"


def test_upgrade_head_and_models_match(alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    # Fails if models changed without a migration (autogenerate would produce ops).
    command.check(alembic_config)


def test_migrations_are_reversible(alembic_config: Config) -> None:
    """Stairway: every migration can go up, down and up again."""
    script = ScriptDirectory.from_config(alembic_config)
    revisions = list(reversed(list(script.walk_revisions())))

    for revision in revisions:
        command.upgrade(alembic_config, revision.revision)
        command.downgrade(alembic_config, "-1")
        command.upgrade(alembic_config, revision.revision)
