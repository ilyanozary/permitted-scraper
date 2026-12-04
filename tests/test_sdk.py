import os
from pathlib import Path
import unittest

from permitted_scraper import InputError, LiveError, Result, Schema, Scraper

ROOT = Path(__file__).resolve().parents[1]


class SdkTest(unittest.TestCase):
    def test_from_file_and_export(self):
        schema = Schema.from_file(ROOT / "examples/catalog.schema.json")
        result = Scraper(schema, chromium=os.environ.get("SCRAPER_CHROMIUM")).from_html(
            ROOT / "examples/catalog.html"
        )
        self.assertEqual(len(result.records), 2)
        self.assertIn("دفتر", result.to_jsonl())
        self.assertEqual(result.to_csv().splitlines()[0], "name,price,path")
        self.assertIsNone(result.records[1]["price"])

    def test_mapping_validation_and_input_guard(self):
        schema = Schema.from_dict({"rows": ".row", "fields": {"text": "span"}})
        with self.assertRaises(InputError):
            Schema.from_dict({"rows": "", "fields": {"text": "span"}})
        with self.assertRaises(InputError):
            Scraper(schema, limit=0)
        with self.assertRaises(LiveError):
            Scraper(schema).from_url("https://example.invalid", allowed_origin="https://other.invalid")

    def test_export_preserves_original_json_and_escapes_csv(self):
        result = Result([{"id": "=1+2", "description": None}], ("id", "description"))
        self.assertEqual(result.to_csv(), "id,description\n'=1+2,\n")
        self.assertIn('"=1+2"', result.to_jsonl())
