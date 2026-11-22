"""One function that writes a line in the audit log: who did what, when, from where."""
from flask import g, has_request_context, request
from .model import get_db


def record(action, target=None, detail=None, system=False, commit=True):
    user = None if system else getattr(g, "user", None)
    ip = request.remote_addr if has_request_context() else None
    db = get_db()
    db.execute(
        "INSERT INTO audit_log (user_id, username, action, target, detail, ip) VALUES (?, ?, ?, ?, ?, ?)",
        (user["id"] if user else None, user["username"] if user else ("system" if system else None),
         action, target, detail, ip))
    if commit:
        db.commit()
