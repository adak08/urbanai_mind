"""Look up active account sessions and legacy reporting credentials."""

from sqlalchemy import text


def active_account(connection, digest):
    return connection.execute(text("""SELECT account.id,account.role,session.id AS session_id
        FROM account_sessions session JOIN report_accounts account ON account.id=session.account_id
        JOIN account_identities identity ON identity.account_id=account.id
        WHERE session.access_digest=:digest AND session.revoked_at IS NULL
          AND session.access_until>now() AND session.expires_at>now()
          AND identity.verified_at IS NOT NULL AND identity.suspended_at IS NULL
          AND (account.role='citizen' OR session.mfa_at IS NOT NULL)
    """), {"digest": digest}).one_or_none()


def legacy_account(connection, digest, account_id):
    return connection.execute(text("""
        SELECT account.id, account.role
        FROM report_access_tokens AS token
        JOIN report_accounts AS account ON account.id = token.account_id
        WHERE token.token_sha256 = :digest AND token.account_id = :account_id AND token.expires_at > now()
    """), {"digest": digest, "account_id": account_id}).one_or_none()
