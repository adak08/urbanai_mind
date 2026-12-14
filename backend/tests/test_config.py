import json

import pytest
from sqlalchemy.engine import make_url

from backend.src.config.settings import ConfigFileError, read_root_env, runtime_environment
from scripts import check_config


def test_root_env_parses_literal_secrets_and_process_overrides(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "POSTGRES_PASSWORD=' pass#@$word% ' # example\n"
        "BREVO_API_KEY = \"fixture-brevo\"\nGOOGLE_CLIENT_ID=fixture-id\n"
        "GOOGLE_CLIENT_SECRET='fixture=${literal}'\nUNRELATED=value\n",
        encoding="utf-8-sig",
    )
    settings = runtime_environment(read_root_env(dotenv), {"BREVO_API_KEY": ""})
    assert settings["BREVO_API_KEY"] == ""
    assert settings["GOOGLE_CLIENT_ID"] == "fixture-id"
    assert settings["GOOGLE_CLIENT_SECRET"] == "fixture=${literal}"
    assert "UNRELATED" not in settings
    url = make_url(settings["DATABASE_URL"])
    assert (url.host, url.password) == ("127.0.0.1", " pass#@$word% ")


def test_duplicate_definitions_fail_without_echoing_content(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("BREVO_API_KEY=fixture-one\nBREVO_API_KEY=fixture-two\n", encoding="utf-8")
    with pytest.raises(ConfigFileError, match=r"^Duplicate .env definition at line 2\.$"):
        read_root_env(dotenv)


def test_diagnostic_distinguishes_disabled_rejected_and_unreachable(monkeypatch, capsys):
    monkeypatch.setattr(check_config, "read_root_env", lambda: {
        "BREVO_API_KEY": "fixture-brevo", "ACCOUNT_MAIL_FROM": "fixture@example.net",
        "GOOGLE_CLIENT_ID": "fixture-id",
    })
    monkeypatch.setattr(check_config, "os", type("Environment", (), {"environ": {}}))
    def response(url, **_kwargs):
        if url.startswith("https://api.brevo.com/"):
            return 401, {"message": "fixture-brevo"}
        raise check_config.requests.ConnectionError("fixture-network")
    monkeypatch.setattr(check_config, "request_json", response)
    assert check_config.main(["--live", "--local-api"]) == 0
    result = capsys.readouterr().out
    assert "fixture-" not in result
    diagnostic = json.loads(result)
    assert diagnostic["integrations"]["brevo"]["integration"] == "disabled"
    assert diagnostic["integrations"]["brevo"]["provider"]["authorization"] == "failed"
    assert diagnostic["integrations"]["google_oauth"]["integration"] == "missing"
    assert diagnostic["local_api"]["reachability"] == "failed"
