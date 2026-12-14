"""Persistence for private account notifications and the mail queue."""

from sqlalchemy import text


def list_notifications(connection, account_id, before):
    return connection.execute(text("""SELECT id,report_id,kind,status,created_at,read_at FROM account_notifications
        WHERE account_id=:id AND (CAST(:before AS bigint) IS NULL OR id<:before) ORDER BY id DESC LIMIT 30
    """), {"before": before, "id": account_id}).mappings()


def mark_notification_read(connection, account_id, notification_id):
    result = connection.execute(text("""UPDATE account_notifications SET read_at=coalesce(read_at,now())
        WHERE id=:notice AND account_id=:id"""), {"id": account_id, "notice": notification_id})
    return result.rowcount


def queue_mail(connection, job_id, recipient, payload):
    connection.execute(text("INSERT INTO account_email_jobs(id,recipient,payload) VALUES (:id,:email,:payload)"),
                       {"id": job_id, "email": recipient, "payload": payload})


def claim_due_mail(connection):
    return connection.execute(text("""SELECT id,recipient,payload,attempts FROM account_email_jobs
        WHERE sent_at IS NULL AND failed_at IS NULL AND due_at<=now()
        ORDER BY due_at LIMIT 1 FOR UPDATE SKIP LOCKED
    """)).mappings().first()


def record_mail_failure(connection, job_id, attempts, delay, failed):
    connection.execute(text("""UPDATE account_email_jobs SET attempts=:attempts,
        due_at=now()+make_interval(secs=>:delay),
        failed_at=CASE WHEN :failed THEN now() END WHERE id=:id
    """), {"attempts": attempts, "delay": delay, "failed": failed, "id": job_id})


def mark_mail_delivered(connection, job_id):
    connection.execute(text("UPDATE account_email_jobs SET sent_at=now(),payload=''::bytea WHERE id=:id"),
                       {"id": job_id})
