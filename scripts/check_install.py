"""Checks that every Clinic 2 file is in place and complete, and says exactly which one is wrong.
Run from the mohais-project folder, with venv active:   python -m scripts.check_install"""
import importlib
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FILES = [
    "run.py", "app/__init__.py", "app/config.py", "app/model.py", "app/security.py", "app/audit.py", "app/auth.py",
    "app/ocr.py", "app/validation.py", "app/fields.py", "app/documents.py", "app/search.py", "app/auditlog.py",
    "app/templates/base.html", "app/templates/_macros.html", "app/templates/login.html", "app/templates/documents.html",
    "app/templates/document.html", "app/templates/search.html", "app/templates/audit.html",
    "app/static/css/app.css", "app/static/js/app.js",
    "scripts/__init__.py", "scripts/batch_process.py",
    "tests/test_app.py", "tests/test_stage1.py", "tests/test_fields.py", "tests/test_search.py", "tests/test_pages.py",
]

# Each module must contain these names. If one is missing, that file is incomplete or in the wrong place.
NAMES = {
    "app.config": ["Config"],
    "app.model": ["SCHEMA", "get_db", "init_db", "create_user"],
    "app.validation": ["find_review_items", "check_field_format"],
    "app.fields": ["extract_fields"],
    "app.ocr": ["extract", "OcrError"],
    "app.documents": ["bp", "upload", "show", "original"],
    "app.search": ["bp", "page", "find_documents", "parse_natural"],
    "app.auth": ["PERMISSIONS", "permission_required"],
    "scripts.batch_process": ["classify", "main"],
}

SETTINGS = ["FIELD_NAMES", "NRC_PATTERN", "FIELD_LABELS", "DATE_YEAR_RANGE", "MAX_PDF_PAGES",
            "PDF_RENDER_SCALE", "SEARCH_MAX_RESULTS", "PILOT_DATA_APPROVED"]

TEXT_MUST_CONTAIN = {
    "app/static/js/app.js": ["application/pdf"],
    "app/static/css/app.css": ["--mark-bg", ".search-forms"],
    "app/templates/base.html": ["search.page", "site-nav"],
    "app/templates/documents.html": ["application/pdf", "upload-form"],
    "app/templates/document.html": ["Fields found"],
}

problems = 0


def report(ok, text, warning=False):
    global problems
    if not ok and not warning:
        problems += 1
    print(("  OK       " if ok else ("  WARNING  " if warning else "  PROBLEM  ")) + text)


def main():
    sys.path.insert(0, str(ROOT))
    print("1. Files exist")
    for name in FILES:
        report((ROOT / name).is_file(), name)

    print("2. Each file contains what it should")
    for module, names in NAMES.items():
        try:
            loaded = importlib.import_module(module)
        except Exception as exc:                                   # shows the real reason, e.g. a missing function
            report(False, f"{module} could not be loaded: {type(exc).__name__}: {exc}")
            continue
        missing = [n for n in names if not hasattr(loaded, n)]
        report(not missing, f"{module}" + (f" is missing: {', '.join(missing)}" if missing else ""))

    print("3. Settings and permissions")
    try:
        from app.config import Config
        missing = [s for s in SETTINGS if not hasattr(Config, s)]
        report(not missing, "config.py settings" + (f" missing: {', '.join(missing)}" if missing else ""))
        from app.auth import PERMISSIONS
        report("search" in PERMISSIONS["officer"] and "search" in PERMISSIONS["reviewer"]
               and "search" not in PERMISSIONS["auditor"], "search permission: officer and reviewer yes, auditor no")
    except Exception as exc:
        report(False, f"could not check settings: {type(exc).__name__}: {exc}")

    print("4. Front-end files contain the Clinic 2 changes")
    for name, needles in TEXT_MUST_CONTAIN.items():
        path = ROOT / name
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            lacking = [n for n in needles if n not in text]
            report(not lacking, name + (f" does not contain: {', '.join(lacking)}" if lacking else ""))

    print("5. The database is created with all tables")
    try:
        from app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            create_app({"DATABASE": f"{tmp}/t.db", "UPLOAD_DIR": f"{tmp}/up"})
            connection = sqlite3.connect(f"{tmp}/t.db")
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
            connection.close()
        needed = {"users", "documents", "ocr_results", "flagged_items", "audit_log", "document_fields", "search_index"}
        report(needed <= tables, "database tables" + (f" missing: {', '.join(sorted(needed - tables))}" if needed - tables else ""))
    except Exception as exc:
        report(False, f"the app could not start: {type(exc).__name__}: {exc}")

    print("6. Programs the system relies on")
    try:
        import pypdfium2                                           # noqa: F401
        report(True, "pypdfium2 (PDF reading)")
    except ImportError:
        report(False, "pypdfium2 is not installed. PDF upload will be refused. Fix: pip install pypdfium2", warning=True)
    import shutil
    from app.config import Config
    report(bool(shutil.which("tesseract") or Path(Config.TESSERACT_CMD).exists()), "Tesseract", warning=True)

    print()
    print("Everything is in place." if problems == 0 else f"{problems} problem(s) found. Fix the lines marked PROBLEM, then run this again.")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()