"""Accounts application logic."""

from sqlalchemy import text

def identity(connection, email):
    return connection.execute(text("""SELECT i.*,a.role FROM account_identities i
        JOIN report_accounts a ON a.id=i.account_id WHERE i.email=:email FOR UPDATE OF i
    """), {"email": email}).mappings().one_or_none()


def insert_reporting_account(connection, account_id, role):
    connection.execute(text("INSERT INTO report_accounts(id,role) VALUES (:id,:role)"), {"id": account_id, "role": role})


def locked_reporting_role(connection, account_id):
    return connection.execute(text("SELECT role FROM report_accounts WHERE id=:id FOR UPDATE"),
                              {"id": account_id}).scalar_one_or_none()


def insert_identity(connection, account_id, email, name):
    connection.execute(text("INSERT INTO account_identities(account_id,email,display_name) VALUES (:id,:email,:name)"),
                       {"id": account_id, "email": email, "name": name})


def lock_google_subject(connection, params):
    return connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:subject, 1))"), params)


def lock_email(connection, params):
    return connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), params)


def google_identity(connection, params):
    return connection.execute(text("""SELECT i.*,a.role FROM account_identities i JOIN report_accounts a ON a.id=i.account_id
    WHERE i.google_subject=:subject FOR UPDATE OF i"""), params)


def attach_google_subject(connection, params):
    return connection.execute(text("UPDATE account_identities SET google_subject=:subject,verified_at=now() WHERE account_id=:id"), params)


def lock_password_account(connection, params):
    return connection.execute(text("SELECT verified_at,suspended_at FROM account_identities WHERE account_id=:id FOR UPDATE"), params)


def set_initial_password(connection, params):
    return connection.execute(text("""UPDATE account_identities SET password_hash=:hash, verified_at=coalesce(verified_at,now())
    WHERE account_id=:id"""), params)


def consume_account_challenges(connection, params):
    return connection.execute(text("""UPDATE account_challenges SET consumed_at=now()
    WHERE account_id=:id AND consumed_at IS NULL"""), params)


def lock_mfa_account(connection, params):
    return connection.execute(text("""SELECT totp_encrypted,last_totp_step,suspended_at FROM account_identities
    WHERE account_id=:id FOR UPDATE"""), params)


def record_totp(connection, params):
    return connection.execute(text("UPDATE account_identities SET totp_encrypted=:secret,last_totp_step=:step WHERE account_id=:id"), params)


def revoke_refresh_session(connection, params):
    return connection.execute(text("""UPDATE account_sessions session SET revoked_at=now()
    FROM account_refresh_credentials token WHERE token.digest=:digest AND token.session_id=session.id
    AND session.revoked_at IS NULL"""), params)


def get_profile(connection, params):
    return connection.execute(text("SELECT email,display_name,verified_at FROM account_identities WHERE account_id=:id"), params)


def update_profile(connection, params):
    return connection.execute(text("UPDATE account_identities SET display_name=:name WHERE account_id=:id"), params)


def list_sessions(connection, params):
    return connection.execute(text("""SELECT id,created_at,last_used_at,expires_at,id=:current AS current
    FROM account_sessions WHERE account_id=:id AND revoked_at IS NULL AND expires_at>now()
    ORDER BY last_used_at DESC LIMIT 50"""), params)


def revoke_device(connection, params):
    return connection.execute(text("""UPDATE account_sessions SET revoked_at=now()
    WHERE id=:session AND account_id=:id AND revoked_at IS NULL RETURNING id"""), params)


def lock_password_hash(connection, params):
    return connection.execute(text("SELECT password_hash FROM account_identities WHERE account_id=:id FOR UPDATE"), params)


def update_password(connection, params):
    return connection.execute(text("UPDATE account_identities SET password_hash=:hash WHERE account_id=:id"), params)


def identity_exists(connection, params):
    return connection.execute(text("SELECT 1 FROM account_identities WHERE account_id=:id"), params)


def set_suspension(connection, params):
    return connection.execute(text("""UPDATE account_identities i
        SET suspended_at=CASE WHEN :suspended THEN now() END FROM report_accounts a
        WHERE i.account_id=a.id AND a.id=:id AND a.role IN ('citizen','official') RETURNING i.account_id
    """), params)


