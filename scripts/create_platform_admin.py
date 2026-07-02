#!/usr/bin/env python3
"""Bootstrap the first platform_admin user.

Run once from apps/api/ after migrations:

    python ../../scripts/create_platform_admin.py

Uses the DATABASE_URL environment variable (same as the API).
Reads .env automatically via pydantic-settings if present.
"""

from __future__ import annotations

import getpass
import sys

# Make sure app is importable when run from apps/api/
sys.path.insert(0, ".")


def main() -> None:
    from app.core.config import settings
    from app.core.security import hash_platform_password
    from app.db.session import engine
    from app.models.identity import PlatformUser
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    print("=== Konnexa — Create Platform Admin ===\n")

    email = input("Email: ").strip()
    if not email:
        print("Email cannot be empty.")
        sys.exit(1)

    full_name = input("Full name: ").strip()
    if not full_name:
        print("Name cannot be empty.")
        sys.exit(1)

    password = getpass.getpass("Password (min 10 chars): ")
    if len(password) < 10:
        print("Password must be at least 10 characters.")
        sys.exit(1)

    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.")
        sys.exit(1)

    with Session(engine) as db:
        existing = db.scalar(select(PlatformUser).where(PlatformUser.email == email))
        if existing:
            print(f"\n[!] A platform user with email '{email}' already exists (role: {existing.platform_role}).")
            sys.exit(1)

        user = PlatformUser(
            email=email,
            full_name=full_name,
            password_hash=hash_platform_password(password),
            platform_role="platform_admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    print(f"\n[✓] Platform admin created: {email} (id: {user.id})")
    print("    Login at /platform-admin/login")


if __name__ == "__main__":
    main()
