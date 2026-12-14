"""Request orchestration for accounts."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID
import pyotp
from fastapi import Depends, HTTPException, Query, Request, Response
from backend.src.services.authentication.crypto import PASSWORDS, digest, encryption, verify_password
from backend.src.repositories.account_audit import audit
from backend.src.repositories.notifications import list_notifications, mark_notification_read
from backend.src.services.authentication.sessions import new_session, revoke_sessions, rotate_session, throttle
from backend.src.models.accounts import ReportAccount
from backend.src.dependencies.authorization import create_browser_account_dependency, require_role
from backend.src.schemas.accounts import ChangePassword, CompletePassword, EmailInput, Invite, Login, MFAInput, ProfileChange, Register, RoleChange, Rotate, Suspension
from backend.src.services.notifications.enqueue import account_mail
from backend.src.services.authentication.challenges import challenge, consume, issue_challenge
from backend.src.repositories.accounts import identity
from backend.src.services.authentication.identities import add_identity

from backend.src.repositories import accounts as queries
from backend.src.repositories.accounts import (
    consume_account_challenges,
    get_profile,
    identity_exists,
    list_sessions,
    lock_email,
    lock_mfa_account,
    lock_password_account,
    lock_password_hash,
    mail_queue_health,
    recent_audit_events,
    record_totp,
    revoke_device,
    revoke_refresh_session,
    set_initial_password,
    set_suspension,
    update_account_role,
    update_password,
    update_profile,
)

def create_account_handlers(engine, signing_key):
    browser_account = create_browser_account_dependency(engine, signing_key)
    Actor = Annotated[ReportAccount, Depends(browser_account)]

    def rate(request, action, identifier):
        throttle(engine, "account_global", request.client.host if request.client else "unknown", 180, 60)
        throttle(engine, action, identifier, 8)

    def register(payload: Register, request: Request):
        email = payload.email.casefold()
        rate(request, "register", email)
        with engine.begin() as connection:
            lock_email(connection, {"email": email})
            current = identity(connection, email)
            if current is None:
                account_id = add_identity(connection, email, payload.name)
                account_mail(connection, account_id, email, "activate")
                audit(connection, "registration_requested", target=account_id)
            elif current["role"] == "citizen" and current["verified_at"] is None and current["suspended_at"] is None:
                account_mail(connection, current["account_id"], email, "activate")
        return {"message": "If registration can proceed, check your email for a verification link."}

    def forgot(payload: EmailInput, request: Request):
        email = payload.email.casefold()
        rate(request, "forgot", email)
        with engine.begin() as connection:
            current = identity(connection, email)
            if current and current["verified_at"] and current["suspended_at"] is None and current["password_hash"]:
                account_mail(connection, current["account_id"], email, "reset")
        return {"message": "If an eligible account exists, check your email for a reset link."}

    def finish_password(purpose: Literal["activate", "reset"], payload: CompletePassword, request: Request):
        rate(request, purpose, digest(payload.token))
        with engine.begin() as connection:
            item = challenge(connection, purpose, payload.token)
            account_id = item["account_id"]
            current = lock_password_account(connection, {"id": account_id}).mappings().one()
            if current["suspended_at"] or bool(current["verified_at"]) != (purpose == "reset"):
                raise HTTPException(400, "This link or challenge is invalid or expired.")
            consume(connection, purpose, payload.token)
            set_initial_password(connection, {"id": account_id, "hash": PASSWORDS.hash(payload.password)})
            consume_account_challenges(connection, {"id": account_id})
            revoke_sessions(connection, account_id)
            audit(connection, "email_verified" if purpose == "activate" else "password_reset", account_id)
        return {"message": "Password saved. Sign in to continue."}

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

    def mfa(payload: MFAInput, request: Request):
        rate(request, "mfa", digest(payload.token))
        with engine.connect() as connection:
            account_id = challenge(connection, "mfa", payload.token)["account_id"]
        throttle(engine, "mfa_account", str(account_id), 8)
        with engine.begin() as connection:
            item = challenge(connection, "mfa", payload.token)
            current = lock_mfa_account(connection, {"id": account_id}).mappings().one()
            encrypted = current["totp_encrypted"] or item["payload"]
            if not encrypted or current["suspended_at"]:
                raise HTTPException(401, "Invalid authentication code.")
            totp = pyotp.TOTP(encryption().decrypt(bytes(encrypted)).decode())
            now = datetime.now(UTC)
            step = totp.timecode(now)
            if not totp.verify(payload.code, for_time=now) or step <= (current["last_totp_step"] or 0):
                raise HTTPException(401, "Invalid authentication code.")
            consume(connection, "mfa", payload.token)
            record_totp(connection, {"id": account_id, "secret": bytes(encrypted), "step": step})
            audit(connection, "privileged_sign_in", account_id)
            return new_session(connection, account_id, mfa=True)

    def refresh(payload: Rotate, request: Request):
        throttle(engine, "refresh_transport", request.client.host if request.client else "unknown", 300, 60)
        result = rotate_session(engine, payload.refresh_token)
        if result is None:
            raise HTTPException(401, "Session expired. Sign in again.")
        return result

    def logout(payload: Rotate):
        with engine.begin() as connection:
            revoke_refresh_session(connection, {"digest": digest(payload.refresh_token)})

    def profile(actor: Actor, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        with engine.connect() as connection:
            row = get_profile(connection, {"id": actor.id}).mappings().one()
        return dict(row) | {"role": actor.role}

    def change_profile(payload: ProfileChange, actor: Actor):
        with engine.begin() as connection:
            update_profile(connection, {"id": actor.id, "name": payload.name})

    def sessions(actor: Actor):
        with engine.connect() as connection:
            return [dict(row) for row in list_sessions(connection, {"id": actor.id, "current": actor.session_id}).mappings()]

    def revoke(session_id: UUID, actor: Actor):
        with engine.begin() as connection:
            if not revoke_device(connection, {"id": actor.id, "session": session_id}).scalar_one_or_none():
                raise HTTPException(404, "Session not found.")
            audit(connection, "session_revoked", actor.id)

    def logout_everywhere(actor: Actor):
        with engine.begin() as connection:
            revoke_sessions(connection, actor.id)
            audit(connection, "logout_all", actor.id)

    def change_password(payload: ChangePassword, actor: Actor):
        throttle(engine, "password_change", str(actor.id), 8)
        with engine.begin() as connection:
            saved = lock_password_hash(connection, {"id": actor.id}).scalar_one()
            if not verify_password(payload.current_password, saved):
                raise HTTPException(401, "Current password is invalid.")
            update_password(connection, {"id": actor.id, "hash": PASSWORDS.hash(payload.password)})
            consume_account_challenges(connection, {"id": actor.id})
            revoke_sessions(connection, actor.id)
            audit(connection, "password_changed", actor.id)

    def invite(payload: Invite, actor: Actor):
        require_role(actor, "admin")
        throttle(engine, "invite", str(actor.id), 30, 3600)
        email = payload.email.casefold()
        with engine.begin() as connection:
            lock_email(connection, {"email": email})
            if identity(connection, email):
                raise HTTPException(409, "An account already uses this address.")
            if payload.existing_account_id and identity_exists(connection, {"id": payload.existing_account_id}).first():
                raise HTTPException(409, "That reporting account already has an identity.")
            account_id = add_identity(connection, email, payload.name, payload.role, payload.existing_account_id)
            account_mail(connection, account_id, email, "activate")
            audit(connection, "invite_" + payload.role, actor.id, account_id)
        return {"message": "Invitation queued."}

    def suspend(account_id: UUID, payload: Suspension, actor: Actor):
        require_role(actor, "admin")
        with engine.begin() as connection:
            saved = set_suspension(connection, {"id": account_id, "suspended": payload.suspended}).scalar_one_or_none()
            if saved is None:
                raise HTTPException(404, "Manageable account not found.")
            if payload.suspended:
                revoke_sessions(connection, account_id)
                consume_account_challenges(connection, {"id": account_id})
            audit(connection, "account_suspended" if payload.suspended else "account_restored", actor.id, account_id)

    def change_role(account_id: UUID, payload: RoleChange, actor: Actor):
        require_role(actor, "admin")
        with engine.begin() as connection:
            result = update_account_role(connection, {"id": account_id, "role": payload.role}).scalar_one_or_none()
            if result is None:
                raise HTTPException(404, "Eligible account not found.")
            revoke_sessions(connection, account_id)
            consume_account_challenges(connection, {"id": account_id})
            audit(connection, "role_set_" + payload.role, actor.id, account_id)

    def recent_audit(actor: Actor, before: Annotated[int | None, Query(ge=1)] = None):
        require_role(actor, "admin")
        with engine.connect() as connection:
            return [dict(row) for row in recent_audit_events(connection, {"before": before}).mappings()]

    def account_health(actor: Actor):
        require_role(actor, "admin")
        with engine.connect() as connection:
            status = mail_queue_health(connection).mappings().one()
        return dict(status)

    def list_accounts(actor: Actor, offset: Annotated[int, Query(ge=0, le=100000)] = 0):
        require_role(actor, "admin")
        with engine.connect() as connection:
            return [dict(row) for row in queries.list_accounts(connection, {"offset": offset}).mappings()]

    def notifications(actor: Actor, before: Annotated[int | None, Query(ge=1)] = None):
        with engine.connect() as connection:
            return [dict(row) for row in list_notifications(connection, actor.id, before)]

    def mark_read(notification_id: int, actor: Actor):
        with engine.begin() as connection:
            if not mark_notification_read(connection, actor.id, notification_id):
                raise HTTPException(404, "Notification not found.")

    return {
        "register": register,
        "forgot": forgot,
        "finish_password": finish_password,
        "login": login,
        "mfa": mfa,
        "refresh": refresh,
        "logout": logout,
        "profile": profile,
        "change_profile": change_profile,
        "sessions": sessions,
        "revoke": revoke,
        "logout_everywhere": logout_everywhere,
        "change_password": change_password,
        "invite": invite,
        "suspend": suspend,
        "change_role": change_role,
        "recent_audit": recent_audit,
        "account_health": account_health,
        "list_accounts": list_accounts,
        "notifications": notifications,
        "mark_read": mark_read,
    }
