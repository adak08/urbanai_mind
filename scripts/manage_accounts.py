"""Provision reviewed identities and deliver local account mail."""

import argparse
import os
from uuid import UUID

from email_validator import validate_email
from sqlalchemy import create_engine, text

from backend.account_mail import deliver_account_mail
from backend.account_security import audit, environment, validate_configuration
from backend.accounts import account_mail, add_identity, identity
from backend.config import load_runtime_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    provision = commands.add_parser("provision")
    provision.add_argument("--role", choices=("citizen", "official", "admin"), required=True)
    provision.add_argument("--email", required=True)
    provision.add_argument("--name", required=True)
    provision.add_argument("--existing-account-id", type=UUID)
    deliver = commands.add_parser("deliver")
    deliver.add_argument("--development-only", action="store_true")
    args = parser.parse_args()
    load_runtime_environment()
    if args.action == "deliver" and args.development_only and environment() != "development":
        parser.error("This command only captures development mail. Use the deployment worker for live delivery.")
    validate_configuration()
    if not os.getenv("DATABASE_URL"):
        parser.error("Set DATABASE_URL or POSTGRES_PASSWORD before managing accounts.")
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True, connect_args={"timeout": 5})
    if args.action == "deliver":
        print(deliver_account_mail(engine))
        return
    email = validate_email(args.email, check_deliverability=False).normalized.casefold()
    name = args.name.strip()
    if not 0 < len(name) <= 100 or not name.isprintable():
        parser.error("Provide a valid display name.")
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email})
        current = identity(connection, email)
        if current:
            if (current["role"] != args.role or current["verified_at"] or current["suspended_at"] or
                    args.existing_account_id and current["account_id"] != args.existing_account_id):
                parser.error("The existing identity cannot be changed with this command.")
            account_id = current["account_id"]
        else:
            account_id = add_identity(connection, email, name, args.role, args.existing_account_id)
        account_mail(connection, account_id, email, "activate")
        audit(connection, "operator_provision_" + args.role, target=account_id)
    print("Account activation queued.")


if __name__ == "__main__":
    main()
