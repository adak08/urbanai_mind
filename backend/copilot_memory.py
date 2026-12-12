"""PostgreSQL conversation ownership and bounded Copilot turn storage."""

import json
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Engine, bindparam, text

from backend.report_access import ReportAccount


@dataclass(frozen=True)
class Conversation:
    id: UUID
    revision: int
    turns: list[dict]
    title: str | None = None


OWNED = """
    expires_at > now()
    AND account_id IS NOT DISTINCT FROM CAST(:account_id AS uuid)
    AND session_digest IS NOT DISTINCT FROM CAST(:session_digest AS text)
"""
OWNER = "id = :id AND " + OWNED


def owner_params(account: ReportAccount | None, session: str | None) -> dict:
    if account is not None:
        return {"account_id": account.id, "session_digest": None}
    if session is None:
        raise HTTPException(401, "A Copilot session is required.")
    return {"account_id": None, "session_digest": sha256(session.encode("ascii")).hexdigest()}


def load_conversation(engine: Engine, conversation_id: UUID, owner: dict) -> Conversation:
    with engine.connect() as connection:
        row = connection.execute(text("SELECT id, revision, turns, title FROM copilot_conversations WHERE " + OWNER),
                                 {"id": conversation_id, **owner}).one_or_none()
    if row is None:
        raise HTTPException(404, "Conversation unavailable.")
    return Conversation(row.id, row.revision, row.turns, row.title)


def list_conversations(engine: Engine, owner: dict) -> list[dict]:
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT id AS conversation_id, COALESCE(title, 'New conversation') AS title, updated_at
            FROM copilot_conversations WHERE
        """ + OWNED + " AND jsonb_array_length(turns) > 0 ORDER BY updated_at DESC, id LIMIT 50"), owner).mappings().all()
    return [dict(row) for row in rows]


def rename_conversation(engine: Engine, conversation_id: UUID, owner: dict, title: str) -> None:
    with engine.begin() as connection:
        renamed = connection.execute(text("UPDATE copilot_conversations SET title = :title WHERE " + OWNER + " RETURNING id"),
                                     {"id": conversation_id, "title": title, **owner}).scalar_one_or_none()
    if renamed is None:
        raise HTTPException(404, "Conversation unavailable.")


def visible_turns(engine: Engine, conversation: Conversation) -> list[dict]:
    checksums = {item["sha256"] for turn in conversation.turns for item in turn.get("citations", [])}
    available = set()
    if checksums:
        with engine.connect() as connection:
            available = set(connection.execute(text("""
                SELECT sha256, source_url FROM government_documents AS doc WHERE sha256 IN :checksums
                AND NOT EXISTS (SELECT 1 FROM government_document_withdrawals AS hidden WHERE hidden.source_key=doc.source_key)
            """).bindparams(bindparam("checksums", expanding=True)), {"checksums": sorted(checksums)}).all())
    turns = []
    for turn in conversation.turns:
        citations = turn.get("citations", [])
        if any((item["sha256"], item["url"].rsplit("#page=", 1)[0]) not in available for item in citations):
            turns.append({**turn, "answer": None, "citations": []})
        else:
            turns.append(turn)
    return turns


def start_conversation(engine: Engine, owner: dict) -> Conversation:
    conversation_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("""
            DELETE FROM copilot_conversations WHERE id IN (
                SELECT id FROM copilot_conversations WHERE expires_at <= now() ORDER BY expires_at LIMIT 100
            )
        """))
        connection.execute(text("""
            INSERT INTO copilot_conversations (id, account_id, session_digest)
            VALUES (:id, :account_id, :session_digest)
        """), {"id": conversation_id, **owner})
    return Conversation(conversation_id, 0, [])


def save_turn(engine: Engine, conversation: Conversation, owner: dict, turn: dict, *, replace_last: bool = False) -> None:
    previous = conversation.turns[:-1] if replace_last else conversation.turns
    turns = [*previous, turn][-12:]
    title = " ".join(turn["question"].split())
    title = (title[:77].rstrip() + "…") if len(title) > 77 else title
    with engine.begin() as connection:
        saved = connection.execute(text("""
            UPDATE copilot_conversations SET turns = CAST(:turns AS jsonb), revision = revision + 1,
                title = COALESCE(title, :title), updated_at = now(), expires_at = now() + interval '7 days'
            WHERE
        """ + OWNER + " AND revision = :revision RETURNING id"), {
            **owner, "id": conversation.id, "revision": conversation.revision, "turns": json.dumps(turns), "title": title,
        }).scalar_one_or_none()
    if saved is None:
        raise HTTPException(409, "Conversation changed. Reload before sending another message.")


def delete_conversation(engine: Engine, conversation_id: UUID, owner: dict) -> None:
    with engine.begin() as connection:
        deleted = connection.execute(text("DELETE FROM copilot_conversations WHERE " + OWNER + " RETURNING id"),
                                     {"id": conversation_id, **owner}).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(404, "Conversation unavailable.")
