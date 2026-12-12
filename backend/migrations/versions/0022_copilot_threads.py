"""Name conversations and index owner-scoped history."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE copilot_conversations ADD COLUMN title text
            CHECK (length(trim(title)) BETWEEN 1 AND 80)
    """)
    op.execute("CREATE INDEX copilot_account_threads_idx ON copilot_conversations(account_id, updated_at DESC)")
    op.execute("CREATE INDEX copilot_session_threads_idx ON copilot_conversations(session_digest, updated_at DESC)")


def downgrade():
    op.drop_index("copilot_session_threads_idx")
    op.drop_index("copilot_account_threads_idx")
    op.drop_column("copilot_conversations", "title")
