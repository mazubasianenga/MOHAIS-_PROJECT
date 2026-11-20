"""Stage 2 checks: field extraction and format flagging. These tests need no database and no Tesseract.
Run with:  python -m unittest discover -s tests -v"""
import unittest
from app.config import Config
from app.fields import extract_fields
from app.validation import check_field_format

CONFIG = {name: getattr(Config, name) for name in dir(Config) if name.isupper()}


def words_of(text, confidence=0.97, low=()):
    """Make a fake OCR word list. Words listed in 'low' get a low confidence."""
    return [{"text": w, "confidence": 0.40 if w in low else confidence} for w in text.split()]


CLEAN = "Name: Jane Banda\nNRC No: 123456/78/1\nDate of Birth: 12/03/1980\nPlace: Ndola"


def by_name(rows):
    return {r["field_name"]: r for r in rows}


class Extraction(unittest.TestCase):
    def test_clean_document_gives_four_correct_unflagged_fields(self):
        rows = by_name(extract_fields(CLEAN, words_of(CLEAN), CONFIG))
        self.assertEqual(rows["full_name"]["value"], "Jane Banda")
        self.assertEqual(rows["nrc_number"]["value"], "123456/78/1")
        self.assertEqual(rows["date"]["value"], "12/03/1980")
        self.assertEqual(rows["place"]["value"], "Ndola")
        self.assertEqual(sum(r["needs_review"] for r in rows.values()), 0)

    def test_labels_work_in_capital_letters_without_colons(self):
        text = "NAME JANE BANDA\nNRC 123456/78/1\nDATE 12/03/1980\nPLACE NDOLA"
        rows = by_name(extract_fields(text, words_of(text), CONFIG))
        self.assertEqual(rows["full_name"]["value"], "JANE BANDA")
        self.assertEqual(rows["place"]["value"], "NDOLA")

    def test_lost_slash_in_nrc_is_flagged_even_when_ocr_was_confident(self):
        text = CLEAN.replace("123456/78/1", "12345678/1")           # the medium-damage finding
        row = by_name(extract_fields(text, words_of(text, 0.99), CONFIG))["nrc_number"]
        self.assertEqual(row["value"], "12345678/1")                   # kept exactly as read
        self.assertEqual(row["needs_review"], 1)
        self.assertIn("format_mismatch", row["review_reason"])

    def test_capital_letter_inside_place_name_is_flagged_and_not_corrected(self):
        text = CLEAN.replace("Ndola", "NdoLa")
        row = by_name(extract_fields(text, words_of(text, 0.99), CONFIG))["place"]
        self.assertEqual(row["value"], "NdoLa")
        self.assertEqual(row["needs_review"], 1)

    def test_low_confidence_word_inside_a_field_flags_that_field(self):
        rows = by_name(extract_fields(CLEAN, words_of(CLEAN, low=("Banda",)), CONFIG))
        self.assertEqual(rows["full_name"]["needs_review"], 1)
        self.assertIn("Banda", rows["full_name"]["review_reason"])
        self.assertEqual(rows["place"]["needs_review"], 0)

    def test_missing_field_is_flagged_not_invented(self):
        text = "Name: Jane Banda"
        rows = by_name(extract_fields(text, words_of(text), CONFIG))
        self.assertEqual(rows["place"]["value"], "")
        self.assertEqual(rows["place"]["needs_review"], 1)

    def test_nrc_number_is_found_by_its_shape_when_the_label_is_missing(self):
        text = "Jane Banda\n123456/78/1\nNdola"
        rows = by_name(extract_fields(text, words_of(text), CONFIG))
        self.assertEqual(rows["nrc_number"]["value"], "123456/78/1")

    def test_empty_text_flags_every_field(self):
        rows = extract_fields("", [], CONFIG)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r["needs_review"] == 1 for r in rows))


class Formats(unittest.TestCase):
    def check(self, field, value):
        return check_field_format(field, value, CONFIG["NRC_PATTERN"], CONFIG["DATE_YEAR_RANGE"])

    def test_good_values_pass(self):
        for field, value in [("nrc_number", "123456/78/1"), ("date", "12/03/1980"), ("date", "12 March 1980"),
                             ("date", "1980"), ("full_name", "Jane Banda"), ("full_name", "Mary-Ann O'Neil"),
                             ("place", "Ndola"), ("place", "NDOLA")]:
            self.assertIsNone(self.check(field, value), f"{field}: {value}")

    def test_bad_values_are_flagged(self):
        for field, value in [("nrc_number", "123456/78"), ("nrc_number", "1234S6/78/1"), ("date", "12/O3/1980"),
                             ("date", "12/03/1850"), ("full_name", "Jane"), ("full_name", "J4ne Banda"),
                             ("place", "Ndo1a"), ("place", "")]:
            self.assertIsNotNone(self.check(field, value), f"{field}: {value}")


if __name__ == "__main__":
    unittest.main()