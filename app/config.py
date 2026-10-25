"""All settings live here, in one place, so nothing is hidden inside other files."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # the mohais-project folder
INSTANCE_DIR = BASE_DIR / "instance"                   # private data: database and scans


class Config:
    # Signs the login cookie. Set MOHAIS_SECRET_KEY on a real server. This default is for the laptop demo only.
    SECRET_KEY = os.environ.get("MOHAIS_SECRET_KEY", "dev-only-change-me")

    DATABASE = str(INSTANCE_DIR / "mohais.db")
    UPLOAD_DIR = str(INSTANCE_DIR / "uploads")         # NOT inside a public folder
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024              # refuse uploads bigger than 10 MB

    # Where Tesseract is installed. Can be overridden with the TESSERACT_CMD environment variable.
    TESSERACT_CMD = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

    # Words that Tesseract is less than 80% sure about are flagged for a person to check.
    CONFIDENCE_THRESHOLD = 0.80

    # Approved pilot data stays blocked until this is set to True after official approval.
    PILOT_DATA_APPROVED = False

    # Login cookie safety
    SESSION_COOKIE_HTTPONLY = True                     # JavaScript cannot read the cookie
    SESSION_COOKIE_SAMESITE = "Lax"                    # not sent from other websites' forms
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30) # automatic logout after 30 minutes
