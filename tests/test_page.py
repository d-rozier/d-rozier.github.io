"""Browser tests for index.html. Run from the repo folder:

    PLAYWRIGHT_BROWSERS_PATH=tests/.browsers tests/.venv/bin/python tests/test_page.py -v

Setup is in docs/DEVELOPER.md, under "Running the tests".
"""
import functools
import http.server
import pathlib
import re
import threading
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The journal shows the current month by default, so "now" is fixed to keep the test trades in view
NOW = "2026-03-12T12:00:00-04:00"
# Two closed trades: +$100 and -$50, less $8 commission
CSV = """Account,Symbol,Side,Quantity,Price,Time,Commission,Order ID
Test,ESH6,Buy,1,5000,2026-03-10 09:30:00,2,1
Test,ESH6,Sell,1,5002,2026-03-10 09:40:00,2,2
Test,ESH6,Buy,1,5010,2026-03-11 10:00:00,2,3
Test,ESH6,Sell,1,5009,2026-03-11 10:05:00,2,4
"""

# How many days the browser has saved
SAVED_DAYS = """() => new Promise((resolve, reject) => {
  const open = indexedDB.open("trade-journal");
  open.onerror = () => reject(open.error);
  open.onsuccess = () => {
    const keys = open.result.transaction("kv").objectStore("kv").getAllKeys();
    keys.onerror = () => reject(keys.error);
    keys.onsuccess = () => {
      open.result.close();
      resolve(keys.result.filter(k => k.startsWith("day:")).length);
    };
  };
})"""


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

    def open_tab(self, page, name):
        link = page.locator(f'#nav a[href="#{name}"]')
        link.click()
        expect(link).to_have_class("active")

    def expect_toast(self, page, text):
        expect(page.locator("#toast")).to_have_text(text)

    def preview_csv(self, page):
        """Give the CSV to the import window and return what the preview says."""
        page.locator("#add-btn").click()
        page.locator("#imp-file").set_input_files(
            {"name": "trades.csv", "mimeType": "text/csv", "buffer": CSV.encode()})
        expect(page.locator("#imp-go")).to_be_visible()
        return dict(page.locator("#imp-preview .kv > div").evaluate_all(
            "els => els.map(e => [e.querySelector('.k').textContent, e.querySelector('.v').textContent])"))

    def import_csv(self, page):
        self.preview_csv(page)
        page.locator("#imp-go").click()
        self.expect_toast(page, "Imported 2 trades")

    def trade_count(self, page):
        """Total trades across the days shown in the Daily Journal."""
        self.open_tab(page, "journal")
        return sum(int(n) for n in page.locator(".day-card .mini-stats > div").filter(
            has_text="Total trades").locator(".v").all_text_contents())

    def wait_until_saved(self, page, days):
        """Saving happens in the background, so a reload straight after a change can lose it."""
        for _ in range(100):
            saved = page.evaluate(SAVED_DAYS)
            if saved == days:
                return
            page.wait_for_timeout(50)
        self.fail(f"Expected {days} saved days, found {saved}")

    def export_backup(self, page):
        self.open_tab(page, "config")
        with page.expect_download() as download:
            page.locator("#cfg-backup").click()
        return pathlib.Path(download.value.path()).read_bytes()

    def restore(self, page, data):
        self.open_tab(page, "config")
        page.locator("#cfg-restore").set_input_files(
            {"name": "backup.json", "mimeType": "application/json", "buffer": data})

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
                self.open_tab(page, href.lstrip("#"))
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

    # ---------- importing ----------

    def test_import(self):
        page = self.new_page()
        preview = self.preview_csv(page)
        self.assertEqual(preview["Executions found"], "4")
        self.assertEqual(preview["New"], "4")
        self.assertEqual(preview["Trades"], "2")
        self.assertEqual(preview["Net P&L"], "$42.00")
        page.locator("#imp-go").click()
        self.expect_toast(page, "Imported 2 trades")
        self.assertEqual(self.trade_count(page), 2)

    def test_import_twice(self):
        page = self.new_page()
        self.import_csv(page)
        preview = self.preview_csv(page)
        self.assertEqual(preview["New"], "0")
        self.assertEqual(preview["Already imported"], "4")
        expect(page.locator("#imp-go")).to_be_disabled()

    def test_trades_survive_reload(self):
        page = self.new_page()
        self.import_csv(page)
        self.wait_until_saved(page, days=2)
        page.reload()
        self.assertEqual(self.trade_count(page), 2)

    # ---------- backups ----------

    def test_backup_restores_in_empty_browser(self):
        plan = '[data-j="2026-03-10|plan"]'
        old = self.new_page()
        self.import_csv(old)
        self.open_tab(old, "journal")
        old.locator(plan).fill("Wait for the open")
        old.wait_for_timeout(1000)  # journal text saves 600 ms after typing stops
        backup = self.export_backup(old)

        new = self.new_page()
        self.assertEqual(self.trade_count(new), 0)
        self.restore(new, backup)
        self.expect_toast(new, re.compile("^Restored "))
        self.wait_until_saved(new, days=2)
        new.reload()
        self.assertEqual(self.trade_count(new), 2)
        expect(new.locator("#day-2026-03-10 .day-h")).to_contain_text("Net P&L $96.00")
        expect(new.locator("#day-2026-03-11 .day-h")).to_contain_text("Net P&L -$54.00")
        expect(new.locator(plan)).to_have_value("Wait for the open")

    def test_restore_twice_adds_nothing(self):
        page = self.new_page()
        self.import_csv(page)
        self.restore(page, self.export_backup(page))
        self.expect_toast(page, re.compile("^Restored "))
        self.assertEqual(self.trade_count(page), 2)
        # Duplicated fills would join into one bigger trade, so the count alone can't show them
        expect(page.locator("#day-2026-03-10 .day-h")).to_contain_text("Net P&L $96.00")

    def test_restore_rejects_other_files(self):
        page = self.new_page()
        self.import_csv(page)
        self.restore(page, b'{"app": "other"}')
        self.expect_toast(page, "Couldn't restore: Not a journal backup")
        self.assertEqual(self.trade_count(page), 2)

    # ---------- sample data ----------

    def test_sample_data_can_be_removed(self):
        page = self.new_page()
        self.load_sample(page)
        page.get_by_role("button", name="Remove sample data").click()
        empty = page.get_by_role("heading", name="Import your first trades")
        expect(empty).to_be_visible()
        self.wait_until_saved(page, days=0)
        page.reload()
        expect(empty).to_be_visible()

    def test_removing_sample_keeps_own_trades(self):
        page = self.new_page()
        self.load_sample(page)
        self.import_csv(page)
        self.assertGreater(self.trade_count(page), 2)
        page.get_by_role("button", name="Remove sample data").click()
        self.expect_toast(page, "Sample data removed")
        self.assertEqual(self.trade_count(page), 2)


if __name__ == "__main__":
    unittest.main()
