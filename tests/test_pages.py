"""Page checks: the menu, the upload form and the document page match what the backend does.
Run with:  python -m unittest discover -s tests -v"""
import re
from unittest import mock
from test_app import Base, png_bytes


def fake(text, confidence=0.97):
    return {"text": text, "mean_confidence": confidence,
            "words": [{"text": w, "confidence": confidence} for w in text.split()]}


class Menu(Base):
    def test_officer_sees_documents_and_search_but_not_audit(self):
        page = self.login("officer1")[0].get("/documents").get_data(as_text=True)
        self.assertIn('href="/search"', page)
        self.assertNotIn('href="/audit"', page)

    def test_reviewer_sees_search_but_no_upload_form(self):
        page = self.login("reviewer1")[0].get("/documents").get_data(as_text=True)
        self.assertIn('href="/search"', page)
        self.assertNotIn('id="upload-form"', page)

    def test_auditor_sees_only_the_audit_log(self):
        page = self.login("auditor1")[0].get("/audit").get_data(as_text=True)
        self.assertIn('href="/audit"', page)
        self.assertNotIn('href="/search"', page)
        self.assertNotIn('href="/documents"', page)


class UploadForm(Base):
    def test_file_picker_allows_pdf_and_has_a_form_token(self):
        page = self.login("officer1")[0].get("/documents").get_data(as_text=True)
        self.assertIn("application/pdf", page)
        self.assertIn('id="upload-form"', page)
        self.assertRegex(page, r'name="csrf_token" value="[0-9a-f]{32}"')


class DocumentPage(Base):
    def upload_text(self, text, data=None):
        officer, _ = self.login("officer1")
        with mock.patch("app.ocr.extract", return_value=fake(text)):
            self.upload(officer, data or png_bytes())
        return officer

    def test_fields_are_shown_and_a_doubtful_one_is_marked(self):
        officer = self.upload_text("Name: Jane Banda\nNRC No: 12345678/1\nDate of Birth: 12/03/1980\nPlace: Ndola")
        page = officer.get("/documents/1").get_data(as_text=True)
        self.assertIn("Fields found", page)
        self.assertIn("12345678/1", page)                              # shown exactly as read
        self.assertIn('<tr class="flag">', page)
        self.assertIn("format_mismatch", page)
        self.assertRegex(page, r"0 word\(s\) and 1 field\(s\) need verification")

    def test_a_clean_record_shows_no_verification_warning(self):
        officer = self.upload_text("Name: Jane Banda\nNRC No: 123456/78/1\nDate of Birth: 12/03/1980\nPlace: Ndola")
        page = officer.get("/documents/1").get_data(as_text=True)
        self.assertNotIn("need verification", page)
        self.assertNotIn('<tr class="flag">', page)