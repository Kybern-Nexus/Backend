"""Durable outbox, receipts, replay audit and deadlines."""

from alembic import op

revision = "c42d7e108fa3"
down_revision = "b91e2a7c604d"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "\nCREATE TABLE outbox_events (\n\tid UUID NOT NULL, \n\tevent_type VARCHAR(96) NOT NULL, \n\tschema_version INTEGER DEFAULT '1' NOT NULL, \n\trefs JSONB NOT NULL, \n\tstatus VARCHAR(16) DEFAULT 'pending' NOT NULL, \n\tavailable_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tcompleted_at TIMESTAMP WITH TIME ZONE, \n\tpublish_attempts INTEGER DEFAULT '0' NOT NULL, \n\thandler_attempts INTEGER DEFAULT '0' NOT NULL, \n\tmax_attempts INTEGER DEFAULT '5' NOT NULL, \n\tlast_error_class VARCHAR(96), \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_outbox_state CHECK (status IN ('pending','published','completed','dead')), \n\tCONSTRAINT ck_outbox_attempts CHECK (publish_attempts >= 0 AND handler_attempts >= 0 AND max_attempts > 0)\n)\n\n"
    )
    op.execute("CREATE INDEX ix_outbox_due ON outbox_events (status, available_at)")
    op.execute(
        "\nCREATE TABLE inbox_receipts (\n\tevent_id UUID NOT NULL, \n\thandler VARCHAR(96) NOT NULL, \n\tcompleted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (event_id), \n\tFOREIGN KEY(event_id) REFERENCES outbox_events (id)\n)\n\n"
    )
    op.execute(
        "\nCREATE TABLE work_replay_audit (\n\tid UUID NOT NULL, \n\tevent_id UUID NOT NULL, \n\tactor_id UUID NOT NULL, \n\treason_code VARCHAR(96) NOT NULL, \n\tprevious_handler_attempts INTEGER NOT NULL, \n\tprevious_publish_attempts INTEGER NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(event_id) REFERENCES outbox_events (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_work_replay_audit_event_id ON work_replay_audit (event_id)"
    )
    op.execute(
        "\nCREATE TABLE persisted_deadlines (\n\tid UUID NOT NULL, \n\tevent_id UUID NOT NULL, \n\tevent_type VARCHAR(96) NOT NULL, \n\trefs JSONB NOT NULL, \n\tdue_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tstatus VARCHAR(16) DEFAULT 'pending' NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_deadline_state CHECK (status IN ('pending','emitted','cancelled')), \n\tUNIQUE (event_id)\n)\n\n"
    )
    op.execute("CREATE INDEX ix_deadlines_due ON persisted_deadlines (status, due_at)")


def downgrade():
    op.drop_table("persisted_deadlines")
    op.drop_table("work_replay_audit")
    op.drop_table("inbox_receipts")
    op.drop_table("outbox_events")
