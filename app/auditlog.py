"""The page that shows the audit log. Only the auditor role may open it."""
from flask import Blueprint, render_template
from .audit import record
from .auth import permission_required
from .model import get_db

bp = Blueprint("auditlog", __name__)


@bp.get("/audit")
@permission_required("view_audit")
def show():
    rows = get_db().execute(
        "SELECT ts, username, action, target, detail, ip FROM audit_log ORDER BY id DESC LIMIT 200").fetchall()
    record("view_audit")
    return render_template("audit.html", rows=rows)