"""Encrypted store relationships, immutable policies and fenced seller control."""

from alembic import op

revision = "d04b832e91fa"
down_revision = "d03a742c81ef"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "\nCREATE TABLE store_conversations (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_store_buyer_conversation UNIQUE (store_id, buyer_id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_conversations_buyer_id ON store_conversations (buyer_id)"
    )
    op.execute(
        "CREATE INDEX ix_store_conversations_store_id ON store_conversations (store_id)"
    )
    op.execute(
        "\nCREATE TABLE store_selling_policies (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tproduct_id UUID, \n\tversion INTEGER NOT NULL, \n\trules JSONB NOT NULL, \n\tactor_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(store_id) REFERENCES stores (id), \n\tFOREIGN KEY(product_id) REFERENCES catalog_products (id) ON DELETE CASCADE, \n\tFOREIGN KEY(actor_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_selling_policies_store_id ON store_selling_policies (store_id)"
    )
    op.execute(
        "\nCREATE TABLE store_negotiation_sessions (\n\tid UUID NOT NULL, \n\tconversation_id UUID NOT NULL, \n\tproduct_id UUID NOT NULL, \n\tvariant_id UUID NOT NULL, \n\tunit_id UUID NOT NULL, \n\tquantity NUMERIC(24, 6) NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tcontroller VARCHAR(16) NOT NULL, \n\tepoch INTEGER NOT NULL, \n\tcontrol_token UUID NOT NULL, \n\tlast_seller_activity TIMESTAMP WITH TIME ZONE, \n\tdeadline_id UUID, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(conversation_id) REFERENCES store_conversations (id) ON DELETE CASCADE, \n\tFOREIGN KEY(product_id) REFERENCES catalog_products (id), \n\tFOREIGN KEY(variant_id) REFERENCES catalog_variants (id), \n\tFOREIGN KEY(unit_id) REFERENCES catalog_units (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_negotiation_sessions_conversation_id ON store_negotiation_sessions (conversation_id)"
    )
    op.execute(
        "\nCREATE TABLE store_conversation_messages (\n\tid UUID NOT NULL, \n\tconversation_id UUID NOT NULL, \n\tnegotiation_id UUID, \n\tauthor_id UUID NOT NULL, \n\tauthor_kind VARCHAR(16) NOT NULL, \n\tclient_id UUID NOT NULL, \n\tciphertext TEXT NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_conversation_message_command UNIQUE (conversation_id, author_id, client_id), \n\tFOREIGN KEY(conversation_id) REFERENCES store_conversations (id) ON DELETE CASCADE, \n\tFOREIGN KEY(negotiation_id) REFERENCES store_negotiation_sessions (id) ON DELETE CASCADE, \n\tFOREIGN KEY(author_id) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_conversation_messages_conversation_id ON store_conversation_messages (conversation_id)"
    )
    op.execute(
        "\nCREATE TABLE store_context_facts (\n\tid UUID NOT NULL, \n\tconversation_id UUID NOT NULL, \n\tsource_message_id UUID NOT NULL, \n\tkind VARCHAR(32) NOT NULL, \n\tciphertext TEXT NOT NULL, \n\tconfirmed_by UUID, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(conversation_id) REFERENCES store_conversations (id) ON DELETE CASCADE, \n\tFOREIGN KEY(source_message_id) REFERENCES store_conversation_messages (id) ON DELETE CASCADE, \n\tFOREIGN KEY(confirmed_by) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_context_facts_conversation_id ON store_context_facts (conversation_id)"
    )
    op.execute(
        "\nCREATE TABLE store_seller_reviews (\n\tid UUID NOT NULL, \n\tnegotiation_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tconsented_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tdecided_by UUID, \n\tapproved_total_minor BIGINT, \n\tconditions VARCHAR(1000), \n\texpires_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(negotiation_id) REFERENCES store_negotiation_sessions (id) ON DELETE CASCADE, \n\tFOREIGN KEY(buyer_id) REFERENCES users (id), \n\tFOREIGN KEY(decided_by) REFERENCES users (id)\n)\n\n"
    )
    op.execute(
        "CREATE INDEX ix_store_seller_reviews_negotiation_id ON store_seller_reviews (negotiation_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_policy_scope_version ON store_selling_policies(store_id,coalesce(product_id,'00000000-0000-0000-0000-000000000000'::uuid),version)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_pending_seller_review ON store_seller_reviews(negotiation_id) WHERE state='pending'"
    )
    op.execute(
        "ALTER TABLE store_negotiation_sessions ADD CONSTRAINT ck_negotiation_scope CHECK (quantity>0 AND epoch>0 AND state IN ('open','closed') AND controller IN ('pricepal','seller','manual'))"
    )
    op.execute(
        "ALTER TABLE store_selling_policies ADD CONSTRAINT ck_selling_policy CHECK (version>0 AND jsonb_typeof(rules)='object')"
    )
    op.execute(
        "ALTER TABLE store_conversation_messages ADD CONSTRAINT ck_conversation_author CHECK (author_kind IN ('buyer','seller','system'))"
    )
    op.execute(
        "ALTER TABLE store_context_facts ADD CONSTRAINT ck_context_fact CHECK (kind IN ('preference','reported_claim') AND ((confirmed_by IS NULL)=(confirmed_at IS NULL)))"
    )
    op.execute(
        "ALTER TABLE store_seller_reviews ADD CONSTRAINT ck_seller_review CHECK (state IN ('pending','approved','declined','withdrawn','revoked') AND (state NOT IN ('approved','revoked') OR (approved_total_minor>0 AND expires_at IS NOT NULL AND decided_by IS NOT NULL)))"
    )
    op.execute(
        "CREATE FUNCTION guard_conversation_record() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'Conversation messages and policy versions are immutable'; END; $$ LANGUAGE plpgsql"
    )
    op.execute(
        "CREATE TRIGGER immutable_message BEFORE UPDATE ON store_conversation_messages FOR EACH ROW EXECUTE FUNCTION guard_conversation_record()"
    )
    op.execute(
        "CREATE TRIGGER immutable_policy BEFORE UPDATE ON store_selling_policies FOR EACH ROW EXECUTE FUNCTION guard_conversation_record()"
    )

    op.execute("""CREATE FUNCTION guard_negotiation_scope() RETURNS trigger AS $$
    BEGIN
      IF (NEW.conversation_id,NEW.product_id,NEW.variant_id,NEW.unit_id,NEW.quantity)
         IS DISTINCT FROM (OLD.conversation_id,OLD.product_id,OLD.variant_id,OLD.unit_id,OLD.quantity) THEN
        RAISE EXCEPTION 'Negotiation selection is immutable; start another session';
      END IF;
      IF (NEW.controller,NEW.state,NEW.last_seller_activity,NEW.control_token)
         IS DISTINCT FROM (OLD.controller,OLD.state,OLD.last_seller_activity,OLD.control_token)
         AND NEW.epoch <= OLD.epoch THEN
        RAISE EXCEPTION 'Controller changes must advance the epoch';
      END IF;
      IF NEW.epoch < OLD.epoch OR (NEW.epoch > OLD.epoch AND NEW.control_token = OLD.control_token) THEN
        RAISE EXCEPTION 'Controller epoch and token must advance together';
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_negotiation_scope BEFORE UPDATE ON store_negotiation_sessions FOR EACH ROW EXECUTE FUNCTION guard_negotiation_scope()"
    )


def downgrade():
    op.execute("DROP TABLE store_seller_reviews")
    op.execute("DROP TABLE store_context_facts")
    op.execute("DROP TABLE store_conversation_messages")
    op.execute("DROP TABLE store_negotiation_sessions")
    op.execute("DROP TABLE store_selling_policies")
    op.execute("DROP TABLE store_conversations")
    op.execute("DROP FUNCTION guard_conversation_record()")
    op.execute("DROP FUNCTION IF EXISTS guard_negotiation_scope()")
