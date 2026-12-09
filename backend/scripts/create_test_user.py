"""Create a CARA test login (no e-mail verification): the account is created already confirmed in Supabase Auth.

Run from the repository root (reads SUPABASE_URL and SUPABASE_SECRET_KEY from backend/.env):
    python backend/scripts/create_test_user.py testdriver
The password is asked for without echoing it; or pass --password for scripted use.
Login IDs map to <id>@cara.test (a reserved domain: no mail can ever be delivered there).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth import AuthError, SupabaseAuth  # noqa: E402
from app.storage import load_env_file  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("login_id")
    ap.add_argument("--password", help="at least 8 characters; asked for if omitted")
    a = ap.parse_args()
    password = a.password or getpass.getpass("Password (min 8 characters): ")
    if len(password) < 8:
        print("Password must be at least 8 characters.")
        return 2
    load_env_file()
    auth = SupabaseAuth(os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY"))
    try:
        user = auth.create_user(a.login_id, password)
    except AuthError as e:
        print(f"Failed: {e}")
        return 1
    print(f"Created login ID '{a.login_id.strip().lower()}' (user id {user['id']}). Sign in at /login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
