"""Index due outbox selection without blocking live writers for the full build.

Predicates are frozen: future routing changes require a corresponding migration.
Concurrent DDL is intentionally not wrapped in the schema-version transaction.
See the worker queue runbook for interrupted/invalid-index recovery.
"""

import sqlalchemy as sa
from alembic import op

revision = "r02a20261112a"
down_revision = "r01a20261108a"
branch_labels = depends_on = None

DIALOGUE = "event_type LIKE 'dialogue.%' ESCAPE '/'"
NOTIFICATIONS = "(event_type LIKE 'notifications.%' ESCAPE '/' OR event_type LIKE 'commerce.receipt.remind/_%' ESCAPE '/')"
SEARCH = "event_type = 'catalog.project'"
DEAD_LETTER = "event_type = 'system.dead_letter'"
MATCHES = {
    "critical": f"NOT ({DIALOGUE} OR {NOTIFICATIONS} OR {SEARCH} OR {DEAD_LETTER})",
    "dialogue": DIALOGUE,
    "notifications": NOTIFICATIONS,
    "search": SEARCH,
    "dead_letter": DEAD_LETTER,
}
PREDICATES = {
    lane: "status IN ('pending', 'published') AND (" + clause + ")"
    for lane, clause in MATCHES.items()
}


def upgrade():
    with op.get_context().autocommit_block():
        for lane, predicate in PREDICATES.items():
            op.create_index(
                "ix_outbox_lane_" + lane,
                "outbox_events",
                ["available_at", "id"],
                postgresql_where=sa.text(predicate),
                postgresql_concurrently=True,
            )


def downgrade():
    with op.get_context().autocommit_block():
        for lane in reversed(PREDICATES):
            op.drop_index(
                "ix_outbox_lane_" + lane,
                table_name="outbox_events",
                postgresql_concurrently=True,
            )
