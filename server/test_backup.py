"""Tests for backup.py. Run from the repo folder:

    server/.venv/bin/python server/test_backup.py

Uses the database in server/.env, but only its own tables, named
test_ plus 8 random characters, which it deletes at the end.
"""
import contextlib
import gzip
import hashlib
import io
import os
import re
import secrets
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import pymysql

import backup
import server

IMAGE = bytes(range(256)) * 1100  # 281,600 bytes: two pieces, every byte value
SHA = hashlib.sha256(IMAGE).hexdigest()
TRICKY = {"body": "café € 📈 'quotes' \\ \" %s;\n-- not a comment", "n": [1, 2.5, None, True]}


class BackupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = server.load_env(os.environ.get("JOURNAL_ENV", server.ENV))
        cls.db = server.Database(cls.config, f"test_{secrets.token_hex(4)}_")
        cls.addClassCleanup(cls.drop_tables)
        cls.db.save("note:tricky", 0, TRICKY, False)
        cls.db.save("note:gone", 0, {"a": 1}, False)
        cls.db.save("note:gone", 1, None, True)
        cls.db.save("note:long", 0, {"body": "long " * 100000}, False)
        with cls.db.transaction() as cur:  # an old date, so a restore that resets it is noticed
            cur.execute(f"UPDATE {cls.db.items} SET updated = '2026-07-01 12:34:56' WHERE item_key = 'note:tricky'")

    @classmethod
    def drop_tables(cls):
        with cls.db.transaction() as cur:
            for table in (cls.db.items, cls.db.images, cls.db.meta):
                cur.execute(f"DROP TABLE IF EXISTS {table}")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=server.HERE, prefix=".test-backup-")
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "backups")  # not there yet

    def delete_images(self):
        with self.db.transaction() as cur:
            cur.execute(f"DELETE FROM {self.db.images}")

    def rows(self):
        """Every row of the three tables."""
        with self.db.transaction() as cur:
            found = []
            for table in (self.db.items, self.db.images, self.db.meta):
                cur.execute(f"SELECT * FROM {table} ORDER BY 1, 2")
                found.append(cur.fetchall())
            return found

    def restore(self, path):
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            statements = f.read().split(";\n")
        with contextlib.closing(pymysql.connect(**self.db.args, autocommit=True)) as con:
            for sql in filter(str.strip, statements):
                con.cursor().execute(sql)

    def test_an_interrupted_import_can_carry_on_without_losing_rows(self):
        """phpMyAdmin may stop at a time limit and carry on with a new connection."""
        before = self.rows()
        with gzip.open(backup.backup(self.db, self.folder), "rt", encoding="utf-8", newline="") as f:
            statements = [s for s in f.read().split(";\n") if s.strip()]
        for part in (statements[:6], statements[6:]):  # stops among the first table's rows
            with contextlib.closing(pymysql.connect(**self.db.args, autocommit=True)) as con:
                for sql in part:
                    con.cursor().execute(sql)
        self.assertEqual([r[:5] for r in self.rows()[0]], [r[:5] for r in before[0]])

    def test_restore_brings_everything_back(self):
        self.db.save_image(SHA, IMAGE)  # only here, as it's slow to send over a home network
        self.addCleanup(self.delete_images)
        items, images, meta = self.rows()
        self.assertEqual(len(images), 2)
        path = backup.backup(self.db, self.folder)
        self.db.save("note:tricky", 1, {"body": "changed"}, False)
        self.db.save("note:added", 0, {"body": "after the backup"}, False)
        self.delete_images()

        self.restore(path)
        items1, images1, meta1 = self.rows()
        self.assertEqual(items1, items)
        self.assertEqual(images1, images)
        self.assertEqual(dict(meta1)["change"], dict(meta)["change"])

        # Every restore needs a new ID, or browsers would miss later changes
        self.restore(path)
        ids = {dict(m)["db_id"] for m in (meta, meta1, self.rows()[2])}
        self.assertEqual(len(ids), 3)
        self.assertEqual(self.db.image(SHA), IMAGE)

    def test_all_tables_are_from_the_same_moment(self):
        before = self.rows()
        real, saved = backup.literal, []

        def save_meanwhile(con, value):
            if not saved:
                saved.append(self.db.save("note:late-" + secrets.token_hex(4), 0, {"a": 1}, False))
            return real(con, value)

        with mock.patch.object(backup, "literal", save_meanwhile):
            path = backup.backup(self.db, self.folder)
        self.assertTrue(saved[0][0])
        self.restore(path)
        after = self.rows()
        self.assertEqual(after[0], before[0])
        self.assertEqual(dict(after[2])["change"], dict(before[2])["change"])

    def test_file_names_start_with_the_date_and_are_never_reused(self):
        paths = [backup.backup(self.db, self.folder) for _ in range(2)]
        self.assertEqual(sorted(os.listdir(self.folder)), [os.path.basename(p) for p in paths])
        self.assertEqual(len(set(paths)), 2)
        for p in paths:
            self.assertRegex(os.path.basename(p), r"^20\d\d-[01]\d-[0-3]\d-[0-2]\d[0-5]\d[0-5]\d-journal\.sql\.gz$")

    def test_two_backups_in_the_same_second_get_different_names(self):
        with mock.patch.object(backup.time, "strftime", side_effect=["2027-01-01-120000"] * 2 + ["2027-01-01-120001"]):
            first = backup.backup(self.db, self.folder)
            second = backup.backup(self.db, self.folder)
        self.assertNotEqual(first, second)
        self.assertEqual(len(os.listdir(self.folder)), 2)

    def test_a_failure_partway_leaves_no_file(self):
        with mock.patch.object(backup, "literal", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                backup.backup(self.db, self.folder)
        self.assertEqual(os.listdir(self.folder), [])

    def run_main(self, db):
        """What main() prints, and its exit message (None if it worked)."""
        out = io.StringIO()
        with mock.patch.object(server, "Database", return_value=db), mock.patch.object(backup, "FOLDER", self.folder), \
                contextlib.redirect_stdout(out):
            try:
                backup.main()
            except SystemExit as e:
                return out.getvalue(), e.code
        return out.getvalue(), None

    def test_main_prints_where_the_backup_is(self):
        out, error = self.run_main(self.db)
        self.assertIsNone(error)
        name, = os.listdir(self.folder)
        self.assertIn(os.path.join(self.folder, name), out)

    def assertFriendly(self, error, expected):
        self.assertIsInstance(error, str)  # Python prints it and exits with status 1
        self.assertIn(expected, error)
        self.assertNotIn(self.config["password"], error)
        self.assertEqual(os.listdir(self.folder) if os.path.exists(self.folder) else [], [])

    def test_missing_tables(self):
        db = server.Database(self.config, f"test_{secrets.token_hex(4)}_")
        self.assertFriendly(self.run_main(db)[1], "no journal")
        with self.db.transaction() as cur:  # and it didn't create them
            cur.execute("SHOW TABLES LIKE %s", (db.meta.replace("_", r"\_"),))
            self.assertEqual(cur.fetchall(), ())

    def test_no_connection(self):
        db = server.Database({**self.config, "host": "127.0.0.1", "port": 1})
        self.assertFriendly(self.run_main(db)[1], "Can't back up the database")

    def test_connection_lost_partway(self):
        real = backup.literal

        def lose_connection(con, value):
            con._rfile = io.BytesIO()  # what PyMySQL sees when the server goes away
            return real(con, value)

        with mock.patch.object(backup, "literal", lose_connection):
            self.assertFriendly(self.run_main(self.db)[1], "Lost connection")

    def test_ctrl_c_partway(self):
        with mock.patch.object(backup, "literal", side_effect=KeyboardInterrupt):
            self.assertFriendly(self.run_main(self.db)[1], "Nothing was saved")

    def test_a_python_without_pymysql_says_what_to_run(self):
        r = subprocess.run([sys.executable, "-S", backup.__file__], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("server/.venv/bin/python server/backup.py", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
