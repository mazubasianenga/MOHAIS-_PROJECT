"""Stage 3 checks: the three searches, PDF upload, permissions, and the batch scoring rule.
Run with:  python -m unittest discover -s tests -v"""
import io
import shutil
import unittest
from pathlib import Path
from unittest import mock
from PIL import Image, ImageDraw
from app.search import parse_natural
from scripts.batch_process import classify
from test_app import Base, png_bytes


def fake(text, confidence=0.97):
    words = [{"text": w, "confidence": confidence} for w in text.split()]
    return {"text": text, "words": words, "mean_confidence": confidence}


DOCS = {
    "jane": "Name: Jane Banda\nNRC No: 123456/78/1\nDate of Birth: 12/03/1980\nPlace: Ndola",
    "john": "Name: John Mwansa\nNRC No: 654321/10/1\nDate of Birth: 05/07/1975\nPlace: Kitwe",
    "mary": "Name: Mary Banda\nNRC No: 111111/22/1\nDate of Birth: 01/01/1981\nPlace: Kitwe",
}


class SearchBase(Base):
    def setUp(self):
        super().setUp()
        self.officer, _ = self.login("officer1")
        for text in DOCS.values():                                    # documents 1, 2 and 3
            with mock.patch("app.ocr.extract", return_value=fake(text)):
                self.upload(self.officer, png_bytes())

        # These fixtures represent records already confirmed by a human.
        with self.app.app_context():
            from app.model import get_db
            db = get_db()
            db.execute(
                "UPDATE documents SET status = 'confirmed' "
                "WHERE status = 'awaiting_confirmation'"
            )
            db.commit()

    def get(self, query, client=None):
        return (client or self.officer).get(f"/search?{query}").get_data(as_text=True)


class KeywordSearch(SearchBase):
    def test_finds_by_a_word_in_the_text(self):
        page = self.get("mode=keyword&q=Mwansa")
        self.assertIn("1 record(s) found", page)
        self.assertIn("<mark>Mwansa</mark>", page)

    def test_word_start_matches_and_ignores_capital_letters(self):
        self.assertIn("1 record(s) found", self.get("mode=keyword&q=mwan"))

    def test_two_words_must_both_match(self):
        self.assertIn("1 record(s) found", self.get("mode=keyword&q=Banda+Ndola"))

    def test_nrc_number_lookup_is_exact(self):
        self.assertIn("1 record(s) found", self.get("mode=keyword&q=654321/10/1"))
        self.assertIn("0 record(s) found", self.get("mode=keyword&q=654321/10/9"))

    def test_nothing_found_gives_a_clear_message(self):
        self.assertIn("No records matched", self.get("mode=keyword&q=Zzzz"))

    def test_special_characters_cannot_break_the_search(self):
        for bad in ['"', "*", "AND OR", "a) OR (b", "'; DROP TABLE documents;--", "NEAR(", "%"]:
            self.assertEqual(self.officer.get("/search", query_string={"mode": "keyword", "q": bad}).status_code, 200, bad)


class TopicSearch(SearchBase):
    def test_filter_by_place(self):
        self.assertIn("2 record(s) found", self.get("mode=topic&birth_place=Kitwe&go=1"))

    def test_filter_by_year(self):
        self.assertIn("1 record(s) found", self.get("mode=topic&birth_year=1975&go=1"))

    def test_place_and_year_together(self):
        self.assertIn("1 record(s) found", self.get("mode=topic&birth_place=Kitwe&birth_year=1981&go=1"))

    def test_nothing_chosen_lists_everything(self):
        self.assertIn("3 record(s) found", self.get("mode=topic&go=1"))

    def test_bad_year_is_refused_politely(self):
        self.assertIn("Both year fields must contain four digits", self.get("mode=topic&birth_year=19x0&go=1"))

    def test_place_list_comes_from_the_stored_data(self):
        page = self.get("mode=topic")
        self.assertIn("Ndola", page)
        self.assertIn("Kitwe", page)


class NaturalLanguage(SearchBase):
    def test_example_sentence(self):
        page = self.get(
            "mode=natural&q=records+for+a+Banda+born+in+Ndola+around+1980"
        )
        self.assertIn("1 record(s) found", page)
        self.assertIn("place of birth: Ndola", page)
        self.assertIn("years of birth: 1978 to 1982", page)

    def test_shows_what_it_understood(self):
        page = self.get("mode=natural&q=find+Mwansa+born+in+Kitwe")
        self.assertIn("words: Mwansa", page)

    def test_parser_pulls_out_the_parts(self):
        p = parse_natural(
            "Show me Mary Banda born in Kitwe in 1981 NRC 111111/22/1",
            ["Kitwe", "Ndola"],
            [],
            r"\d{6}/\d{2}/\d",
        )
        self.assertEqual(p["nrc"], "111111/22/1")
        self.assertEqual(p["birth_place"], "Kitwe")
        self.assertEqual(p["birth_years"], [1981])
        self.assertEqual(p["words"], ["Mary", "Banda"])

    def test_around_widens_the_year(self):
        p = parse_natural(
            "born around 1980",
            [],
            [],
            r"\d{6}/\d{2}/\d",
        )
        self.assertEqual(
            p["birth_years"],
            [1978, 1979, 1980, 1981, 1982],
        )


