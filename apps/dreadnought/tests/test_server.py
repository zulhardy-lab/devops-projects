"""Unit tests for apps/dreadnought/app/server.py (standard library only)."""

import importlib.util
import pathlib
import threading
import unittest
import urllib.error
import urllib.request

SERVER_FILE = pathlib.Path(__file__).resolve().parents[1] / "app" / "server.py"
spec = importlib.util.spec_from_file_location("dreadnought_server", SERVER_FILE)
server_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server_module)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server_module.Handler.log_message = lambda *args: None  # keep test output readable
        cls.server = server_module.make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as response:
                return response.status, response.read().decode(), response.headers
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read().decode(), error.headers

    def test_healthz(self):
        self.assertEqual(self.get("/healthz")[:2], (200, "ok"))

    def test_page_has_security_headers(self):
        status, body, headers = self.get("/?seed=7")
        self.assertEqual(status, 200)
        self.assertIn("<title>The Dreadnought", body)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_scripts_are_served_as_javascript(self):
        for name in ("ui.js", "rules.js", "cards.js"):
            status, _, headers = self.get(f"/js/{name}")
            self.assertEqual(status, 200, name)
            self.assertTrue(headers["Content-Type"].startswith("text/javascript"), name)

    def test_no_directory_listing_and_nothing_outside_static(self):
        for path in ("/js/", "/../server.py", "/%2e%2e/server.py", "/server.py"):
            self.assertEqual(self.get(path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
