"""Email, password and device-session endpoints backed by PostgreSQL."""

from datetime import UTC, datetime
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID, uuid4

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import text

from backend.account_security import (
    PASSWORDS, audit, digest, encryption, new_session, public_origin, revoke_sessions,
    rotate_session, throttle, verify_password,
)
from backend.report_access import ReportAccount, create_report_authenticator, require_role


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")]
Password = Annotated[str, StringConstraints(min_length=15, max_length=128)]
OldPassword = Annotated[str, StringConstraints(max_length=128)]
Token = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{43}$")]


class Input(BaseModel, extra="forbid"):
    pass


class EmailInput(Input):
    email: EmailStr


class Register(EmailInput):
    name: Name


class Login(EmailInput):
    password: OldPassword


class CompletePassword(Input):
    token: Token
    password: Password


class Rotate(Input):
    refresh_token: Annotated[str, StringConstraints(pattern=r"^umr_[A-Za-z0-9_-]{43}$")]


class ChangePassword(Input):
    current_password: OldPassword
    password: Password


class ProfileChange(Input):
    name: Name


class MFAInput(Input):
    token: Token
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class Invite(Register):
    role: Literal["citizen", "official"]
    existing_account_id: UUID | None = None


class Suspension(Input):
    suspended: bool


class RoleChange(Input):
    role: Literal["citizen", "official"]
    approved: Literal[True]


def identity(connection, email):
    return connection.execute(text("""SELECT i.*,a.role FROM account_identities i
        JOIN report_accounts a ON a.id=i.account_id WHERE i.email=:email FOR UPDATE OF i
    """), {"email": email}).mappings().one_or_none()


def add_identity(connection, email, name, role="citizen", account_id=None):
    if account_id is None:
        account_id = uuid4()
        connection.execute(text("INSERT INTO report_accounts(id,role) VALUES (:id,:role)"), {"id": account_id, "role": role})
    elif connection.execute(text("SELECT role FROM report_accounts WHERE id=:id FOR UPDATE"), {"id": account_id}).scalar_one_or_none() != role:
        raise HTTPException(409, "The existing reporting account must have the requested role.")
    connection.execute(text("INSERT INTO account_identities(account_id,email,display_name) VALUES (:id,:email,:name)"),
                       {"id": account_id, "email": email, "name": name})
    return account_id


def issue_challenge(connection, account_id, purpose, seconds, payload=None):
    token = token_urlsafe(32)
    connection.execute(text("""INSERT INTO account_challenges(digest,account_id,purpose,expires_at,payload)
        VALUES (:digest,:id,:purpose,now()+make_interval(secs=>:seconds),:payload)
    """), {"digest": digest(token), "id": account_id, "purpose": purpose, "seconds": seconds, "payload": payload})
    return token


def account_mail(connection, account_id, email, purpose):
    # Rate-limited requests remain indistinguishable even when the address is unknown.
    cipher = encryption()
    token = issue_challenge(connection, account_id, purpose, 86400 if purpose == "activate" else 1800)
    link = f"{public_origin()}/account?mode={purpose}#{token}"
    connection.execute(text("INSERT INTO account_email_jobs(id,recipient,payload) VALUES (:id,:email,:payload)"),
                       {"id": uuid4(), "email": email, "payload": cipher.encrypt(link.encode())})


def challenge(connection, purpose, token):
    data = connection.execute(text("""SELECT account_id,payload FROM account_challenges
        WHERE digest=:digest AND purpose=:purpose AND expires_at>now() AND consumed_at IS NULL
    """), {"digest": digest(token), "purpose": purpose}).mappings().one_or_none()
    if data is None:
        raise HTTPException(400, "This link or challenge is invalid or expired.")
    return data


def consume(connection, purpose, token):
    saved = connection.execute(text("""UPDATE account_challenges SET consumed_at=now()
        WHERE digest=:digest AND purpose=:purpose AND expires_at>now() AND consumed_at IS NULL
    """), {"digest": digest(token), "purpose": purpose})
    if not saved.rowcount:
        raise HTTPException(400, "This link or challenge is invalid or expired.")


