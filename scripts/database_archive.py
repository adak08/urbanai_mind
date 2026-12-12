"""Back up the Compose database or restore into a new isolated database."""

import argparse
import re
import subprocess
from pathlib import Path


COMPOSE = ["docker", "compose", "exec", "-T", "db"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("backup", "inspect", "restore"):
        command = commands.add_parser(action)
        command.add_argument("archive", type=Path)
        if action == "backup":
            command.add_argument("--database", default="urbanmind")
        if action == "restore":
            command.add_argument("--target", required=True)
    args = parser.parse_args()
    if args.action == "backup":
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", args.database):
            parser.error("Invalid source database name.")
        with args.archive.open("xb") as output:
            try:
                subprocess.run(COMPOSE + ["pg_dump", "-U", "urbanmind", "-d", args.database, "-Fc", "--no-owner"],
                               stdout=output, check=True)
            except (OSError, subprocess.CalledProcessError):
                raise SystemExit("Backup failed. Treat the output as incomplete.") from None
        return
    with args.archive.open("rb") as archive:
        subprocess.run(COMPOSE + ["pg_restore", "--list"], stdin=archive, check=True)
        if args.action == "restore":
            if not re.fullmatch(r"urbanmind_restore_[a-z0-9_]{1,24}", args.target):
                parser.error("Choose a new database name beginning with urbanmind_restore_.")
            subprocess.run(COMPOSE + ["createdb", "-U", "urbanmind", args.target], check=True)
            archive.seek(0)
            subprocess.run(COMPOSE + ["pg_restore", "-U", "urbanmind", "-d", args.target, "--single-transaction",
                                      "--no-owner", "--no-privileges", "--exit-on-error"], stdin=archive, check=True)


if __name__ == "__main__":
    main()
