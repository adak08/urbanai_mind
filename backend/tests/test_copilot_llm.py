import json
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from backend.src.integrations.gemini import GeminiModel, load_copilot_model
from backend.src.exceptions.providers import ModelUnavailable


def test_gemini_uses_structured_reply_and_server_side_header(monkeypatch):
    model = GeminiModel("gemini-test", "synthetic-key")

    def request_reply(request, timeout):
        assert request.full_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
        assert dict((key.lower(), value) for key, value in request.header_items())["x-goog-api-key"] == "synthetic-key"
        content = json.loads(request.data)
        assert "synthetic-key" not in request.data.decode()
        assert content["generationConfig"]["responseMimeType"] == "application/json"
        assert content["generationConfig"]["responseJsonSchema"]["required"] == ["status", "answer"]
        assert timeout == 7
        return BytesIO(json.dumps({"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": '{"status":"answered","answer":"Test only."}'}]},
        }]}).encode())

    monkeypatch.setattr(model, "_http", SimpleNamespace(open=request_reply))
    assert model.general("What is AI?").answer == "Test only."

    def rate_limit(request, timeout):
        raise HTTPError(request.full_url, 429, "test provider body", {}, BytesIO())

    monkeypatch.setattr(model, "_http", SimpleNamespace(open=rate_limit))
    with pytest.raises(ModelUnavailable, match="^rate_limited$"):
        model.general("What is AI?")


def test_configuration_needs_provider_model_and_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert load_copilot_model() is None
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    assert isinstance(load_copilot_model(), GeminiModel)
    monkeypatch.setenv("LLM_MODEL", "../unrecognized")
    assert load_copilot_model() is None
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite?other=1")
    assert load_copilot_model() is None
