"""All settings live here, in one place, so nothing is hidden inside other files."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # the mohais-project folder
INSTANCE_DIR = BASE_DIR / "instance"                   # private data: database and scans


class Config:
    # Signs the login cookie. Set MOHAIS_SECRET_KEY on a real server. This default is for the laptop demo only.
    SECRET_KEY = os.environ.get("MOHAIS_SECRET_KEY", "dev-only-change-me")


    TEMPLATE_DIR = str(BASE_DIR / "template_references")
    DATABASE = str(INSTANCE_DIR / "mohais.db")
    UPLOAD_DIR = str(INSTANCE_DIR / "uploads")         # NOT inside a public folder
    # Upload limits
    MAX_UPLOAD_FILE_BYTES = 10 * 1024 * 1024
    MAX_BATCH_FILES = 50
    MAX_BATCH_FILE_BYTES = 10 * 1024 * 1024
    MAX_BATCH_TOTAL_BYTES = 100 * 1024 * 1024
    MAX_CONTENT_LENGTH = 110 * 1024 * 1024

    # Where Tesseract is installed. Can be overridden with the TESSERACT_CMD environment variable.
    TESSERACT_CMD = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

    # Words that Tesseract is less than 80% sure about are flagged for a person to check.
    CONFIDENCE_THRESHOLD = 0.80

        # The fields we pick out of the OCR text and store, so they can be searched.
    FIELD_NAMES = ("full_name", "nrc_number", "date", "place")

    # The shape of an NRC number: six digits / two digits / one digit, for example 123456/78/1.
    # NOT yet confirmed against real data. If the real shape differs, change only this line.
    NRC_PATTERN = r"\d{6}/\d{2}/\d"
        # How a field is found in the OCR text: by a label at the start of a line, for example "Name: Jane Banda".
    # If your documents use other words, change them here. Nothing else needs to change.
    FIELD_LABELS = {
        "full_name":  ("full name", "name"),
        "nrc_number": ("nrc number", "nrc no", "nrc"),
        "date":       ("date of birth", "date"),
        "place":      ("place of birth", "place"),
    }
    DATE_YEAR_RANGE = (1900, 2026)      # a year outside this range is flagged for checking

    MAX_PDF_PAGES = 20                  # refuse PDFs with more pages than this
    PDF_RENDER_SCALE = 3                # how large a PDF page is drawn before OCR (3 is about 216 dpi)
    SEARCH_MAX_RESULTS = 50             # most results shown on one search page

    # Approved pilot data stays blocked until this is set to True after official approval.
    PILOT_DATA_APPROVED = False

    # Login cookie safety
    SESSION_COOKIE_HTTPONLY = True                     # JavaScript cannot read the cookie
    SESSION_COOKIE_SAMESITE = "Lax"                    # not sent from other websites' forms
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30) # automatic logout after 30 minutes
