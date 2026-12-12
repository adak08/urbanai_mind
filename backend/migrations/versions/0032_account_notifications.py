"""Record private notifications in the same transaction as city workflow events."""

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE account_notifications (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id uuid NOT NULL REFERENCES report_accounts(id),
        report_id uuid NOT NULL REFERENCES citizen_reports(id),
        kind text NOT NULL, status text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), read_at timestamptz
    )""")
    op.execute("CREATE INDEX account_notifications_inbox ON account_notifications(account_id,id DESC)")
    op.execute("""CREATE FUNCTION notify_report_review() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        INSERT INTO account_notifications(account_id,report_id,kind,status)
        SELECT user_id,id,'report_review',NEW.decision FROM citizen_reports WHERE id=NEW.report_id;
        RETURN NEW;
      END $$""")
    op.execute("CREATE TRIGGER account_report_review AFTER INSERT ON report_reviews FOR EACH ROW EXECUTE FUNCTION notify_report_review()")
    op.execute("""CREATE FUNCTION notify_maintenance_event() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        INSERT INTO account_notifications(account_id,report_id,kind,status)
        SELECT DISTINCT ON (r.user_id) r.user_id,r.id,'maintenance',NEW.next_status
        FROM maintenance_tasks t JOIN citizen_reports r ON r.incident_id=t.incident_id
        WHERE t.id=NEW.task_id AND r.verification_status='verified'
        ORDER BY r.user_id,r.id;
        RETURN NEW;
      END $$""")
    op.execute("CREATE TRIGGER account_maintenance_event AFTER INSERT ON maintenance_events FOR EACH ROW EXECUTE FUNCTION notify_maintenance_event()")


def downgrade():
    raise RuntimeError("Restore a reviewed backup to roll back account notifications.")