def create_account_router(engine, signing_key):
    router = APIRouter(prefix="/api/account")
    authenticate = create_report_authenticator(engine, signing_key)

    def browser_account(account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.session_id is None:
            raise HTTPException(401, "Account sign-in required.")
        return account

    Actor = Annotated[ReportAccount, Depends(browser_account)]

    def rate(request, action, identifier):
        throttle(engine, "account_global", request.client.host if request.client else "unknown", 180, 60)
        throttle(engine, action, identifier, 8)

    @router.post("/register", status_code=202)
    def register(payload: Register, request: Request):
        email = payload.email.casefold()
        rate(request, "register", email)
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email})
            current = identity(connection, email)
            if current is None:
                account_id = add_identity(connection, email, payload.name)
                account_mail(connection, account_id, email, "activate")
                audit(connection, "registration_requested", target=account_id)
            elif current["role"] == "citizen" and current["verified_at"] is None and current["suspended_at"] is None:
                account_mail(connection, current["account_id"], email, "activate")
        return {"message": "If registration can proceed, check your email for a verification link."}

    @router.post("/forgot", status_code=202)
    def forgot(payload: EmailInput, request: Request):
        email = payload.email.casefold()
        rate(request, "forgot", email)
        with engine.begin() as connection:
            current = identity(connection, email)
            if current and current["verified_at"] and current["suspended_at"] is None and current["password_hash"]:
                account_mail(connection, current["account_id"], email, "reset")
        return {"message": "If an eligible account exists, check your email for a reset link."}

    @router.post("/password/{purpose}")
    def finish_password(purpose: Literal["activate", "reset"], payload: CompletePassword, request: Request):
        rate(request, purpose, digest(payload.token))
        with engine.begin() as connection:
            item = challenge(connection, purpose, payload.token)
            account_id = item["account_id"]
            current = connection.execute(text("SELECT verified_at,suspended_at FROM account_identities WHERE account_id=:id FOR UPDATE"),
                                         {"id": account_id}).mappings().one()
            if current["suspended_at"] or bool(current["verified_at"]) != (purpose == "reset"):
                raise HTTPException(400, "This link or challenge is invalid or expired.")
            consume(connection, purpose, payload.token)
            connection.execute(text("""UPDATE account_identities SET password_hash=:hash, verified_at=coalesce(verified_at,now())
                WHERE account_id=:id"""), {"id": account_id, "hash": PASSWORDS.hash(payload.password)})
            connection.execute(text("""UPDATE account_challenges SET consumed_at=now()
                WHERE account_id=:id AND consumed_at IS NULL"""), {"id": account_id})
            revoke_sessions(connection, account_id)
            audit(connection, "email_verified" if purpose == "activate" else "password_reset", account_id)
        return {"message": "Password saved. Sign in to continue."}

    @router.post("/login")
    def login(payload: Login, request: Request):
        email = payload.email.casefold()
        rate(request, "login", email)
        with engine.begin() as connection:
            current = identity(connection, email)
            if not verify_password(payload.password, current["password_hash"] if current else None) or not current["verified_at"] or current["suspended_at"]:
                raise HTTPException(401, "Sign-in failed. Check your credentials and verify your email.")
            account_id = current["account_id"]
            if current["role"] != "citizen":
                secret = None if current["totp_encrypted"] else pyotp.random_base32()
                token = issue_challenge(connection, account_id, "mfa", 300,
                                        encryption().encrypt(secret.encode()) if secret else None)
                audit(connection, "mfa_challenge_issued", account_id)
                return {"mfa_required": True, "challenge": token, "enrollment_key": secret}
            audit(connection, "sign_in", account_id)
            return new_session(connection, account_id)

    @router.post("/mfa")
    def mfa(payload: MFAInput, request: Request):
        rate(request, "mfa", digest(payload.token))
        with engine.connect() as connection:
            account_id = challenge(connection, "mfa", payload.token)["account_id"]
        throttle(engine, "mfa_account", str(account_id), 8)
        with engine.begin() as connection:
            item = challenge(connection, "mfa", payload.token)
            current = connection.execute(text("""SELECT totp_encrypted,last_totp_step,suspended_at FROM account_identities
                WHERE account_id=:id FOR UPDATE"""), {"id": account_id}).mappings().one()
            encrypted = current["totp_encrypted"] or item["payload"]
            if not encrypted or current["suspended_at"]:
                raise HTTPException(401, "Invalid authentication code.")
            totp = pyotp.TOTP(encryption().decrypt(bytes(encrypted)).decode())
            now = datetime.now(UTC)
            step = totp.timecode(now)
            if not totp.verify(payload.code, for_time=now) or step <= (current["last_totp_step"] or 0):
                raise HTTPException(401, "Invalid authentication code.")
            consume(connection, "mfa", payload.token)
            connection.execute(text("UPDATE account_identities SET totp_encrypted=:secret,last_totp_step=:step WHERE account_id=:id"),
                               {"id": account_id, "secret": bytes(encrypted), "step": step})
            audit(connection, "privileged_sign_in", account_id)
            return new_session(connection, account_id, mfa=True)

    @router.post("/refresh")
    def refresh(payload: Rotate, request: Request):
        throttle(engine, "refresh_transport", request.client.host if request.client else "unknown", 300, 60)
        result = rotate_session(engine, payload.refresh_token)
        if result is None:
            raise HTTPException(401, "Session expired. Sign in again.")
        return result

    @router.post("/logout", status_code=204)
    def logout(payload: Rotate):
        with engine.begin() as connection:
            connection.execute(text("""UPDATE account_sessions session SET revoked_at=now()
                FROM account_refresh_credentials token WHERE token.digest=:digest AND token.session_id=session.id
                AND session.revoked_at IS NULL"""), {"digest": digest(payload.refresh_token)})

    @router.get("/profile")
    def profile(actor: Actor, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        with engine.connect() as connection:
            row = connection.execute(text("SELECT email,display_name,verified_at FROM account_identities WHERE account_id=:id"),
                                     {"id": actor.id}).mappings().one()
        return dict(row) | {"role": actor.role}

    @router.patch("/profile", status_code=204)
    def change_profile(payload: ProfileChange, actor: Actor):
        with engine.begin() as connection:
            connection.execute(text("UPDATE account_identities SET display_name=:name WHERE account_id=:id"),
                               {"id": actor.id, "name": payload.name})

    @router.get("/sessions")
    def sessions(actor: Actor):
        with engine.connect() as connection:
            return [dict(row) for row in connection.execute(text("""SELECT id,created_at,last_used_at,expires_at,id=:current AS current
                FROM account_sessions WHERE account_id=:id AND revoked_at IS NULL AND expires_at>now()
                ORDER BY last_used_at DESC LIMIT 50"""), {"id": actor.id, "current": actor.session_id}).mappings()]

    @router.delete("/sessions/{session_id}", status_code=204)
    def revoke(session_id: UUID, actor: Actor):
        with engine.begin() as connection:
            if not connection.execute(text("""UPDATE account_sessions SET revoked_at=now()
                WHERE id=:session AND account_id=:id AND revoked_at IS NULL RETURNING id"""),
                {"id": actor.id, "session": session_id}).scalar_one_or_none():
                raise HTTPException(404, "Session not found.")
            audit(connection, "session_revoked", actor.id)

    @router.delete("/sessions", status_code=204)
    def logout_everywhere(actor: Actor):
        with engine.begin() as connection:
            revoke_sessions(connection, actor.id)
            audit(connection, "logout_all", actor.id)

    @router.post("/password-change", status_code=204)
    def change_password(payload: ChangePassword, actor: Actor):
        throttle(engine, "password_change", str(actor.id), 8)
        with engine.begin() as connection:
            saved = connection.execute(text("SELECT password_hash FROM account_identities WHERE account_id=:id FOR UPDATE"),
                                       {"id": actor.id}).scalar_one()
            if not verify_password(payload.current_password, saved):
                raise HTTPException(401, "Current password is invalid.")
            connection.execute(text("UPDATE account_identities SET password_hash=:hash WHERE account_id=:id"),
                               {"id": actor.id, "hash": PASSWORDS.hash(payload.password)})
            connection.execute(text("UPDATE account_challenges SET consumed_at=now() WHERE account_id=:id AND consumed_at IS NULL"),
                               {"id": actor.id})
            revoke_sessions(connection, actor.id)
            audit(connection, "password_changed", actor.id)

    @router.post("/admin/invite", status_code=202)
    def invite(payload: Invite, actor: Actor):
        require_role(actor, "admin")
        throttle(engine, "invite", str(actor.id), 30, 3600)
        email = payload.email.casefold()
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email})
            if identity(connection, email):
                raise HTTPException(409, "An account already uses this address.")
            if payload.existing_account_id and connection.execute(text("SELECT 1 FROM account_identities WHERE account_id=:id"),
                                                                {"id": payload.existing_account_id}).first():
                raise HTTPException(409, "That reporting account already has an identity.")
            account_id = add_identity(connection, email, payload.name, payload.role, payload.existing_account_id)
            account_mail(connection, account_id, email, "activate")
            audit(connection, "invite_" + payload.role, actor.id, account_id)
        return {"message": "Invitation queued."}

    @router.patch("/admin/accounts/{account_id}", status_code=204)
    def suspend(account_id: UUID, payload: Suspension, actor: Actor):
        require_role(actor, "admin")
        with engine.begin() as connection:
            saved = connection.execute(text("""UPDATE account_identities i
                SET suspended_at=CASE WHEN :suspended THEN now() END FROM report_accounts a
                WHERE i.account_id=a.id AND a.id=:id AND a.role IN ('citizen','official') RETURNING i.account_id
            """), {"id": account_id, "suspended": payload.suspended}).scalar_one_or_none()
            if saved is None:
                raise HTTPException(404, "Manageable account not found.")
            if payload.suspended:
                revoke_sessions(connection, account_id)
                connection.execute(text("UPDATE account_challenges SET consumed_at=now() WHERE account_id=:id AND consumed_at IS NULL"),
                                   {"id": account_id})
            audit(connection, "account_suspended" if payload.suspended else "account_restored", actor.id, account_id)

    @router.patch("/admin/accounts/{account_id}/role", status_code=204)
    def change_role(account_id: UUID, payload: RoleChange, actor: Actor):
        require_role(actor, "admin")
        with engine.begin() as connection:
            result = connection.execute(text("""UPDATE report_accounts a SET role=:role FROM account_identities i
                WHERE a.id=i.account_id AND a.id=:id AND a.role IN ('citizen','official')
                  AND i.verified_at IS NOT NULL AND i.suspended_at IS NULL RETURNING a.id
            """), {"id": account_id, "role": payload.role}).scalar_one_or_none()
            if result is None:
                raise HTTPException(404, "Eligible account not found.")
            revoke_sessions(connection, account_id)
            connection.execute(text("UPDATE account_challenges SET consumed_at=now() WHERE account_id=:id AND consumed_at IS NULL"),
                               {"id": account_id})
            audit(connection, "role_set_" + payload.role, actor.id, account_id)

    @router.get("/admin/audit")
    def recent_audit(actor: Actor, before: Annotated[int | None, Query(ge=1)] = None):
        require_role(actor, "admin")
        with engine.connect() as connection:
            return [dict(row) for row in connection.execute(text("""SELECT id,actor_id,target_id,action,occurred_at
                FROM security_audit WHERE CAST(:before AS bigint) IS NULL OR id<:before ORDER BY id DESC LIMIT 50
            """), {"before": before}).mappings()]

    @router.get("/admin/health")
    def account_health(actor: Actor):
        require_role(actor, "admin")
        with engine.connect() as connection:
            status = connection.execute(text("""SELECT
                count(*) FILTER (WHERE sent_at IS NULL AND failed_at IS NULL) AS queued,
                count(*) FILTER (WHERE failed_at IS NOT NULL) AS failed,
                max(sent_at) AS last_delivered_at
                FROM account_email_jobs""")).mappings().one()
        return dict(status)

    @router.get("/admin/accounts")
    def list_accounts(actor: Actor, offset: Annotated[int, Query(ge=0, le=100000)] = 0):
        require_role(actor, "admin")
        with engine.connect() as connection:
            return [dict(row) for row in connection.execute(text("""SELECT a.id,a.role,i.email,i.display_name,i.verified_at,i.suspended_at
                FROM report_accounts a JOIN account_identities i ON i.account_id=a.id
                ORDER BY a.id LIMIT 30 OFFSET :offset"""), {"offset": offset}).mappings()]

    @router.get("/notifications")
    def notifications(actor: Actor, before: Annotated[int | None, Query(ge=1)] = None):
        with engine.connect() as connection:
            return [dict(row) for row in connection.execute(text("""SELECT id,report_id,kind,status,created_at,read_at FROM account_notifications
                WHERE account_id=:id AND (CAST(:before AS bigint) IS NULL OR id<:before) ORDER BY id DESC LIMIT 30
            """), {"before": before, "id": actor.id}).mappings()]

    @router.patch("/notifications/{notification_id}", status_code=204)
    def mark_read(notification_id: int, actor: Actor):
        with engine.begin() as connection:
            changed = connection.execute(text("""UPDATE account_notifications SET read_at=coalesce(read_at,now())
                WHERE id=:notice AND account_id=:id"""), {"id": actor.id, "notice": notification_id})
            if not changed.rowcount:
                raise HTTPException(404, "Notification not found.")

    return router
