from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from backend.account_mail import BREVO_SEND_URL, BrevoRejected, deliver_brevo
from backend.account_security import validate_configuration


@pytest.mark.parametrize(("status", "result", "error"), [
    (201, {"messageId": "test-message"}, None),
    (400, {"code": "duplicate_parameter"}, None),
    (429, {}, OSError),
    (503, {}, OSError),
    (401, {}, BrevoRejected),
])
def test_brevo_transactional_response(monkeypatch, status, result, error):
    monkeypatch.setenv("BREVO_API_KEY", "test-only")
    monkeypatch.setenv("ACCOUNT_MAIL_FROM", "sender@example.org")
    response = MagicMock(status_code=status)
    response.json.return_value = result
    response.__enter__.return_value = response
    post = MagicMock(return_value=response)
    monkeypatch.setattr("backend.account_mail.requests.post", post)
    job = {"id": uuid4(), "recipient": "test@example.org"}
    if error:
        with pytest.raises(error):
            deliver_brevo(job, "Test activation email")
    else:
        deliver_brevo(job, "Test activation email")
    request = post.call_args
    assert request.args == (BREVO_SEND_URL,)
    assert request.kwargs["timeout"] == (3, 8) and request.kwargs["allow_redirects"] is False
    assert request.kwargs["json"]["headers"] == {"idempotencyKey": str(job["id"])}
    assert request.kwargs["json"]["to"] == [{"email": job["recipient"], "removeTrackingPixel": True}]


def test_live_environment_requires_brevo_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("APP_PUBLIC_ORIGIN", "https://staging.example.org")
    monkeypatch.setenv("ACCOUNT_CRYPTO_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ACCOUNT_MAIL_FROM", "sender@example.org")
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="BREVO_API_KEY"):
        validate_configuration()
    monkeypatch.setenv("BREVO_API_KEY", "test-only")
    validate_configuration()
