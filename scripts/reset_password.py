"""Reset a user's password. Usage:  python -m scripts.reset_password officer1
Run this on the server computer only. The change is written to the audit log."""
import getpass
import sys
from werkzeug.security import generate_password_hash
from app import create_app
from app.audit import record
from app.model import get_db

if len(sys.argv) != 2:
    sys.exit("Usage: python -m scripts.reset_password <username>")
username = sys.argv[1]
password = getpass.getpass("New password (12+ characters): ")
if len(password) < 12 or password != getpass.getpass("Repeat new password: "):
    sys.exit("Passwords must match and be at least 12 characters.")

with create_app().app_context():
    db = get_db()
    changed = db.execute("UPDATE users SET password_hash = ? WHERE username = ?",
                         (generate_password_hash(password), username)).rowcount
    if changed == 0:
        sys.exit(f"No user called '{username}'.")
    db.commit()
    record("password_reset", target=f"user:{username}", detail="reset from the command line", system=True)
print(f"Password updated for '{username}'.")