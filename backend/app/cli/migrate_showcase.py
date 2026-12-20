"""Controlled hosted schema operations for an isolated operator session."""

import argparse
import sys
from argparse import Namespace
from pathlib import Path

from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError

from alembic import command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("upgrade", "current", "check"))
    args = parser.parse_args(argv)
    backend = Path(__file__).resolve().parents[2]
    config = Config(
        str(backend / "alembic.ini"),
        cmd_opts=Namespace(x=["target=showcase"]),
        attributes={"showcase_forward_only": True},
    )
    config.set_main_option("script_location", str(backend / "alembic"))
    try:
        if args.action == "upgrade":
            command.upgrade(config, "head")
        elif args.action == "current":
            command.current(config, check_heads=True)
        else:
            command.check(config)
    except CommandError, SQLAlchemyError:
        print(
            "Showcase schema operation failed. Verify connectivity, grants, and schema state.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
