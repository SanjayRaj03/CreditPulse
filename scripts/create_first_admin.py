"""One-time operator script to bootstrap the first Admin account.

Follows API_DESIGN.md and USER_ROLES.md:
- Password is typed interactively at run time (hidden prompt, entered twice) and NEVER
  stored in code, config files, .env, or logs.
- Enforces minimum 12-character password length and hashes with Argon2 library defaults.
- Refuses to run if ANY Admin account already exists in the database.
- Writes a `first_admin_created` audit entry in the same transaction.

Usage:
    python -m scripts.create_first_admin
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy.orm import Session

from backend.app.core.security import MIN_PASSWORD_LENGTH, hash_password, validate_password_policy
from backend.app.database.session import create_db_engine, create_session_factory
from backend.app.models.entities import User
from backend.app.repositories import audit_repo, user_repo


def create_first_admin(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Create the initial Admin account inside one atomic transaction."""
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    if not clean_email or "@" not in clean_email:
        raise ValueError("A valid email address is required.")
    if not clean_name:
        raise ValueError("Full name is required.")

    validate_password_policy(password)

    with session.begin():
        if user_repo.any_admin_exists(session):
            raise RuntimeError(
                "An Admin account already exists. Create additional users via POST /api/v1/users."
            )
        if user_repo.get_by_email_ci(session, clean_email) is not None:
            raise ValueError(f"A user with email '{clean_email}' already exists.")

        pw_hash = hash_password(password)
        admin = user_repo.create_user(
            session,
            email=clean_email,
            password_hash=pw_hash,
            full_name=clean_name,
            role="admin",
            is_active=True,
        )
        audit_repo.create_audit_log(
            session,
            action="first_admin_created",
            entity_type="user",
            user_id=admin.id,
            entity_id=admin.id,
            details={"role": "admin"},
            ip_address=None,
            attempted_email=None,
        )

    return admin


def main() -> None:
    parser = argparse.ArgumentParser(
        description="One-time script to create the first CreditPulse Admin (password entered at run time)."
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="Optional SQLAlchemy database URL override (defaults to DATABASE_URL from .env).",
    )
    args = parser.parse_args()

    email = input("Admin email: ").strip()
    full_name = input("Admin full name (fictional): ").strip()
    pw1 = getpass.getpass(f"Admin password (min {MIN_PASSWORD_LENGTH} chars): ")
    pw2 = getpass.getpass("Confirm admin password: ")

    if pw1 != pw2:
        print("Error: Passwords do not match.", file=sys.stderr)
        sys.exit(1)

    engine = create_db_engine(args.database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            admin = create_first_admin(session, email=email, full_name=full_name, password=pw1)
            print(f"Created first Admin: id={admin.id}, email={admin.email}, role={admin.role}")
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
