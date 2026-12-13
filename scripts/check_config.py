"""Inspect configuration without returning values or sending mail or uploads."""

import argparse
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe

import requests
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from backend.config import ROOT_ENV, ConfigFileError, read_root_env, runtime_environment
from backend.openaq import BASE_URL, STATIONS


PROVIDER_KEYS = {
    "brevo": ("BREVO_API_KEY", "ACCOUNT_MAIL_FROM"),
    "google_oauth": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
    "gemini": ("GEMINI_API_KEY", "LLM_MODEL"),
    "openaq": ("OPENAQ_API_KEY",),
    "cloudinary": ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"),
}
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
CLOUD_NAME = re.compile(r"[A-Za-z0-9_-]+")


def presence(value):
    return "configured" if (value or "").strip() else "missing"


def valid_fernet(key):
    try:
        Fernet(key.encode("ascii"))
    except ValueError:
        return False
    return True


def valid_database(url):
    try:
        return bool(make_url(url).database)
    except (ArgumentError, ValueError):
        return False


def integration_states(settings):
    mode = settings.get("APP_ENV", "development")
    provider = settings.get("LLM_PROVIDER", "").casefold()
    storage = settings.get("REPORT_PHOTO_STORAGE", "postgres")
    states = {
        "brevo": "configured" if mode in {"staging", "production"} else "disabled",
        "google_oauth": "configured" if any(settings.get(key) for key in PROVIDER_KEYS["google_oauth"]) else "disabled",
        "gemini": {"gemini": "configured", "": "disabled", "none": "disabled"}.get(provider, "failed"),
        "openaq": "configured" if settings.get("ENABLE_LOCAL_PM25_SAMPLE") == "1" else "disabled",
        "cloudinary": {"cloudinary": "configured", "postgres": "disabled"}.get(storage, "failed"),
    }
    for name, keys in PROVIDER_KEYS.items():
        required = (*keys, "ACCOUNT_CRYPTO_KEY") if name == "google_oauth" else keys
        if states[name] == "configured" and any(not settings.get(key) for key in required):
            states[name] = "missing"
    if states["google_oauth"] == "configured" and not valid_fernet(settings["ACCOUNT_CRYPTO_KEY"]):
        states["google_oauth"] = "failed"
    if states["gemini"] == "configured" and not MODEL_NAME.fullmatch(settings["LLM_MODEL"]):
        states["gemini"] = "failed"
    if states["cloudinary"] == "configured" and not CLOUD_NAME.fullmatch(settings["CLOUDINARY_CLOUD_NAME"]):
        states["cloudinary"] = "failed"
    return states


def request_json(url, *, method="GET", **kwargs):
    with requests.request(method, url, timeout=(4, 8), allow_redirects=False, **kwargs) as response:
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        return response.status_code, payload if isinstance(payload, dict) else {}


def provider_result(response, verified, *, invalid=False):
    if response in {401, 403} or invalid:
        return {"response": "configured", "authorization": "failed"}
    if not 200 <= response < 300:
        return {"response": "failed"}
    return {"response": "configured", "verification": "configured" if verified else "failed"}


def check_brevo(settings):
    headers = {"api-key": settings["BREVO_API_KEY"]}
    status, _ = request_json("https://api.brevo.com/v3/account", headers=headers)
    if status != 200:
        return provider_result(status, False)
    status, payload = request_json("https://api.brevo.com/v3/senders", headers=headers)
    verified = any(
        isinstance(sender, dict) and sender.get("active") is True
        and str(sender.get("email", "")).casefold() == settings["ACCOUNT_MAIL_FROM"].casefold()
        for sender in payload.get("senders") or []
    )
    return provider_result(status, verified)


def check_google_oauth(settings):
    # An invented, unusable code cannot sign in a user. Google may reject the
    # client or advance to grant validation. Browser consent remains a separate check.
    status, payload = request_json("https://oauth2.googleapis.com/token", method="POST", data={
        "client_id": settings["GOOGLE_CLIENT_ID"], "client_secret": settings["GOOGLE_CLIENT_SECRET"],
        "redirect_uri": settings.get("APP_PUBLIC_ORIGIN", "http://127.0.0.1:3000").rstrip("/")
        + "/api/account/google/callback",
        "code": token_urlsafe(32), "code_verifier": token_urlsafe(48), "grant_type": "authorization_code",
    })
    error = payload.get("error")
    if status == 400 and error == "invalid_grant":
        return {"token_endpoint": "configured"}
    if error == "redirect_uri_mismatch":
        return {"redirect_uri": "failed"}
    return provider_result(status, False, invalid=error in ("invalid_client", "unauthorized_client", "deleted_client"))


