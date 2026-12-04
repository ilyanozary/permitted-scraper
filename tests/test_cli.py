import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "examples/catalog.schema.json"
FIXTURE = ROOT / "examples/catalog.html"


class CliTest(unittest.TestCase):
    def run_cli(self, html, *args, schema=SCHEMA):
        cmd = [sys.executable, "-m", "permitted_scraper.cli", str(html), "--schema", str(schema)]
        if os.environ.get("SCRAPER_CHROMIUM"):
            cmd += ["--chromium", os.environ["SCRAPER_CHROMIUM"]]
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / "src"), os.environ.get("PYTHONPATH")])))
        return subprocess.run(cmd + list(args), cwd=ROOT, env=env, encoding="utf-8",
                              capture_output=True, timeout=30)

    def test_jsonl_text_attributes_and_missing_field(self):
        out = self.run_cli(FIXTURE)
        self.assertEqual(out.returncode, 0, out.stderr)
        records = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual(records, [{"name": "دفتر", "price": "25000", "path": "/p/notebook"},
                                   {"name": "مداد", "price": None, "path": "/p/pencil"}])

    def test_csv_formula_mitigation(self):
        with TemporaryDirectory() as work:
            page = Path(work) / "fixture.html"
            page.write_text('<article class="product"><h2>=1+2</h2></article>', encoding="utf-8")
            out = self.run_cli(page, "--format", "csv")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "name,price,path\n'=1+2,,\n")

    def test_url_without_allowlist_is_rejected(self):
        out = self.run_cli("https://example.invalid/catalog.html")
        self.assertEqual(out.returncode, 2)
        self.assertIn("requires --allow-origin", out.stderr)

    def test_row_limit(self):
        out = self.run_cli(FIXTURE, "--limit", "1")
        self.assertEqual(out.returncode, 2)
        self.assertEqual(out.stdout, "")
        self.assertIn("Found 2 rows; limit is 1", out.stderr)

    def test_inline_js_fixture_is_opt_in(self):
        with TemporaryDirectory() as work:
            page = Path(work) / "fixture.html"
            page.write_text("""<body><script>
             setTimeout(() => {
               document.body.insertAdjacentHTML('beforeend',
                 '<article class="product"><h2>Rendered</h2></article>');
             }, 200);
            </script></body>""", encoding="utf-8")
            spec = Path(work) / "spec.json"
            spec.write_text(json.dumps({"rows": ".product", "ready": ".product h2",
                                       "fields": {"name": "h2"}}))
            disabled = self.run_cli(page, "--timeout-ms", "650", schema=spec)
            enabled = self.run_cli(page, "--allow-inline-js", schema=spec)
        self.assertEqual(disabled.returncode, 2)
        self.assertEqual(enabled.returncode, 0, enabled.stderr)
        self.assertEqual(json.loads(enabled.stdout), {"name": "Rendered"})

    def test_fixture_cannot_fetch_remote_content(self):
        with TemporaryDirectory() as work:
            page = Path(work) / "fixture.html"
            page.write_text("""<body><script>
            (async () => {
              let result = 'unexpected success';
              try { await fetch('https://outside.invalid/catalog'); }
              catch { result = 'blocked'; }
              document.body.insertAdjacentHTML('beforeend',
                '<article class="product"><h2>' + result + '</h2></article>');
            })();
            </script></body>""", encoding="utf-8")
            out = self.run_cli(page, "--allow-inline-js")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["name"], "blocked")


if __name__ == "__main__":
    unittest.main()
