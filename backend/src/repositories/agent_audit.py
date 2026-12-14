"""Persist redacted Copilot execution metadata."""

from sqlalchemy import text


def insert_investigation_audit(connection, params):
    return connection.execute(text("""
        INSERT INTO investigation_audit
          (id, started_at, actor_id, session_digest, route, outcome, failed_step, tools, evidence)
        VALUES (:id,:started,:actor,:session,:route,:outcome,:step,CAST(:tools AS jsonb),CAST(:refs AS jsonb))
        ON CONFLICT (id) DO NOTHING
    """), params)
