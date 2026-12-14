"""Government admin application logic."""

from uuid import UUID
from sqlalchemy import Connection, text

LATEST_DOCUMENT = text("""
    SELECT id, sha256 FROM government_documents
    WHERE source_key = :source_key AND jurisdiction = 'IN-CH'
    ORDER BY id DESC LIMIT 1
""")


ADMIN_DOCUMENTS = text("""
    SELECT DISTINCT ON (document.source_key) document.source_key, document.title,
           document.source_url, document.page_count, hidden.source_key IS NULL AS published
    FROM government_documents AS document
    LEFT JOIN government_document_withdrawals AS hidden USING (source_key)
    WHERE document.jurisdiction = 'IN-CH'
    ORDER BY document.source_key, document.id DESC
""")


def lock_source(connection: Connection, key: str) -> dict:
    params = {"source_key": key}
    connection.execute(text("SELECT pg_advisory_xact_lock(15015, hashtext(:source_key))"), params)
    return params


def audit(connection: Connection, document_id: int, actor_id: UUID, action: str) -> None:
    connection.execute(text("""
        INSERT INTO government_document_events (document_id, actor_id, action)
        VALUES (:id, :actor, :action)
    """), {"id": document_id, "actor": actor_id, "action": action})


def set_visibility(connection: Connection, params: dict, document_id: int, actor_id: UUID, published: bool) -> None:
    statement = (
        "DELETE FROM government_document_withdrawals WHERE source_key = :source_key"
        if published else
        "INSERT INTO government_document_withdrawals (source_key) VALUES (:source_key) ON CONFLICT DO NOTHING"
    )
    if connection.execute(text(statement), params).rowcount:
        audit(connection, document_id, actor_id, "restored" if published else "withdrawn")


def list_admin_documents(connection):
    return connection.execute(ADMIN_DOCUMENTS)


def latest_document(connection, params):
    return connection.execute(LATEST_DOCUMENT, params)


def store_pdf_snapshot(connection, params):
    return connection.execute(text("""
        INSERT INTO government_pdf_snapshots (document_id, pdf) VALUES (:id, :pdf) ON CONFLICT DO NOTHING
    """), params)
