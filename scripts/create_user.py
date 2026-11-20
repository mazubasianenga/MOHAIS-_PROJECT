"""Create a user. Usage:  python -m scripts.create_user officer1 officer
Roles: officer, reviewer, auditor. The password is typed privately and must be 12+ characters."""
import getpass
import sys
from app import create_app
from app.model import ROLES, create_user, get_db

if len(sys.argv) != 3 or sys.argv[2] not in ROLES:
    sys.exit(f"Usage: python -m scripts.create_user <username> <{'|'.join(ROLES)}>")
password = getpass.getpass("Password (12+ characters): ")
if len(password) < 12 or password != getpass.getpass("Repeat password: "):
    sys.exit("Passwords must match and be at least 12 characters.")
with create_app().app_context():
    create_user(get_db(), sys.argv[1], password, sys.argv[2])
print(f"Created {sys.argv[2]} '{sys.argv[1]}'")