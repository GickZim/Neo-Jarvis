"""Local administration commands. There is deliberately no public sign-up endpoint.

    python -m app.cli create-owner --email you@example.com --name "Your Name"
    python -m app.cli create-workspace --owner you@example.com --slug neotech --name NeoTech --type technology
    python -m app.cli set-password --email you@example.com
"""

import argparse
import getpass
import re
import sys
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import create_database_engine, create_session_factory
from app.models import BusinessWorkspace, Role, User, UserSession, WorkspaceMembership
from app.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password
from app.services import audit

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


class CommandError(Exception):
    pass


def _check_password(password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise CommandError(
            f"Password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )


def _find_user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise CommandError("No user has that email.")
    return user


def _audit(db: Session, action: str, entity_type: str, entity_id, workspace_id=None) -> None:
    audit.record(
        db, actor_type="system", actor_id="cli", action=action, entity_type=entity_type,
        entity_id=str(entity_id), workspace_id=workspace_id,
    )


def create_owner(db: Session, email: str, name: str, password: str) -> User:
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s|]+@[^@\s|]+\.[^@\s|]+", email):
        raise CommandError("That email address is not valid.")
    if db.scalar(select(func.count()).select_from(User)):
        raise CommandError("An owner already exists.")
    _check_password(password)
    user = User(email=email, display_name=name.strip(), password_hash=hash_password(password))
    db.add(user)
    db.flush()
    _audit(db, "user.created", "user", user.id)
    db.commit()
    return user


def create_workspace(
    db: Session, owner_email: str, slug: str, name: str, business_type: str, timezone: str
) -> BusinessWorkspace:
    if not SLUG.fullmatch(slug):
        raise CommandError("Slug may only contain lower-case letters, numbers and hyphens.")
    user = _find_user(db, owner_email)
    if db.scalar(select(BusinessWorkspace).where(BusinessWorkspace.slug == slug)):
        raise CommandError("A workspace with that slug already exists.")
    role = db.scalar(select(Role).where(Role.name == "owner"))
    if role is None:
        raise CommandError("Roles are missing. Run: alembic upgrade head")
    workspace = BusinessWorkspace(
        name=name, slug=slug, business_type=business_type, timezone=timezone
    )
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role_id=role.id))
    _audit(db, "workspace.created", "workspace", workspace.id, workspace.id)
    _audit(db, "membership.granted", "user", user.id, workspace.id)
    db.commit()
    return workspace


def set_password(db: Session, email: str, password: str) -> None:
    user = _find_user(db, email)
    _check_password(password)
    user.password_hash = hash_password(password)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    _audit(db, "user.password_changed", "user", user.id)
    db.commit()


def _prompt_password() -> str:
    password = getpass.getpass("Password (hidden): ")
    if password != getpass.getpass("Repeat password: "):
        raise CommandError("Passwords do not match.")
    return password


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    owner = commands.add_parser("create-owner")
    owner.add_argument("--email", required=True)
    owner.add_argument("--name", required=True)

    workspace = commands.add_parser("create-workspace")
    workspace.add_argument("--owner", required=True)
    workspace.add_argument("--slug", required=True)
    workspace.add_argument("--name", required=True)
    workspace.add_argument("--type", required=True)
    workspace.add_argument("--timezone", default="Africa/Harare")

    password = commands.add_parser("set-password")
    password.add_argument("--email", required=True)

    args = parser.parse_args()
    engine = create_database_engine(Settings())
    try:
        with create_session_factory(engine)() as db:
            if args.command == "create-owner":
                create_owner(db, args.email, args.name, _prompt_password())
            elif args.command == "create-workspace":
                create_workspace(db, args.owner, args.slug, args.name, args.type, args.timezone)
            else:
                set_password(db, args.email, _prompt_password())
    except CommandError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
