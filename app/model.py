"""The database: table definitions and the small helpers that open and use it.
We use SQLite (built into Python) so nothing extra needs installing."""

import sqlite3
from flask import current_app, g
from werkzeug.security import generate_password_hash


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'processing',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uploaded',
    ocr_engine TEXT NOT NULL DEFAULT 'paddleocr',
    error TEXT,
    mean_confidence REAL,
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confirmed_by INTEGER REFERENCES users(id),
    confirmed_at TEXT,
    batch_id INTEGER REFERENCES batches(id)
);

CREATE TABLE IF NOT EXISTS batch_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    original_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    document_id INTEGER REFERENCES documents(id),
    sha256 TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_batch_items_batch
ON batch_items(batch_id);

CREATE TABLE IF NOT EXISTS ocr_results (
    document_id INTEGER PRIMARY KEY REFERENCES documents(id),
    text TEXT NOT NULL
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
    user_id INTEGER,
    username TEXT,
    action TEXT NOT NULL,
    target TEXT,
    detail TEXT,
    ip TEXT
);

-- The audit log is append-only.
CREATE TRIGGER IF NOT EXISTS audit_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

-- Fields extracted from OCR text.
CREATE TABLE IF NOT EXISTS document_fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    field_name TEXT NOT NULL,
    value TEXT NOT NULL,
    original_value TEXT NOT NULL,
    confidence REAL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    review_reason TEXT
);

-- Permanent history of human corrections.
CREATE TABLE IF NOT EXISTS field_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    field_id INTEGER NOT NULL REFERENCES document_fields(id),
    field_name TEXT NOT NULL,
    old_value TEXT NOT NULL,
    new_value TEXT NOT NULL,
    reason TEXT NOT NULL,
    changed_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TRIGGER IF NOT EXISTS corrections_no_update
BEFORE UPDATE ON field_corrections
BEGIN
    SELECT RAISE(ABORT, 'field_corrections is append-only');
END;

CREATE TRIGGER IF NOT EXISTS corrections_no_delete
BEFORE DELETE ON field_corrections
BEGIN
    SELECT RAISE(ABORT, 'field_corrections is append-only');
END;

CREATE INDEX IF NOT EXISTS idx_fields_document
ON document_fields(document_id);

CREATE INDEX IF NOT EXISTS idx_fields_lookup
ON document_fields(field_name, value);

-- Full-text search index.
CREATE VIRTUAL TABLE IF NOT EXISTS search_index
USING fts5(content, document_id UNINDEXED);
"""


ROLES = ("officer", "reviewer", "auditor")


def get_db():
    """Open one database connection per request and reuse it."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")

    return g.db


def close_db(error=None):
    db = g.pop("db", None)

    if db is not None:
        db.close()


def init_db():
    """Create database tables and migrate older database versions."""
    db = get_db()

    # Create tables that do not already exist.
    db.executescript(SCHEMA)

    # Check whether the documents table already has the OCR engine column.
    columns = db.execute(
        "PRAGMA table_info(documents)"
    ).fetchall()

    column_names = [column["name"] for column in columns]

    # Existing databases get Tesseract as their historical engine.
    # New databases already have PaddleOCR as the default.
    if "ocr_engine" not in column_names:
        db.execute("""
            ALTER TABLE documents
            ADD COLUMN ocr_engine TEXT NOT NULL DEFAULT 'tesseract'
        """)

    # Add confirmation metadata to existing databases.
    if "confirmed_by" not in column_names:
        db.execute(
            "ALTER TABLE documents ADD COLUMN confirmed_by INTEGER REFERENCES users(id)"
        )

    if "batch_id" not in column_names:
        db.execute(
            "ALTER TABLE documents ADD COLUMN batch_id INTEGER REFERENCES batches(id)"
        )

    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_batch ON documents(batch_id)"
    )

    if "confirmed_at" not in column_names:
        db.execute(
            "ALTER TABLE documents ADD COLUMN confirmed_at TEXT"
        )

    # Preserve the original OCR value of existing extracted fields.
    field_columns = {
        column["name"]
        for column in db.execute("PRAGMA table_info(document_fields)")
    }

    if "original_value" not in field_columns:
        db.execute(
            "ALTER TABLE document_fields ADD COLUMN original_value TEXT"
        )

    db.execute("""
        UPDATE document_fields
        SET original_value = value
        WHERE original_value IS NULL
    """)

    db.commit()


def create_user(db, username, password, role):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")

    db.execute(
        """
        INSERT INTO users (username, password_hash, role)
        VALUES (?, ?, ?)
        """,
        (username, generate_password_hash(password), role)
    )

    db.commit()