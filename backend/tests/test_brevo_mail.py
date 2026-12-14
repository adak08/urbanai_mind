from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from backend.src.integrations.brevo import BREVO_SEND_URL, BrevoAccessBlocked, BrevoRejected, deliver_brevo
from backend.src.config.accounts import validate_configuration
from backend.src.services.notifications import mail


@pytest.mark.parametrize(("status", "result", "error"), [
    (201, {"messageId": "test-message"}, None),
    (400, {"code": "duplicate_parameter"}, None),
    (429, {}, OSError),
    (503, {}, OSError),
    (401, {}, BrevoRejected),
    (401, {"message": "Unrecognised IP address 192.0.2.1"}, BrevoAccessBlocked),
])
def test_brevo_transactional_response(monkeypatch, status, result, error):
    monkeypatch.setenv("BREVO_API_KEY", "test-only")
    monkeypatch.setenv("ACCOUNT_MAIL_FROM", "UrbanMind AI <sender@example.org>")
    response = MagicMock(status_code=status)
    response.json.return_value = result
    response.__enter__.return_value = response
    post = MagicMock(return_value=response)
    monkeypatch.setattr("backend.src.integrations.brevo.requests.post", post)
    job = {"id": uuid4(), "recipient": "test@example.org"}
    if error:
        with pytest.raises(error) as raised:
            deliver_brevo(job, "Test activation email")
        assert "192.0.2.1" not in str(raised.value)
    else:
        deliver_brevo(job, "Test activation email")
    request = post.call_args
    assert request.args == (BREVO_SEND_URL,)
    assert request.kwargs["timeout"] == (3, 8) and request.kwargs["allow_redirects"] is False
    assert request.kwargs["json"]["headers"] == {"idempotencyKey": str(job["id"])}
    assert request.kwargs["json"]["to"] == [{"email": job["recipient"], "removeTrackingPixel": True}]
    assert request.kwargs["json"]["sender"] == {"email": "sender@example.org", "name": "UrbanMind AI"}


def test_live_environment_requires_brevo_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("ACCOUNT_MAIL_TRANSPORT", raising=False)
    monkeypatch.setenv("APP_PUBLIC_ORIGIN", "https://staging.example.org")
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ACCOUNT_MAIL_FROM", "sender@example.org")
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="BREVO_API_KEY"):
        validate_configuration()
    monkeypatch.setenv("BREVO_API_KEY", "test-only")
    validate_configuration()


def test_development_brevo_has_no_capture_fallback(monkeypatch, tmp_path):
    encryption = Fernet(Fernet.generate_key())
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ACCOUNT_MAIL_TRANSPORT", "brevo")
    monkeypatch.setattr(mail, "encryption", lambda: encryption)
    inbox = tmp_path / "capture"
    monkeypatch.setenv("ACCOUNT_LOCAL_MAIL_DIR", str(inbox))
    job = {"id": uuid4(), "recipient": "test@example.org", "payload": encryption.encrypt(b"fixture-link")}
    send = MagicMock(side_effect=BrevoAccessBlocked("ip_restriction"))
    monkeypatch.setattr(mail, "deliver_brevo", send)
    with pytest.raises(BrevoAccessBlocked, match="^ip_restriction$"):
        mail.deliver(job)
    send.assert_called_once()
    assert not inbox.exists()
