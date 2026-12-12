"""Store isolated what-if results and human-approved internal maintenance events."""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE maintenance_scenarios (
            id uuid PRIMARY KEY,
            official_id uuid NOT NULL REFERENCES report_accounts(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            snapshot jsonb NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE maintenance_tasks (
            id uuid PRIMARY KEY,
            incident_id uuid NOT NULL UNIQUE REFERENCES incidents(id),
            assigned_to uuid NOT NULL REFERENCES report_accounts(id),
            status text NOT NULL CHECK (status IN
                ('assigned','in_progress','resolution_pending','closed','reopened')),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE maintenance_events (
            task_id uuid NOT NULL REFERENCES maintenance_tasks(id),
            version integer NOT NULL CHECK (version > 0),
            actor_id uuid NOT NULL REFERENCES report_accounts(id),
            previous_status text,
            next_status text NOT NULL,
            reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
            evidence text,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (task_id, version)
        )
    """)


def downgrade():
    op.drop_table("maintenance_events")
    op.drop_table("maintenance_tasks")
    op.drop_table("maintenance_scenarios")
