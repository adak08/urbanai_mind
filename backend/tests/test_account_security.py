import re
import json
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import jwt
import pyotp
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text

from backend.src.services.notifications.mail import deliver_account_mail
from backend.src.services.notifications.enqueue import account_mail
from backend.src.services.authentication.identities import add_identity
from backend.tests.test_reports import reporting


PASSWORD = "an isolated development fixture password"


@pytest.fixture(autouse=True)
def capture_fixture_mail(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ACCOUNT_MAIL_TRANSPORT", "capture")


def auth(payload):
    return {"Authorization": "Bearer " + payload["access_token"]}


def token_from_inbox(engine, path, purpose):
    assert deliver_account_mail(engine)["sent"] == 1
    for file in path.glob("*.eml"):
        content = BytesParser(policy=policy.default).parsebytes(file.read_bytes()).get_content()
        code = re.search(rf"mode={purpose}#([A-Za-z0-9_-]{{43}})", content)
        if code:
            return code[1]
    raise AssertionError("Local account message was not delivered.")


def test_citizen_activation_recovery_and_replay(reporting, tmp_path, monkeypatch):
    client, roles, engine = reporting
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ACCOUNT_LOCAL_MAIL_DIR", str(tmp_path))
    account = "/api/account"
    assert client.get(account + "/mail-mode").json() == {"local_capture": True}
    signup = {"email": "citizen-test@example.org", "name": "TEST citizen"}
    login = {"email": signup["email"], "password": PASSWORD}
    assert client.post(account + "/register", json=signup | {"role": "admin"}).status_code == 422
    assert client.post(account + "/register", json=signup).status_code == 202
    assert client.post(account + "/login", json=login).status_code == 401
    activate = {"token": token_from_inbox(engine, tmp_path, "activate"), "password": PASSWORD}
    assert client.post(account + "/password/activate", json=activate).status_code == 200
    assert client.post(account + "/password/activate", json=activate).status_code == 400
    signed = client.post(account + "/login", json=login)
    assert signed.status_code == 200
    initial = signed.json()
    assert client.get("/api/me/access", headers=auth(initial)).json()["role"] == "citizen"
    assert client.get("/api/reports", headers=auth(initial)).status_code == 403
    reported = client.post("/api/reports", json={"description": "TEST notification content"},
                           headers=auth(initial) | {"Idempotency-Key": str(uuid4())})
    assert reported.status_code == 201, reported.text
    report_id = reported.json()["id"]
    reviewed = client.patch(f"/api/reports/{report_id}/review", headers=roles["official"], json={
        "expected_status": "unverified", "decision": "needs_information", "reason": "TEST reviewed submission",
    })
    assert reviewed.status_code == 200, reviewed.text
    [notice] = client.get(account + "/notifications", headers=auth(initial)).json()
    assert notice["report_id"] == report_id and notice["status"] == "needs_information"
    assert client.patch(account + f"/notifications/{notice['id']}", headers=auth(initial)).status_code == 204
    assert client.post(account + "/admin/invite", json=signup | {"role": "official"}, headers=auth(initial)).status_code == 403
    rotated = client.post(account + "/refresh", json={"refresh_token": initial["refresh_token"]}).json()
    assert client.get(account + "/profile", headers=auth(rotated)).status_code == 200
    assert client.get(account + "/profile", headers=auth(initial)).status_code == 401
    assert client.post(account + "/refresh", json={"refresh_token": initial["refresh_token"]}).status_code == 401
    assert client.get(account + "/profile", headers=auth(rotated)).status_code == 401
    assert client.post(account + "/forgot", json={"email": signup["email"]}).json() == client.post(
        account + "/forgot", json={"email": "unknown-test@example.org"}).json()
    reset = {"token": token_from_inbox(engine, tmp_path, "reset"), "password": PASSWORD + " changed"}
    assert client.post(account + "/password/reset", json=reset).status_code == 200
    assert client.post(account + "/login", json=login).status_code == 401
    final = client.post(account + "/login", json=login | {"password": reset["password"]}).json()
    assert client.delete(account + "/sessions", headers=auth(final)).status_code == 204
    assert client.get(account + "/profile", headers=auth(final)).status_code == 401


def test_citizen_verification_through_development_brevo(reporting, tmp_path, monkeypatch):
    client, _, engine = reporting
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ACCOUNT_MAIL_TRANSPORT", "brevo")
    monkeypatch.setenv("BREVO_API_KEY", "fixture-key")
    monkeypatch.setenv("ACCOUNT_MAIL_FROM", "UrbanMind AI <sender@example.org>")
    monkeypatch.setenv("ACCOUNT_LOCAL_MAIL_DIR", str(tmp_path))
    rejected = MagicMock(status_code=401)
    rejected.__enter__.return_value = rejected
    rejected.json.return_value = {"message": "Unrecognized IP address 192.0.2.1"}
    accepted = MagicMock(status_code=201)
    accepted.__enter__.return_value = accepted
    accepted.json.return_value = {"messageId": "fixture-accepted"}
    send = MagicMock(side_effect=[rejected, accepted])
    monkeypatch.setattr("backend.src.integrations.brevo.requests.post", send)

    address = "brevo-fixture@example.org"
    root = "/api/account"
    login = {"email": address, "password": PASSWORD}
    mail_mode = client.get(root + "/mail-mode")
    assert mail_mode.json() == {"local_capture": False}
    assert mail_mode.headers["Cache-Control"] == "private, no-store"
    assert client.post(root + "/register", json={"email": address, "name": "Test citizen"}).status_code == 202
    assert deliver_account_mail(engine) == {"sent": 0, "retry": 1, "failed": 0}
    assert not list(tmp_path.glob("*.eml"))
    with engine.begin() as connection:
        connection.execute(text("UPDATE account_email_jobs SET due_at=now()"))
    assert deliver_account_mail(engine) == {"sent": 1, "retry": 0, "failed": 0}
    request = send.call_args.kwargs["json"]
    assert request["to"][0]["email"] == address
    token = re.search(r"mode=activate#([A-Za-z0-9_-]{43})", request["textContent"])[1]
    assert client.post(root + "/login", json=login).status_code == 401
    assert client.post(root + "/password/activate", json={"token": token, "password": PASSWORD}).status_code == 200
    assert client.post(root + "/login", json=login).status_code == 200


def test_mfa_enrollment_keeps_existing_administrator_id(reporting, tmp_path, monkeypatch):
    client, _, engine = reporting
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ACCOUNT_LOCAL_MAIL_DIR", str(tmp_path))
    email = "admin-test@example.org"
    root = "/api/account"
    with engine.begin() as connection:
        existing = connection.execute(text("SELECT id FROM report_accounts WHERE role='admin'")).scalar_one()
        assert add_identity(connection, email, "TEST administrator", "admin", existing) == existing
        account_mail(connection, existing, email, "activate")
    activate = {"token": token_from_inbox(engine, tmp_path, "activate"), "password": PASSWORD}
    assert client.post(root + "/password/activate", json=activate).status_code == 200
    pending = client.post(root + "/login", json={"email": email, "password": PASSWORD}).json()
    assert pending["mfa_required"] and "access_token" not in pending
    verified = client.post(root + "/mfa", json={
        "token": pending["challenge"], "code": pyotp.TOTP(pending["enrollment_key"]).now(),
    })
    assert verified.status_code == 200, verified.text
    assert client.get("/api/me/access", headers=auth(verified.json())).json()["role"] == "admin"
    audit = client.get(root + "/admin/audit", headers=auth(verified.json())).json()
    assert any(row["action"] == "privileged_sign_in" and row["actor_id"] == str(existing) for row in audit)
    assert client.patch(root + f"/admin/accounts/{existing}", headers=auth(verified.json()), json={"suspended": True}).status_code == 404


def test_google_callback_validates_state_signature_and_nonce(reporting, monkeypatch):
    client, _, _ = reporting
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("APP_PUBLIC_ORIGIN", "http://localhost:3000")
    root = "/api/account/google"
    started = client.post(root + "/start")
    assert started.status_code == 200, started.text
    args = parse_qs(urlsplit(started.json()["authorization_url"]).query)
    assert args["code_challenge_method"] == ["S256"]
    redirect_uri = "http://localhost:3000/api/account/google/callback"
    assert args["redirect_uri"] == [redirect_uri]
    callback = {"context": started.json()["context"], "state": args["state"][0], "code": "test-provider-code"}
    assert client.post(root + "/finish", json=callback | {"state": "wrong"}).status_code == 401
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    signing_jwk["kid"] = "test-key"
    now = datetime.now(UTC)
    claims = {"aud": "test-client", "iss": "https://accounts.google.com", "iat": now,
              "exp": now + timedelta(minutes=3), "sub": "test-subject", "nonce": "wrong",
              "email": "google-fixture@example.org", "email_verified": True}

    def fake_provider(_oauth, _url, **kwargs):
        assert kwargs["code_verifier"] and kwargs["allow_redirects"] is False
        assert _oauth.redirect_uri == kwargs["redirect_uri"] == redirect_uri
        return {"id_token": jwt.encode(claims, private, algorithm="RS256", headers={"kid": "test-key"}), "access_token": "fixture"}

    class JWKSResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def raise_for_status(self):
            pass

        def json(self):
            return {"keys": [signing_jwk]}

    exchange = MagicMock(side_effect=fake_provider)
    monkeypatch.setattr("backend.src.integrations.google_oauth.OAuth2Session.fetch_token",
                        lambda oauth, url, **kwargs: exchange(oauth, url, **kwargs))
    monkeypatch.setattr("backend.src.integrations.google_oauth.requests.get", lambda *_args, **_kwargs: JWKSResponse())
    with monkeypatch.context() as changed_origin:
        changed_origin.setenv("APP_PUBLIC_ORIGIN", "http://127.0.0.1:3000")
        assert client.post(root + "/finish", json=callback).status_code == 401
    exchange.assert_not_called()
    assert client.post(root + "/finish", json=callback).status_code == 401
    claims["nonce"] = args["nonce"][0]
    signed_in = client.post(root + "/finish", json=callback)
    assert signed_in.status_code == 200, signed_in.text
    assert client.get("/api/me/access", headers=auth(signed_in.json())).json()["role"] == "citizen"
