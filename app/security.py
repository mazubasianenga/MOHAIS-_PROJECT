"""General web safety: CSRF protection and safe response headers."""
import secrets
from flask import abort, request, session


def csrf_token():
    """A random secret stored in the user's session. Every form must send it back."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def check_csrf():
    """Block form posts that did not come from our own pages (CSRF attack)."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("csrf_token", "").encode()
        expected = session.get("csrf_token", "").encode()
        if not sent or not secrets.compare_digest(sent, expected):
            abort(400, "Invalid or missing form token")


def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"      # browser must trust our file types
    response.headers["X-Frame-Options"] = "DENY"                # our pages cannot be framed
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"              # do not keep sensitive pages in the cache
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'"
    return response


def init_app(app):
    app.before_request(check_csrf)
    app.after_request(add_security_headers)
    app.jinja_env.globals["csrf_token"] = csrf_token
