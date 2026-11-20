"""Automatic checks for Clinic 1. Run with:  python -m unittest discover -s tests -v"""
import io
import re
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from PIL import Image, ImageDraw
from app import create_app
from app.model import create_user, get_db

PASSWORD = "a-long-test-password"


def png_bytes(text=None):
    img = Image.new("RGB", (400, 120), "white")
    if text:
        small = Image.new("RGB", (100, 30), "white")
        ImageDraw.Draw(small).text((5, 8), text, fill="black")
        img = small.resize((400, 120), Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = create_app({"TESTING": True, "DATABASE": f"{self.tmp}/t.db", "UPLOAD_DIR": f"{self.tmp}/up"})
        with self.app.app_context():
            for name, role in [("officer1", "officer"), ("reviewer1", "reviewer"), ("auditor1", "auditor")]:
                create_user(get_db(), name, PASSWORD, role)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def token(self, client, url="/login"):
        html = client.get(url).get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def login(self, user, password=PASSWORD):
        client = self.app.test_client()
        resp = client.post("/login", data={"username": user, "password": password, "csrf_token": self.token(client)})
        return client, resp

    def upload(self, client, data, source="fictional", name="scan.png"):
        return client.post("/documents/upload", content_type="multipart/form-data", data={
            "csrf_token": self.token(client, "/documents"), "source": source, "scan": (io.BytesIO(data), name)})

    def audit_actions(self):
        with self.app.app_context():
            return [r["action"] for r in get_db().execute("SELECT action FROM audit_log")]


class LoginAndRoles(Base):
    def test_documents_page_needs_login(self):
        resp = self.app.test_client().get("/documents")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_wrong_password_rejected_and_audited(self):
        _, resp = self.login("officer1", "wrong-password-123")
        self.assertEqual(resp.status_code, 401)
        self.assertIn("login_failed", self.audit_actions())

    def test_post_without_csrf_token_blocked(self):
        resp = self.app.test_client().post("/login", data={"username": "officer1", "password": PASSWORD})
        self.assertEqual(resp.status_code, 400)

    def test_reviewer_cannot_upload(self):
        client, _ = self.login("reviewer1")
        self.assertEqual(self.upload(client, png_bytes()).status_code, 403)
        self.assertIn("access_denied", self.audit_actions())

    def test_only_auditor_sees_audit_log(self):
        officer, _ = self.login("officer1")
        self.assertEqual(officer.get("/audit").status_code, 403)
        auditor, _ = self.login("auditor1")
        self.assertEqual(auditor.get("/audit").status_code, 200)


class Uploads(Base):
    def test_rejects_non_image_and_fake_image(self):
        client, _ = self.login("officer1")
        self.assertEqual(self.upload(client, b"MZ this is a program", name="x.png").status_code, 415)
        self.assertEqual(self.upload(client, b"\x89PNG\r\n\x1a\n" + b"garbage").status_code, 415)

    def test_pilot_source_blocked_until_approved(self):
        client, _ = self.login("officer1")
        self.assertEqual(self.upload(client, png_bytes(), source="pilot").status_code, 403)
        self.app.config["PILOT_DATA_APPROVED"] = True
        with mock.patch("app.ocr.extract", return_value={"text": "x", "words": [{"text": "x", "confidence": 0.99}], "mean_confidence": 0.99}):
            self.assertEqual(self.upload(client, png_bytes(), source="pilot").status_code, 303)

    def test_full_flow_flags_uncertain_words_without_changing_them(self):
        fake = {"text": "Jane Banda 1O/02", "mean_confidence": 0.8,
                "words": [{"text": "Jane", "confidence": 0.97}, {"text": "Banda", "confidence": 0.96}, {"text": "1O/02", "confidence": 0.41}]}
        original = png_bytes()
        officer, _ = self.login("officer1")
        with mock.patch("app.ocr.extract", return_value=fake):
            resp = self.upload(officer, original)
        self.assertEqual(resp.status_code, 303)
        page = officer.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn("needs_review", page)
        self.assertIn("1O/02", page)                       # kept exactly as OCR read it
        self.assertEqual(officer.get("/documents/1/original").get_data(), original)   # byte-for-byte original
        auditor, _ = self.login("auditor1")
        log = auditor.get("/audit").get_data(as_text=True)
        for action in ("upload", "ocr_complete", "view_document", "view_original", "login"):
            self.assertIn(action, log)

    def test_ocr_failure_is_recorded_not_crashing(self):
        from app.ocr import OcrError
        officer, _ = self.login("officer1")
        with mock.patch("app.ocr.extract", side_effect=OcrError("OCR failed: test")):
            self.assertEqual(self.upload(officer, png_bytes()).status_code, 303)
        self.assertIn("ocr_failed", self.audit_actions())

    def test_auditor_cannot_open_original(self):
        officer, _ = self.login("officer1")
        with mock.patch("app.ocr.extract", return_value={"text": "", "words": [], "mean_confidence": None}):
            self.upload(officer, png_bytes())
        auditor, _ = self.login("auditor1")
        self.assertEqual(auditor.get("/documents/1/original").status_code, 403)


class AuditLogIsAppendOnly(Base):
    def test_cannot_edit_or_delete(self):
        self.login("officer1")
        with self.app.app_context():
            db = get_db()
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE audit_log SET action = 'x'")
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM audit_log")


@unittest.skipUnless(shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists(), "Tesseract not installed")
class RealOcr(Base):
    def test_tesseract_reads_known_text(self):
        from app import ocr
        path = Path(self.tmp) / "known.png"
        path.write_bytes(png_bytes("HELLO WORLD"))
        with self.app.app_context():
            result = ocr.extract(path)
        self.assertIn("HELLO", result["text"].upper())


if __name__ == "__main__":
    unittest.main()
