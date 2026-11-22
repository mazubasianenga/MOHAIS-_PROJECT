"""Stage 1 checks: the new fields table exists and the settings are present.
Run with:  python -m unittest discover -s tests -v"""
import shutil
import sqlite3
import tempfile
import unittest
from app import create_app
from app.model import get_db


class Stage1(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = {"TESTING": True, "DATABASE": f"{self.tmp}/t.db", "UPLOAD_DIR": f"{self.tmp}/up"}
        self.app = create_app(self.config)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fields_table_has_the_expected_columns(self):
        with self.app.app_context():
            columns = [r["name"] for r in get_db().execute("PRAGMA table_info(document_fields)")]
        self.assertEqual(columns, ["id", "document_id", "field_name", "value",
                                   "original_value", "confidence",
                                   "needs_review", "review_reason"])

    def test_field_must_belong_to_a_real_document(self):
        with self.app.app_context():
            with self.assertRaises(sqlite3.IntegrityError):
                get_db().execute("INSERT INTO document_fields (document_id, field_name, value) VALUES (999, 'place', 'Ndola')")

    def test_starting_the_app_twice_on_the_same_database_is_safe(self):
        create_app(self.config)          # second start on the same database file must not crash
        with self.app.app_context():
            count = get_db().execute("SELECT COUNT(*) FROM document_fields").fetchone()[0]
        self.assertEqual(count, 0)

    def test_field_settings_exist(self):
        self.assertIn("nrc_number", self.app.config["FIELD_NAMES"])
        self.assertTrue(self.app.config["NRC_PATTERN"])


if __name__ == "__main__":
    unittest.main()