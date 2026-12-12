"""Persist bounded, account- or session-owned Copilot context."""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE copilot_conversations (
            id uuid PRIMARY KEY,
            account_id uuid REFERENCES report_accounts (id) ON DELETE CASCADE,
            session_digest text,
            revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
            turns jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (
                jsonb_typeof(turns) = 'array' AND jsonb_array_length(turns) <= 12
            ),
            updated_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL DEFAULT now() + interval '7 days',
            CHECK ((account_id IS NULL) <> (session_digest IS NULL)),
            CHECK (session_digest IS NULL OR session_digest ~ '^[0-9a-f]{64}$')
        )
    """)
    op.execute("CREATE INDEX copilot_conversations_expiry_idx ON copilot_conversations(expires_at)")


def downgrade() -> None:
    op.drop_table("copilot_conversations")