class PermissionsAndAudit(SearchBase):
    def test_reviewer_can_search(self):
        reviewer, _ = self.login("reviewer1")
        self.assertEqual(reviewer.get("/search?mode=keyword&q=Banda").status_code, 200)

    def test_auditor_cannot_search(self):
        auditor, _ = self.login("auditor1")
        self.assertEqual(auditor.get("/search").status_code, 403)
        self.assertIn("access_denied", self.audit_actions())

    def test_login_is_needed(self):
        self.assertEqual(self.app.test_client().get("/search").status_code, 302)

    def test_every_search_is_in_the_audit_log(self):
        self.get("mode=keyword&q=Banda")
        self.assertIn("search", self.audit_actions())

    def test_fields_are_saved_exactly_as_read(self):
        with self.app.app_context():
            from app.model import get_db
            rows = {r["field_name"]: r["value"] for r in
                    get_db().execute("SELECT field_name, value FROM document_fields WHERE document_id = 2")}
        self.assertEqual(rows, {"full_name": "John Mwansa", "nrc_number": "654321/10/1",
                                "date": "05/07/1975", "place": "Kitwe"})


class SafeDisplay(Base):
    def test_html_in_a_document_is_shown_as_text_not_run(self):
        officer, _ = self.login("officer1")
        with mock.patch("app.ocr.extract", return_value=fake("Name: <script>alert(1)</script> Banda")):
            self.upload(officer, png_bytes())

        with self.app.app_context():
            from app.model import get_db
            db = get_db()
            db.execute(
                "UPDATE documents SET status = 'confirmed' WHERE id = 1"
            )
            db.commit()

        page = officer.get("/search?mode=keyword&q=Banda").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)


def pdf_bytes(pages=1, text="HELLO WORLD"):
    """Make a small PDF from drawn text using Pillow only."""
    images = []
    for _ in range(pages):
        small = Image.new("RGB", (100, 30), "white")
        ImageDraw.Draw(small).text((5, 8), text, fill="black")
        images.append(small.resize((400, 120), Image.NEAREST))
    buf = io.BytesIO()
    images[0].save(buf, "PDF", save_all=True, append_images=images[1:])
    return buf.getvalue()


try:
    import pypdfium2
except ImportError:
    pypdfium2 = None
HAS_TESSERACT = bool(shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists())


@unittest.skipUnless(pypdfium2, "pypdfium2 is not installed (pip install pypdfium2)")
class PdfUpload(Base):
    def test_fake_pdf_is_rejected(self):
        officer, _ = self.login("officer1")
        self.assertEqual(self.upload(officer, b"%PDF-1.4 this is not really a pdf", name="x.pdf").status_code, 415)

    def test_real_pdf_is_accepted_and_original_is_kept_byte_for_byte(self):
        officer, _ = self.login("officer1")
        data = pdf_bytes()
        with mock.patch("app.ocr.extract", return_value=fake("Name: Jane Banda")):
            resp = self.upload(officer, data, name="scan.pdf")
        self.assertEqual(resp.status_code, 303)
        original = officer.get("/documents/1/original")
        self.assertEqual(original.get_data(), data)
        self.assertEqual(original.mimetype, "application/pdf")

    @unittest.skipUnless(HAS_TESSERACT, "Tesseract not installed")
    def test_real_ocr_reads_a_pdf(self):
        from app import ocr
        path = Path(self.tmp) / "known.pdf"
        path.write_bytes(pdf_bytes(pages=2))
        with self.app.app_context():
            result = ocr.extract(path)
        self.assertEqual(result["text"].upper().count("HELLO"), 2)       # one per page

    @unittest.skipUnless(HAS_TESSERACT, "Tesseract not installed")
    def test_pdf_with_too_many_pages_is_recorded_as_failed(self):
        officer, _ = self.login("officer1")
        self.app.config["MAX_PDF_PAGES"] = 1
        self.upload(officer, pdf_bytes(pages=2), name="long.pdf")
        self.assertIn("ocr_failed", self.audit_actions())


class BatchScoring(unittest.TestCase):
    def test_four_outcomes(self):
        self.assertEqual(classify("Ndola", "Ndola", 0), "correct")
        self.assertEqual(classify("Ndola", "Ndola", 1), "correct_flagged")
        self.assertEqual(classify("NdoLa", "Ndola", 1), "wrong_flagged")
        self.assertEqual(classify("NdoLa", "Ndola", 0), "wrong_missed")      # the dangerous one

    def test_capital_letters_count_as_differences_but_extra_spaces_do_not(self):
        self.assertEqual(classify("Jane  Banda", "Jane Banda", 0), "correct")
        self.assertEqual(classify("JANE BANDA", "Jane Banda", 0), "wrong_missed")


if __name__ == "__main__":
    unittest.main()