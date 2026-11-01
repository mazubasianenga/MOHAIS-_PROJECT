"""The database: table definitions and the small helpers that open and use it.
We use SQLite (built into Python) so nothing extra needs installing."""
import sqlite3
from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,          -- we never store the real password
    role TEXT NOT NULL,                   -- officer, reviewer or auditor
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,                 -- fictional or pilot
    original_name TEXT NOT NULL,          -- the name the user's file had (display only)
    stored_name TEXT NOT NULL,            -- the safe random name we saved it under
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,                 -- fingerprint: proves the file was not changed
    status TEXT NOT NULL DEFAULT 'uploaded',   -- uploaded, processed, needs_review, failed
    error TEXT,
    mean_confidence REAL,
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ocr_results (
    document_id INTEGER PRIMARY KEY REFERENCES documents(id),
    text TEXT NOT NULL                    -- exactly what OCR read; never edited
);

CREATE TABLE IF NOT EXISTS flagged_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    text TEXT NOT NULL,
    confidence REAL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id INTEGER,                      -- empty when the system itself acted
    username TEXT,
    action TEXT NOT NULL,
    target TEXT,
    detail TEXT,
    ip TEXT
);

-- The audit log is append-only: the database itself refuses edits and deletions.
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;


-- Fields picked out of the OCR text (name, NRC number, date, place). One row per field.
CREATE TABLE IF NOT EXISTS document_fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    field_name TEXT NOT NULL,             -- full_name, nrc_number, date or place
    value TEXT NOT NULL,                  -- exactly as found in the OCR text; never corrected
    confidence REAL,                      -- how sure OCR was about these words (empty if unknown)
    needs_review INTEGER NOT NULL DEFAULT 0,   -- 1 = a person must check this field
    review_reason TEXT                    -- why it was flagged
);
CREATE INDEX IF NOT EXISTS idx_fields_document ON document_fields(document_id);
CREATE INDEX IF NOT EXISTS idx_fields_lookup ON document_fields(field_name, value);


-- The search index (SQLite full-text search). It lets us find words in thousands of documents quickly.
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(content, document_id UNINDEXED);
"""

ROLES = ("officer", "reviewer", "auditor")


def get_db():
    """Open one database connection per request and reuse it."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row            # lets us read columns by name
        g.db.execute("PRAGMA foreign_keys = ON")  # enforce links between tables
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()


def create_user(db, username, password, role):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
               (username, generate_password_hash(password), role))
    db.commit()
