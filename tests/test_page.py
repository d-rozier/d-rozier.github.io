"""Browser tests for index.html. Run from the repo folder:

    PLAYWRIGHT_BROWSERS_PATH=tests/.browsers tests/.venv/bin/python tests/test_page.py -v

Setup is in docs/DEVELOPER.md, under "Running the tests".
"""
import functools
import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The journal shows the current month by default, so "now" is fixed to keep the test trades in view
NOW = "2026-03-12T12:00:00-04:00"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class JournalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(QuietHandler, directory=str(ROOT))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.pages = []
        self.errors = []

    def tearDown(self):
        for page in self.pages:
            page.context.close()
        self.assertEqual(self.errors, [], "JavaScript errors on the page")

    def new_page(self):
        """Open the journal in a fresh browser profile with nothing saved."""
        context = self.browser.new_context(
            timezone_id="America/New_York", locale="en-US", service_workers="block")
        # Keeps runs independent of other sites, and out of the visit counter
        context.route(lambda url: not url.startswith((self.url, "blob:", "data:")),
                      lambda route: route.abort())
        page = context.new_page()
        self.pages.append(page)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.clock.set_fixed_time(NOW)
        page.goto(self.url)
        return page

    def load_sample(self, page):
        page.get_by_role("button", name="Explore with sample data").click()
        expect(page.get_by_role("button", name="Remove sample data")).to_be_visible()

    # ---------- page check ----------

    def test_opens_without_errors(self):
        page = self.new_page()
        expect(page.locator("#nav a").first).to_be_visible()
        expect(page.locator("#store-status")).to_contain_text("Saved privately in this browser")

    def test_every_page_opens(self):
        page = self.new_page()
        self.load_sample(page)
        links = page.locator("#nav a").evaluate_all("els => els.map(a => a.getAttribute('href'))")
        self.assertIn("#dashboard", links)
        for href in links:
            with self.subTest(page=href):
                link = page.locator(f'#nav a[href="{href}"]')
                link.click()
                expect(link).to_have_class("active")
                expect(page.locator("#content")).not_to_be_empty()
                self.assertEqual(self.errors, [])

    def test_syntax_error_is_noticed(self):
        """Proves the check for JavaScript errors can fail."""
        page = self.new_page()
        page.route(self.url, lambda route: route.fulfill(
            content_type="text/html", body="<script>const = 1</script>"))
        page.goto(self.url)
        self.assertEqual(len(self.errors), 1, self.errors)
        self.errors.clear()


if __name__ == "__main__":
    unittest.main()
