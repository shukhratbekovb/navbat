"""btree_gist and minute_of_day

- btree_gist: lets GiST indexes / EXCLUDE constraints mix scalar columns
  (=) with ranges (&&), e.g. "no overlapping bookings for the same resource".
- minute_of_day(time): minutes since midnight (seconds are dropped),
  09:30 -> 570. IMMUTABLE + PARALLEL SAFE, so it can be used in indexes,
  generated columns and constraints; as a plain SQL function it is inlined.

Revision ID: a620af4625c3
Revises: 103f46d3ef3a
Create Date: 2026-12-23 11:08:00+00:00
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a620af4625c3"
down_revision: str | Sequence[str] | None = "103f46d3ef3a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Trusted extension (PG 13+): needs CREATE on the database, not superuser.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute(
        """
        CREATE FUNCTION minute_of_day(t time) RETURNS int
        LANGUAGE sql IMMUTABLE PARALLEL SAFE
        AS $$ SELECT (extract(hour FROM t) * 60 + extract(minute FROM t))::int $$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION minute_of_day(time)")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
