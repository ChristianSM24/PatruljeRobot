"""Opret, fjern og vis dashboard-brugere. Køres på VM'en:

  docker compose exec dashboard python manage_users.py add alice --role operator
  docker compose exec dashboard python manage_users.py add bob --role viewer
  docker compose exec dashboard python manage_users.py list
  docker compose exec dashboard python manage_users.py remove bob

Password tastes ind skjult (getpass) og kommer aldrig i shell-historikken.
"""
import argparse
import getpass
import os
import sys

import users

PATH = os.environ.get("USERS_FILE", "/data/users.json")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    a = sub.add_parser("add")
    a.add_argument("username")
    a.add_argument("--role", choices=users.ROLES, default="viewer")
    r = sub.add_parser("remove")
    r.add_argument("username")
    sub.add_parser("list")
    args = ap.parse_args()

    if args.action == "list":
        for name, u in sorted(users.load(PATH).items()):
            print(f"{name:20} {u['role']}")
    elif args.action == "remove":
        users.remove(PATH, args.username)
        print(f"fjernet {args.username}")
    else:
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Gentag: "):
            sys.exit("passwords er ikke ens")
        try:
            users.add(PATH, args.username, pw, args.role)
        except ValueError as e:
            sys.exit(str(e))
        print(f"oprettet {args.username} ({args.role})")


if __name__ == "__main__":
    main()
