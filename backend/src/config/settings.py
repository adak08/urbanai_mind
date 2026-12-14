"""Load the repository's local defaults at service startup."""

import os
from pathlib import Path

from dotenv.parser import parse_stream
from sqlalchemy.engine import URL


ROOT = Path(__file__).resolve().parents[3]
ROOT_ENV = ROOT / ".env"
SETTINGS = frozenset({
    "DATABASE_URL", "POSTGRES_PASSWORD", "APP_ENV", "APP_PUBLIC_ORIGIN",
    "REPORT_JWT_SECRET", "REPORT_PHOTO_STORAGE", "CLOUDINARY_CLOUD_NAME",
    "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET", "ENABLE_LOCAL_PM25_SAMPLE",
    "OPENAQ_API_KEY", "REPORT_EMBEDDING_MODEL_PATH", "LLM_PROVIDER", "LLM_MODEL",
    "GEMINI_API_KEY", "TESSDATA_PREFIX", "ACCOUNT_CRYPTO_KEY",
    "ACCOUNT_LOCAL_MAIL_DIR", "ACCOUNT_MAIL_TRANSPORT", "ACCOUNT_MAIL_FROM", "BREVO_API_KEY",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
})


class ConfigFileError(RuntimeError):
    pass


def read_root_env(path: Path = ROOT_ENV) -> dict[str, str]:
    """Read literal dotenv values and reject ambiguous definitions."""
    values: dict[str, str] = {}
    try:
        with path.open(encoding="utf-8-sig") as stream:
            for entry in parse_stream(stream):
                if entry.error or (entry.key and entry.value is None):
                    raise ConfigFileError(f"Invalid .env syntax at line {entry.original.line}.")
                if entry.key in values:
                    raise ConfigFileError(f"Duplicate .env definition at line {entry.original.line}.")
                if entry.key is not None and entry.value is not None:
                    values[entry.key] = entry.value
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        raise ConfigFileError("Cannot read the root .env as UTF-8.") from None
    return values


def runtime_environment(file_settings, process_settings) -> dict[str, str]:
    settings = {name: process_settings.get(name, file_settings.get(name, "")).strip()
                for name in SETTINGS if name in process_settings or name in file_settings}
    if settings.get("POSTGRES_PASSWORD"):
        settings["POSTGRES_PASSWORD"] = process_settings.get("POSTGRES_PASSWORD", file_settings.get("POSTGRES_PASSWORD"))
    if "DATABASE_URL" not in settings and settings.get("POSTGRES_PASSWORD"):
        settings["DATABASE_URL"] = URL.create(
            "postgresql+pg8000", username="urbanmind", password=settings["POSTGRES_PASSWORD"],
            host="127.0.0.1", port=5432, database="urbanmind",
        ).render_as_string(hide_password=False)
    return settings


def load_runtime_environment() -> None:
    os.environ.update(runtime_environment(read_root_env(), os.environ))