def check_gemini(settings):
    model = settings["LLM_MODEL"]
    status, payload = request_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}", headers={
        "x-goog-api-key": settings["GEMINI_API_KEY"],
    })
    error = payload.get("error", {})
    invalid = isinstance(error, dict) and any(
        isinstance(detail, dict) and detail.get("reason") == "API_KEY_INVALID"
        for detail in error.get("details") or []
    )
    if status == 404:
        return {"response": "configured", "model": "failed"}
    return provider_result(status, "generateContent" in (payload.get("supportedGenerationMethods") or []), invalid=invalid)


def check_openaq(settings):
    headers = {"X-API-Key": settings["OPENAQ_API_KEY"]}
    for station in STATIONS:
        status, payload = request_json(f"{BASE_URL}/locations/{station.location_id}", headers=headers)
        results = payload.get("results") or []
        verified = len(results) == 1 and results[0].get("id") == station.location_id
        if status != 200 or not verified:
            return provider_result(status, False)
    return provider_result(200, True)


def check_cloudinary(settings):
    cloud = settings["CLOUDINARY_CLOUD_NAME"]
    status, payload = request_json(f"https://api.cloudinary.com/v1_1/{cloud}/ping", auth=(
        settings["CLOUDINARY_API_KEY"], settings["CLOUDINARY_API_SECRET"],
    ))
    return provider_result(status, payload.get("status") == "ok")


CHECKS = {
    "brevo": check_brevo, "google_oauth": check_google_oauth, "gemini": check_gemini,
    "openaq": check_openaq, "cloudinary": check_cloudinary,
}


def safe_check(check, settings):
    try:
        return check(settings)
    except (requests.RequestException, ValueError, AttributeError, TypeError, KeyError, IndexError):
        return {"response": "failed"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use bounded provider metadata and OAuth endpoint checks.")
    parser.add_argument("--local-api", action="store_true", help="Check the API on loopback port 8000 separately.")
    args = parser.parse_args(argv)
    try:
        file_settings = read_root_env()
    except ConfigFileError:
        print(json.dumps({"root_env": "failed"}))
        return 1
    settings = runtime_environment(file_settings, os.environ)
    states = integration_states(settings)
    snapshot = {"root_env": "configured" if ROOT_ENV.is_file() else "missing"}
    database = settings.get("DATABASE_URL", "")
    crypto = settings.get("ACCOUNT_CRYPTO_KEY", "")
    jwt = settings.get("REPORT_JWT_SECRET", "")
    snapshot["runtime"] = {
        "database": presence(database) if not database or valid_database(database) else "failed",
        "postgres_password": presence(settings.get("POSTGRES_PASSWORD")),
        "account_crypto": presence(crypto) if not crypto or valid_fernet(crypto) else "failed",
        "legacy_report_signing": presence(jwt) if not jwt or re.fullmatch(r"[0-9a-fA-F]{64}", jwt) else "failed",
    }
    snapshot["integrations"] = integrations = {}
    for name, keys in PROVIDER_KEYS.items():
        integrations[name] = {
            "integration": states[name],
            "root": {key: presence(file_settings.get(key)) for key in keys},
            "effective": {key: presence(settings.get(key)) for key in keys},
        }
    if args.live:
        # A complete credential set can be checked even when its application adapter is disabled.
        probes = {name: check for name, check in CHECKS.items()
                  if all(settings.get(key) for key in PROVIDER_KEYS[name])}
        if not MODEL_NAME.fullmatch(settings.get("LLM_MODEL", "")):
            probes.pop("gemini", None)
        if not CLOUD_NAME.fullmatch(settings.get("CLOUDINARY_CLOUD_NAME", "")):
            probes.pop("cloudinary", None)
        with ThreadPoolExecutor(max_workers=len(CHECKS)) as executor:
            futures = {name: executor.submit(safe_check, check, settings) for name, check in probes.items()}
            for name, future in futures.items():
                integrations[name]["provider"] = future.result()
    if args.local_api:
        def check_api():
            result = {}
            for endpoint, name in (("health/live", "reachability"), ("health/ready", "readiness"),
                                   ("api/account/google/status", "google_oauth")):
                try:
                    status, payload = request_json("http://127.0.0.1:8000/" + endpoint)
                    state = payload.get("state") if name == "google_oauth" else "configured"
                    result[name] = state if status == 200 and state in {"configured", "disabled", "failed"} else "failed"
                except requests.RequestException:
                    result[name] = "failed"
            return result
        snapshot["local_api"] = check_api()
    print(json.dumps(snapshot, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
