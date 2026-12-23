"""Custom migration checks on top of pytest-alembic's built-in tests.

pytest-alembic's experimental `downgrade_leaves_no_trace` is not compatible
with SQLAlchemy 2.1, so the same idea is implemented here with the public
runner API: every downgrade must restore the exact schema it started from.
"""

import asyncio
from typing import Any

import pytest
from pytest_alembic import MigrationContext
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration

Schema = dict[str, dict[str, Any]]


def _snapshot(connection: Connection) -> Schema:
    """Tables with columns, PK, FKs, indexes, unique and check constraints."""
    insp = inspect(connection)
    schema: Schema = {}
    for table in sorted(insp.get_table_names()):
        if table == "alembic_version":
            continue
        schema[table] = {
            "columns": [
                (c["name"], str(c["type"]), c["nullable"], c.get("default"))
                for c in insp.get_columns(table)
            ],
            "pk": insp.get_pk_constraint(table),
            "fks": sorted(insp.get_foreign_keys(table), key=lambda fk: str(fk["name"])),
            "indexes": sorted(insp.get_indexes(table), key=lambda ix: str(ix["name"])),
            "uniques": sorted(insp.get_unique_constraints(table), key=lambda u: str(u["name"])),
            "checks": sorted(insp.get_check_constraints(table), key=lambda c: str(c["name"])),
        }
    for enum in insp.get_enums() if hasattr(insp, "get_enums") else []:
        schema[f"enum:{enum['name']}"] = {"labels": enum["labels"]}

    # Not visible to the inspector / autogenerate: extensions and own functions.
    extensions = connection.execute(
        text("SELECT extname FROM pg_extension WHERE extname <> 'plpgsql' ORDER BY 1")
    ).scalars()
    for name in extensions:
        schema[f"extension:{name}"] = {}
    functions = connection.execute(
        text(
            """
            SELECT p.oid::regprocedure::text, pg_get_functiondef(p.oid)
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            LEFT JOIN pg_depend d ON d.objid = p.oid AND d.deptype = 'e'
            WHERE n.nspname = 'public' AND d.objid IS NULL  -- skip extension members
            ORDER BY 1
            """
        )
    )
    for signature, definition in functions:
        schema[f"function:{signature}"] = {"definition": definition}
    return schema


def snapshot(engine: AsyncEngine) -> Schema:
    """Schema snapshot taken in its own event loop (pytest-alembic tests are sync)."""

    async def run() -> Schema:
        async with engine.connect() as connection:
            return await connection.run_sync(_snapshot)

    return asyncio.run(run())


def test_every_downgrade_restores_previous_schema(
    alembic_runner: MigrationContext, alembic_engine: AsyncEngine
) -> None:
    """For each revision: schema before upgrade == schema after its downgrade."""
    revisions = [r for r in alembic_runner.history.revisions if r not in ("base", "heads")]
    assert revisions, "no migrations found"

    alembic_runner.migrate_down_to("base")
    for revision in revisions:
        before = snapshot(alembic_engine)

        alembic_runner.migrate_up_to(revision)
        alembic_runner.migrate_down_one()
        after = snapshot(alembic_engine)

        assert after == before, f"downgrade of {revision} left traces in the schema"
        alembic_runner.migrate_up_to(revision)


def test_full_upgrade_and_downgrade_to_base(
    alembic_runner: MigrationContext, alembic_engine: AsyncEngine
) -> None:
    """All migrations go up to head, then all the way back to an empty DB."""
    alembic_runner.migrate_up_to("heads")
    assert alembic_runner.current in alembic_runner.heads

    alembic_runner.migrate_down_to("base")
    assert alembic_runner.current == "base"
    assert snapshot(alembic_engine) == {}
