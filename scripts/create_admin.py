"""Create or promote an administrator using an interactive password prompt."""
import argparse
import getpass

from security.jwt import hash_password
from database.session import get_session_factory
from entities.user import User
from sqlalchemy import select


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Admin password (minimum 10 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if len(password) < 10 or password != confirm:
        parser.error("Passwords must match and contain at least 10 characters")
    db = get_session_factory()()
    try:
        user = db.scalar(select(User).where(User.username == args.username))
        if user is None:
            user = User(username=args.username, role="ADMIN", password_hash=hash_password(password))
            db.add(user)
        else:
            user.password_hash = hash_password(password)
            user.role = "ADMIN"
            user.is_active = True
        db.commit()
        print(f"Administrator '{args.username}' is ready.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
