"""PostgreSQL conversation ownership and bounded Copilot turn storage."""

import json
from hashlib import sha256
from uuid import UUID, uuid4
from fastapi import HTTPException
from sqlalchemy import Engine
from backend.src.models.accounts import ReportAccount

from backend.src.models.conversations import Conversation

from backend.src.repositories.conversations import (
    available_citations,
    delete_expired_conversations,
    insert_conversation,
    update_conversation_turns,
    find_conversation, remove_conversation, update_conversation_title,
)

def owner_params(account: ReportAccount | None, session: str | None) -> dict:
    if account is not None:
        return {"account_id": account.id, "session_digest": None}
    if session is None:
        raise HTTPException(401, "A Copilot session is required.")
    return {"account_id": None, "session_digest": sha256(session.encode("ascii")).hexdigest()}


def visible_turns(engine: Engine, conversation: Conversation) -> list[dict]:
    checksums = {item["sha256"] for turn in conversation.turns for item in turn.get("citations", [])}
    available = set()
    if checksums:
        with engine.connect() as connection:
            available = set(available_citations(connection, {"checksums": sorted(checksums)}).all())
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
        delete_expired_conversations(connection)
        insert_conversation(connection, {"id": conversation_id, **owner})
    return Conversation(conversation_id, 0, [])


def save_turn(engine: Engine, conversation: Conversation, owner: dict, turn: dict, *, replace_last: bool = False) -> None:
    previous = conversation.turns[:-1] if replace_last else conversation.turns
    turns = [*previous, turn][-12:]
    title = " ".join(turn["question"].split())
    title = (title[:77].rstrip() + "…") if len(title) > 77 else title
    with engine.begin() as connection:
        saved = update_conversation_turns(connection, {
            **owner, "id": conversation.id, "revision": conversation.revision, "turns": json.dumps(turns), "title": title,
        }).scalar_one_or_none()
    if saved is None:
        raise HTTPException(409, "Conversation changed. Reload before sending another message.")



def load_conversation(engine: Engine, conversation_id: UUID, owner: dict) -> Conversation:
    row = find_conversation(engine, conversation_id, owner)
    if row is None:
        raise HTTPException(404, "Conversation unavailable.")
    return Conversation(row.id, row.revision, row.turns, row.title)


def rename_conversation(engine: Engine, conversation_id: UUID, owner: dict, title: str) -> None:
    if update_conversation_title(engine, conversation_id, owner, title) is None:
        raise HTTPException(404, "Conversation unavailable.")


def delete_conversation(engine: Engine, conversation_id: UUID, owner: dict) -> None:
    if remove_conversation(engine, conversation_id, owner) is None:
        raise HTTPException(404, "Conversation unavailable.")
