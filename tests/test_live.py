import importlib.util
import json
from http.server import ThreadingHTTPServer
import threading
import unittest

import test_cli

ROOT = test_cli.ROOT

sp = importlib.util.spec_from_file_location("demo", ROOT / "examples" / "demo_server.py")
demo = importlib.util.module_from_spec(sp)
sp.loader.exec_module(demo)


class LiveTest(unittest.TestCase):
    run_cli = test_cli.CliTest.run_cli

    @classmethod
    def setUpClass(cls):
        class Handler(demo.DemoHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.server.hits.append((self.path, self.headers.get("User-Agent")))
                super().do_GET()

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.hits = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = "http://127.0.0.1:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.server.hits.clear()

    def case(self, path, *args):
        return self.run_cli(self.origin + path, "--allow-origin", self.origin, "--allow-loopback",
                            "--delay-ms", "250", "--timeout-ms", "8000", *args,
                            schema=ROOT / "examples/live.schema.json")

    def test_javascript_catalog(self):
        r = self.case("/catalog")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([json.loads(line) for line in r.stdout.splitlines()], demo.DATA)
        hits = dict(self.server.hits)
        self.assertTrue({"/robots.txt", "/catalog", "/data.json"} <= hits.keys())
        self.assertTrue(all(v.startswith("PermittedScraper/") for v in hits.values()))

    def test_robots_wildcard_excludes_target(self):
        r = self.case("/private/item")
        self.assertEqual(r.returncode, 2)
        self.assertIn("disallowed by robots.txt", r.stderr)
        self.assertEqual([h[0] for h in self.server.hits], ["/robots.txt"])

    def test_429_and_403_stop_without_retry(self):
        for endpoint, status in [("/throttled", 429), ("/forbidden", 403)]:
            with self.subTest(status=status):
                self.server.hits.clear()
                r = self.case(endpoint)
                self.assertEqual(r.returncode, 2)
                self.assertIn(f"HTTP {status}", r.stderr)
                self.assertEqual([h[0] for h in self.server.hits], ["/robots.txt", endpoint])

    def test_redirect_is_not_followed(self):
        r = self.case("/redirect")
        self.assertEqual(r.returncode, 2)
        self.assertIn("redirect not followed", r.stderr)
        self.assertEqual([h[0] for h in self.server.hits], ["/robots.txt", "/redirect"])

    def test_budget_blocks_second_request(self):
        r = self.case("/catalog", "--max-requests", "1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("request count limit", r.stderr)
        self.assertEqual([h[0] for h in self.server.hits], ["/robots.txt", "/catalog"])

    def test_origin_mismatch_makes_no_request(self):
        r = self.run_cli(self.origin + "/catalog", "--allow-origin", "https://example.invalid")
        self.assertEqual(r.returncode, 2)
        self.assertIn("match the exact", r.stderr)
        self.assertEqual(self.server.hits, [])
