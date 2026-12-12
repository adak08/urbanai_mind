"""Authorize and audit changes to the public PDF index."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("report_accounts_role_check", "report_accounts", type_="check")
    op.create_check_constraint("report_accounts_role_check", "report_accounts", "role IN ('citizen', 'official', 'admin')")
    op.execute("CREATE TABLE government_document_withdrawals (source_key text PRIMARY KEY)")
    op.execute("""
        CREATE TABLE government_pdf_snapshots (
            document_id bigint PRIMARY KEY REFERENCES government_documents(id),
            pdf bytea NOT NULL CHECK (octet_length(pdf) BETWEEN 1 AND 4194304)
        )
    """)
    op.execute("""
        CREATE TABLE government_document_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            document_id bigint NOT NULL REFERENCES government_documents(id),
            actor_id uuid NOT NULL REFERENCES report_accounts(id),
            action text NOT NULL CHECK (action IN ('indexed', 'withdrawn', 'restored')),
            occurred_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.drop_table("government_document_events")
    op.drop_table("government_pdf_snapshots")
    op.drop_table("government_document_withdrawals")
    op.drop_constraint("report_accounts_role_check", "report_accounts", type_="check")
    op.create_check_constraint("report_accounts_role_check", "report_accounts", "role IN ('citizen', 'official')")
