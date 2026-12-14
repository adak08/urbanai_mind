"""Conversations application logic."""

from uuid import UUID
from sqlalchemy import Engine, bindparam, text

OWNED = """
    expires_at > now()
    AND account_id IS NOT DISTINCT FROM CAST(:account_id AS uuid)
    AND session_digest IS NOT DISTINCT FROM CAST(:session_digest AS text)
"""


OWNER = "id = :id AND " + OWNED


def find_conversation(engine: Engine, conversation_id: UUID, owner: dict):
    with engine.connect() as connection:
        return connection.execute(text("SELECT id, revision, turns, title FROM copilot_conversations WHERE " + OWNER),
                                  {"id": conversation_id, **owner}).one_or_none()


def list_conversations(engine: Engine, owner: dict) -> list[dict]:
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT id AS conversation_id, COALESCE(title, 'New conversation') AS title, updated_at
            FROM copilot_conversations WHERE
        """ + OWNED + " AND jsonb_array_length(turns) > 0 ORDER BY updated_at DESC, id LIMIT 50"), owner).mappings().all()
    return [dict(row) for row in rows]


def update_conversation_title(engine: Engine, conversation_id: UUID, owner: dict, title: str):
    with engine.begin() as connection:
        return connection.execute(text("UPDATE copilot_conversations SET title = :title WHERE " + OWNER + " RETURNING id"),
                                  {"id": conversation_id, "title": title, **owner}).scalar_one_or_none()


def remove_conversation(engine: Engine, conversation_id: UUID, owner: dict):
    with engine.begin() as connection:
        return connection.execute(text("DELETE FROM copilot_conversations WHERE " + OWNER + " RETURNING id"),
                                  {"id": conversation_id, **owner}).scalar_one_or_none()


def available_citations(connection, params):
    return connection.execute(text("""
        SELECT sha256, source_url FROM government_documents AS doc WHERE sha256 IN :checksums
        AND NOT EXISTS (SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key=doc.source_key)
    """).bindparams(bindparam("checksums", expanding=True)), params)


def delete_expired_conversations(connection):
    return connection.execute(text("""
        DELETE FROM copilot_conversations WHERE id IN (
            SELECT id FROM copilot_conversations WHERE expires_at <= now() ORDER BY expires_at LIMIT 100
        )
    """))


def insert_conversation(connection, params):
    return connection.execute(text("""
        INSERT INTO copilot_conversations (id, account_id, session_digest)
        VALUES (:id, :account_id, :session_digest)
    """), params)


def update_conversation_turns(connection, params):
    return connection.execute(text("""
        UPDATE copilot_conversations SET turns = CAST(:turns AS jsonb), revision = revision + 1,
            title = COALESCE(title, :title), updated_at = now(), expires_at = now() + interval '7 days'
        WHERE
    """ + OWNER + " AND revision = :revision RETURNING id"), params)
