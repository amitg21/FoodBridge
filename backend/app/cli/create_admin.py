import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth_security import AuthError, AuthLimits, Passwords
from app.core.config import DatabaseSettings
from app.core.database import Database
from app.schemas.auth import Account, NewAccount
from app.services.auth import create_account


def provision_admin(database: Database, account: NewAccount) -> Account:
    if not account.email.rpartition("@")[2].endswith(".invalid"):
        raise AuthError(
            422,
            "INVALID_INPUT",
            "Synthetic administrator email must use a .invalid domain.",
        )
    passwords = Passwords(AuthLimits())
    return create_account(
        database,
        passwords.hash(account.password),
        account,
        role="ADMIN",
        event="LOCAL_ADMIN_CREATED",
    )


def local_database() -> Database:
    settings = DatabaseSettings()
    if (settings.host, settings.port, settings.name, settings.user) != (
        "127.0.0.1",
        3306,
        "foodbridge_dev",
        "foodbridge_app",
    ):
        raise AuthError(
            403,
            "FORBIDDEN",
            "The CLI requires the local development database and its app account.",
        )
    database = Database(settings)
    try:
        with database.engine.connect() as connection:
            schema, account = connection.exec_driver_sql(
                "SELECT DATABASE(), CURRENT_USER()"
            ).one()
            if (schema, account) != ("foodbridge_dev", "foodbridge_app@127.0.0.1"):
                raise AuthError(
                    403,
                    "FORBIDDEN",
                    "The authenticated database target is not the local development target.",
                )
    except SQLAlchemyError, AuthError:
        database.engine.dispose()
        raise
    return database


def read_password() -> str:
    with warnings.catch_warnings():
        # Abort rather than using the getpass fallback that can echo input.
        warnings.simplefilter("error", GetPassWarning)
        password = getpass(
            "Synthetic administrator password (8-128 characters): ", echo_char="*"
        )
        confirmation = getpass(
            "Confirm synthetic administrator password: ", echo_char="*"
        )
    if password != confirmation:
        raise AuthError(422, "INVALID_INPUT", "Passwords do not match.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a synthetic administrator in the local development database."
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name", required=True)
    args = parser.parse_args(argv)
    try:
        account = NewAccount.model_validate(
            {
                "email": args.email,
                "display_name": args.display_name,
                "password": read_password(),
            }
        )
        database = local_database()
        try:
            created = provision_admin(database, account)
        finally:
            database.engine.dispose()
    except GetPassWarning, EOFError, KeyboardInterrupt:
        print(
            "Administrator creation requires an interactive, non-echoing password prompt.",
            file=sys.stderr,
        )
    except ValidationError, OSError:
        print(
            "Administrator input or local database settings are invalid.",
            file=sys.stderr,
        )
    except AuthError as error:
        if error.code == "EMAIL_CONFLICT":
            print(
                "The email already belongs to an account. No account was changed.",
                file=sys.stderr,
            )
        else:
            print(str(error), file=sys.stderr)
    except SQLAlchemyError:
        print(
            "Administrator creation failed because the local database is unavailable.",
            file=sys.stderr,
        )
    else:
        print(f"Created synthetic administrator {created.id}.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
