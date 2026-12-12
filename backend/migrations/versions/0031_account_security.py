"""Attach production credentials to the existing reporting accounts."""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE account_identities (
        account_id uuid PRIMARY KEY REFERENCES report_accounts(id),
        email text NOT NULL UNIQUE, display_name text NOT NULL, password_hash text,
        verified_at timestamptz, suspended_at timestamptz, totp_encrypted bytea,
        last_totp_step bigint, google_subject text UNIQUE,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (email=lower(email)), CHECK (length(display_name) BETWEEN 1 AND 100)
    )""")
    op.execute("""CREATE TABLE account_sessions (
        id uuid PRIMARY KEY, account_id uuid NOT NULL REFERENCES account_identities(account_id),
        access_digest text NOT NULL UNIQUE, access_until timestamptz NOT NULL,
        expires_at timestamptz NOT NULL, revoked_at timestamptz, last_used_at timestamptz NOT NULL DEFAULT now(),
        created_at timestamptz NOT NULL DEFAULT now(), mfa_at timestamptz
    )""")
    op.execute("CREATE INDEX account_sessions_owner ON account_sessions(account_id) WHERE revoked_at IS NULL")
    op.execute("""CREATE TABLE account_refresh_credentials (
        digest text PRIMARY KEY, session_id uuid NOT NULL REFERENCES account_sessions(id) ON DELETE CASCADE,
        used_at timestamptz
    )""")
    op.execute("""CREATE TABLE account_challenges (
        digest text PRIMARY KEY, account_id uuid NOT NULL REFERENCES account_identities(account_id),
        purpose text NOT NULL CHECK (purpose IN ('activate','reset','mfa')),
        expires_at timestamptz NOT NULL, consumed_at timestamptz, payload bytea
    )""")
    op.execute("CREATE INDEX account_challenge_owner ON account_challenges(account_id,purpose)")
    op.execute("""CREATE TABLE account_throttles (
        bucket text NOT NULL, window_start timestamptz NOT NULL, attempts integer NOT NULL,
        PRIMARY KEY (bucket,window_start)
    )""")
    op.execute("""CREATE TABLE security_audit (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        actor_id uuid REFERENCES report_accounts(id), target_id uuid REFERENCES report_accounts(id),
        action text NOT NULL, occurred_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE account_email_jobs (
        id uuid PRIMARY KEY, recipient text NOT NULL, payload bytea NOT NULL,
        attempts smallint NOT NULL DEFAULT 0, due_at timestamptz NOT NULL DEFAULT now(),
        sent_at timestamptz, failed_at timestamptz
    )""")
    op.execute("CREATE INDEX account_email_due ON account_email_jobs(due_at) WHERE sent_at IS NULL AND failed_at IS NULL")


def downgrade():
    raise RuntimeError("Restore a reviewed backup to roll back the account security migration.")
