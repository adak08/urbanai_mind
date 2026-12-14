"""Provision an account identity on the caller's transaction."""

from uuid import uuid4

from fastapi import HTTPException

from backend.src.repositories.accounts import insert_identity, insert_reporting_account, locked_reporting_role


def add_identity(connection, email, name, role="citizen", account_id=None):
    if account_id is None:
        account_id = uuid4()
        insert_reporting_account(connection, account_id, role)
    elif locked_reporting_role(connection, account_id) != role:
        raise HTTPException(409, "The existing reporting account must have the requested role.")
    insert_identity(connection, account_id, email, name)
    return account_id
