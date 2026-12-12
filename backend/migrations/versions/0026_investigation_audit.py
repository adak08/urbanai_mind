"""Persist bounded investigation metadata independently of chat retention."""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE investigation_audit (
            id uuid PRIMARY KEY, started_at timestamptz NOT NULL, finished_at timestamptz NOT NULL DEFAULT now(),
            actor_id uuid, session_digest text, route text, outcome text NOT NULL,
            failed_step text, tools jsonb NOT NULL, evidence jsonb NOT NULL
        )
    """)
    op.execute("CREATE INDEX investigation_audit_started_idx ON investigation_audit(started_at)")


def downgrade():
    op.drop_table("investigation_audit")
