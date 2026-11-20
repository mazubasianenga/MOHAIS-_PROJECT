"""Login, logout, and the rules about which role may do what."""
import functools
from flask import Blueprint, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from .audit import record
from .model import get_db

bp = Blueprint("auth", __name__)

# What each role is allowed to do. Anything not listed is forbidden.
PERMISSIONS = {
    "officer":  {"upload", "view_documents", "view_original", "search"},
    "reviewer": {"view_documents", "view_original", "search"},
    "auditor":  {"view_audit"},
}
# Used when the username does not exist, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


@bp.before_app_request
def load_user():
    """Before every request: find out who is logged in (if anyone)."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        row = get_db().execute("SELECT id, username, role, active FROM users WHERE id = ?", (user_id,)).fetchone()
        if row and row["active"]:
            g.user = row
        else:
            session.clear()


@bp.app_context_processor
def template_helpers():
    """Lets HTML pages ask: can() the current user do this?"""
    def can(permission):
        return g.user is not None and permission in PERMISSIONS.get(g.user["role"], set())
    return {"can": can, "current_user": g.user}


def permission_required(permission):
    """Put this above a page to protect it. Not logged in -> login page. Wrong role -> 403 and an audit entry."""
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login"))
            if permission not in PERMISSIONS.get(g.user["role"], set()):
                record("access_denied", detail=f"needs permission: {permission}")
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


@bp.get("/")
def index():
    return redirect(url_for("documents.list_documents" if g.user else "auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:100]
        password = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        usable = bool(row and row["active"])
        stored_hash = row["password_hash"] if usable else _DUMMY_HASH
        if check_password_hash(stored_hash, password) and usable:
            session.clear()                      # start a fresh session (prevents session fixation)
            session["user_id"] = row["id"]
            session.permanent = True
            g.user = row
            record("login")
            return redirect(url_for("documents.list_documents"))
        record("login_failed", detail=f"username tried: {username}")
        return render_template("login.html", error="Wrong username or password."), 401
    return render_template("login.html")


@bp.post("/logout")
def logout():
    if g.user:
        record("logout")
    session.clear()
    return redirect(url_for("auth.login"))
