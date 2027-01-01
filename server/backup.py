"""Saves a backup of the journal database, screenshots included.

Run from the repo folder, after starting the server once:

    server/.venv/bin/python server/backup.py

It writes server/backups/YYYY-MM-DD-HHMMSS-journal.sql.gz, using the connection
details in server/.env. The server can be running. It only reads the database.
See "Back up the database" in server/README.md, which also covers restoring.
"""
import contextlib
import gzip
import os
import sys
import time

try:
    import pymysql
except ModuleNotFoundError:
    sys.exit("PyMySQL isn't available. Start the server once with ./server/start.sh, then run:\n"
             "  server/.venv/bin/python server/backup.py")

import server

FOLDER = os.path.join(server.HERE, "backups")
NO_SUCH_TABLE = 1146
BATCH = 8  # rows per query, so large screenshots don't fill memory


def literal(con, value):
    """A value as SQL. Image bytes become hex, so the file is plain text."""
    return "0x" + value.hex() if isinstance(value, bytes) and value else con.escape(value)


def write_sql(db, out):
    """Writes the SQL that recreates the journal tables. Each statement ends with ;\\n"""
    with contextlib.closing(pymysql.connect(**db.args)) as con:
        with con.cursor() as cur:
            # The file sets the same two options, so dates and backslashes read back the same
            cur.execute("SET SESSION time_zone = '+00:00', sql_mode = ''")
            cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")  # all tables from the same moment
        out.write("-- Trading journal backup. Restoring it replaces the journal tables.\n"
                  "SET NAMES utf8mb3;\nSET SESSION time_zone = '+00:00', sql_mode = '';\n")
        for table, key in ((db.items, ["item_key"]), (db.images, ["sha", "part"]), (db.meta, ["name"])):
            with con.cursor() as cur:
                cur.execute(f"SHOW CREATE TABLE {table}")
                # No transaction around the rows: phpMyAdmin can stop an import and carry on with a
                # new connection, which would lose the rows that weren't committed.
                out.write(f"DROP TABLE IF EXISTS {table};\n{cur.fetchone()[1]};\n")
                # Not PyMySQL's SSCursor, which hides the real error if the connection is lost
                cur.execute(f"SELECT {', '.join(key)} FROM {table} ORDER BY {', '.join(key)}")
                keys = cur.fetchall()
                match = "(" + " AND ".join(f"{k} = %s" for k in key) + ")"
                for i in range(0, len(keys), BATCH):
                    batch = keys[i:i + BATCH]
                    cur.execute(f"SELECT * FROM {table} WHERE " + " OR ".join([match] * len(batch)), [v for k in batch for v in k])
                    for row in cur.fetchall():
                        out.write(f"INSERT INTO {table} VALUES ({', '.join(literal(con, v) for v in row)});\n")
        # The change counter has gone back, so browsers must start their sync over. A new ID
        # tells them to. It's made during the restore, so restoring a file twice gives two IDs.
        out.write(f"UPDATE {db.meta} SET n = FLOOR(RAND() * POW(2, 48)) WHERE name = 'db_id';\n")


def new_file(folder):
    """Returns (path, descriptor of path + '.part'), waiting a moment if the name is taken."""
    while True:
        path = os.path.join(folder, time.strftime("%Y-%m-%d-%H%M%S") + "-journal.sql.gz")
        if not os.path.exists(path):
            with contextlib.suppress(FileExistsError):
                return path, os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        time.sleep(0.2)


def backup(db, folder):
    """Saves a backup in `folder` and returns its path. Leaves no file if it fails."""
    os.makedirs(folder, exist_ok=True)
    path, fd = new_file(folder)
    part = path + ".part"
    try:
        with open(fd, "wb") as raw, gzip.open(raw, "wt", encoding="utf-8", newline="") as out:
            write_sql(db, out)
        os.replace(part, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise
    return path


def main():
    db = server.Database(server.load_env())
    print("Backing up the database...", flush=True)
    try:
        path = backup(db, FOLDER)
    except pymysql.err.MySQLError as e:
        if e.args[0] == NO_SUCH_TABLE:
            sys.exit("There's no journal in this database yet. Start the server once to create it, or check DB_NAME in server/.env.")
        sys.exit(f"Can't back up the database: {e.args[-1]}. Nothing was saved.")
    except KeyboardInterrupt:
        sys.exit("\nStopped. Nothing was saved.")
    except OSError as e:
        sys.exit(f"Can't save the backup: {e.strerror or e}. Nothing was saved.")
    print(f"Saved {path} ({os.path.getsize(path) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
