"""Stable conversation participants and audited guest ownership claims."""

from alembic import op

revision = "r01a20261108a"
down_revision = "e05e20261107e"
branch_labels = depends_on = None
REFS = [
    ("store_conversations", "buyer_id"),
    ("store_conversation_messages", "author_id"),
    ("store_context_facts", "confirmed_by"),
    ("store_seller_reviews", "buyer_id"),
    ("negotiation_offers", "issuer_id"),
]


def upgrade():
    op.execute("""CREATE TABLE conversation_participants (
      id UUID PRIMARY KEY, user_id UUID REFERENCES users(id) ON DELETE CASCADE,
      guest_id UUID UNIQUE REFERENCES anonymous_sessions(id) ON DELETE CASCADE,
      CHECK ((guest_id IS NULL AND user_id IS NOT NULL AND user_id=id) OR (guest_id IS NOT NULL AND guest_id=id)))""")
    op.execute(
        "CREATE INDEX ix_conversation_participants_user_id ON conversation_participants(user_id)"
    )
    op.execute(
        "INSERT INTO conversation_participants(id,user_id) SELECT id,id FROM users"
    )
    op.execute("""CREATE FUNCTION create_conversation_participant() RETURNS trigger AS $$ BEGIN
      INSERT INTO conversation_participants(id,user_id) VALUES(NEW.id,NEW.id); RETURN NEW;
      END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER user_conversation_participant AFTER INSERT ON users FOR EACH ROW EXECUTE FUNCTION create_conversation_participant()"
    )
    op.execute("""CREATE TABLE conversation_guest_claims (
      participant_id UUID PRIMARY KEY REFERENCES conversation_participants(id) ON DELETE CASCADE,
      user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE, claimed_at TIMESTAMPTZ NOT NULL)""")
    op.execute("""CREATE FUNCTION guard_conversation_claim() RETURNS trigger AS $$ BEGIN
      IF TG_OP<>'INSERT' THEN
        IF TG_OP='DELETE' AND pg_trigger_depth()>1 THEN RETURN OLD; END IF;
        RAISE EXCEPTION 'Retain immutable conversation claim';
      END IF;
      PERFORM 1 FROM conversation_participants p JOIN anonymous_sessions g ON g.id=p.guest_id
        JOIN users u ON u.id=NEW.user_id WHERE p.id=NEW.participant_id AND p.user_id IS NULL
        AND g.linked_user_id=NEW.user_id AND g.linked_at=NEW.claimed_at AND g.expires_at>NEW.claimed_at
        AND u.is_active AND u.email_verified AND u.deleted_at IS NULL;
      IF NOT FOUND THEN RAISE EXCEPTION 'Verified guest claim required'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_conversation_claim BEFORE INSERT OR UPDATE OR DELETE ON conversation_guest_claims FOR EACH ROW EXECUTE FUNCTION guard_conversation_claim()"
    )
    op.execute("""CREATE FUNCTION guard_conversation_participant() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.guest_id IS NOT NULL AND NEW.user_id IS NOT NULL THEN RAISE EXCEPTION 'Claim guest after creation'; END IF;
      ELSE
        IF NEW.id<>OLD.id OR NEW.guest_id IS DISTINCT FROM OLD.guest_id OR OLD.user_id IS NOT NULL
          OR NEW.user_id IS NULL OR NOT EXISTS(SELECT 1 FROM conversation_guest_claims c
            WHERE c.participant_id=NEW.id AND c.user_id=NEW.user_id)
          THEN RAISE EXCEPTION 'Conversation identity/claim is immutable'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_conversation_participant BEFORE INSERT OR UPDATE ON conversation_participants FOR EACH ROW EXECUTE FUNCTION guard_conversation_participant()"
    )
    for table, column in REFS:
        name = f"{table}_{column}_fkey"
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(
            name, table, "conversation_participants", [column], ["id"]
        )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM conversation_participants WHERE guest_id IS NOT NULL) THEN RAISE EXCEPTION 'Guest history requires retained participant schema'; END IF; END $$"
    )
    for table, column in REFS:
        name = f"{table}_{column}_fkey"
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(name, table, "users", [column], ["id"])
    op.execute("DROP TRIGGER user_conversation_participant ON users")
    op.execute("DROP FUNCTION create_conversation_participant()")
    op.drop_table("conversation_guest_claims")
    op.drop_table("conversation_participants")
    op.execute("DROP FUNCTION guard_conversation_claim()")
    op.execute("DROP FUNCTION guard_conversation_participant()")