def update_account_role(connection, params):
    return connection.execute(text("""UPDATE report_accounts a SET role=:role FROM account_identities i
        WHERE a.id=i.account_id AND a.id=:id AND a.role IN ('citizen','official')
          AND i.verified_at IS NOT NULL AND i.suspended_at IS NULL RETURNING a.id
    """), params)


def recent_audit_events(connection, params):
    return connection.execute(text("""SELECT id,actor_id,target_id,action,occurred_at
        FROM security_audit WHERE CAST(:before AS bigint) IS NULL OR id<:before ORDER BY id DESC LIMIT 50
    """), params)


def mail_queue_health(connection):
    return connection.execute(text("""SELECT
    count(*) FILTER (WHERE sent_at IS NULL AND failed_at IS NULL) AS queued,
    count(*) FILTER (WHERE failed_at IS NOT NULL) AS failed,
    max(sent_at) AS last_delivered_at
    FROM account_email_jobs"""))


def list_accounts(connection, params):
    return connection.execute(text("""SELECT a.id,a.role,i.email,i.display_name,i.verified_at,i.suspended_at
    FROM report_accounts a JOIN account_identities i ON i.account_id=a.id
    ORDER BY a.id LIMIT 30 OFFSET :offset"""), params)


def insert_challenge(connection, params):
    return connection.execute(text("""INSERT INTO account_challenges(digest,account_id,purpose,expires_at,payload)
        VALUES (:digest,:id,:purpose,now()+make_interval(secs=>:seconds),:payload)
    """), params)


def get_valid_challenge(connection, params):
    return connection.execute(text("""SELECT account_id,payload FROM account_challenges
        WHERE digest=:digest AND purpose=:purpose AND expires_at>now() AND consumed_at IS NULL
    """), params)


def mark_challenge_consumed(connection, params):
    return connection.execute(text("""UPDATE account_challenges SET consumed_at=now()
        WHERE digest=:digest AND purpose=:purpose AND expires_at>now() AND consumed_at IS NULL
    """), params)


def increment_throttle(connection, params):
    return connection.execute(text("""INSERT INTO account_throttles(bucket,window_start,attempts)
        VALUES (:bucket,to_timestamp(floor(extract(epoch FROM now())/:seconds)*:seconds),1)
        ON CONFLICT (bucket,window_start) DO UPDATE SET attempts=account_throttles.attempts+1 RETURNING attempts
    """), params)


def revoke_all_sessions(connection, params):
    return connection.execute(text("UPDATE account_sessions SET revoked_at=now() WHERE account_id=:id AND revoked_at IS NULL"), params)


def insert_account_session(connection, params):
    return connection.execute(text("""INSERT INTO account_sessions(id,account_id,access_digest,access_until,expires_at,mfa_at)
        VALUES (:id,:account,:digest,now()+make_interval(secs=>:access),now()+make_interval(secs=>:refresh),
                CASE WHEN :mfa THEN now() END)
    """), params)


def insert_refresh_credential(connection, params):
    return connection.execute(text("INSERT INTO account_refresh_credentials(digest,session_id) VALUES (:digest,:id)"), params)


def lock_refresh_credential(connection, params):
    return connection.execute(text("""SELECT session.id,session.account_id,session.revoked_at,
        session.expires_at>now() AS active,identity.suspended_at,token.used_at
        FROM account_refresh_credentials token JOIN account_sessions session ON session.id=token.session_id
        JOIN account_identities identity ON identity.account_id=session.account_id
        WHERE token.digest=:digest FOR UPDATE OF session,token
    """), params)


def revoke_session(connection, params):
    return connection.execute(text("UPDATE account_sessions SET revoked_at=now() WHERE id=:id"), params)


def mark_refresh_used(connection, params):
    return connection.execute(text("UPDATE account_refresh_credentials SET used_at=now() WHERE digest=:digest"), params)


def rotate_session_access(connection, params):
    return connection.execute(text("""UPDATE account_sessions SET access_digest=:digest,last_used_at=now(),
        access_until=LEAST(expires_at,now()+make_interval(secs=>:seconds)) WHERE id=:id
    """), params)
