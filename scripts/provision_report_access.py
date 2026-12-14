"""Issue a 24-hour prototype credential from the trusted local workspace."""

import argparse
import os
import tempfile
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import create_engine, text

from backend.src.services.authorization.tokens import encode_report_token, load_report_jwt_key


def issue_token(role: str, database_url: str, path: Path, signing_key: bytes) -> None:
    is_new_account = not path.exists()
    if is_new_account:
        account_id = uuid4()
    else:
        key_lines = path.read_text(encoding="ascii").splitlines()
        account_id = UUID(next(line.split("=", 1)[1] for line in key_lines if line.startswith("REPORT_ACCOUNT_ID=")))
    expires_at = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=24)
    token = encode_report_token(account_id, expires_at, signing_key)
    digest = sha256(token.encode("ascii")).hexdigest()

    # Prepare the owner-local file before storing its hash. Earlier tokens expire on their own.
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="ascii", dir=path.parent, prefix=path.name + ".", delete=False,
    ) as pending:
        temporary = Path(pending.name)
        pending.write(f"REPORT_ACCOUNT_ID={account_id}\nREPORT_ACCESS_TOKEN={token}\n")
    try:
        with create_engine(database_url).begin() as connection:
            if is_new_account:
                connection.execute(text("""
                    INSERT INTO report_accounts (id, role) VALUES (:id, :role)
                """), {"id": account_id, "role": role})
            else:
                account_role = connection.execute(text("""
                    SELECT role FROM report_accounts WHERE id = :id
                """), {"id": account_id}).scalar_one_or_none()
                if account_role != role:
                    raise ValueError("The existing credential file does not match a reporting account with this role.")

            connection.execute(text("""
                INSERT INTO report_access_tokens (token_sha256, account_id, expires_at)
                VALUES (:digest, :id, :expires_at)
            """), {"digest": digest, "id": account_id, "expires_at": expires_at})
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    if os.getenv("APP_ENV", "development") != "development":
        raise SystemExit("Legacy token provision is development-only.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["citizen", "official", "admin"])
    args = parser.parse_args()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Set DATABASE_URL before provisioning local reporting access.")
    signing_key = load_report_jwt_key()
    if signing_key is None:
        raise SystemExit("Set REPORT_JWT_SECRET to 64 hex characters before issuing a reporting JWT.")
    path = Path(__file__).resolve().parents[1] / f".env.report-{args.role}.local"
    lock = path.with_name(path.name + ".lock")
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise SystemExit(f"Credential issuance already in progress for {args.role}.") from None
    try:
        issue_token(args.role, database_url, path, signing_key)
    finally:
        lock.unlink()
    print(f"Saved {args.role} access in {path.name}. The credential expires in 24 hours.")


if __name__ == "__main__":
    main()
