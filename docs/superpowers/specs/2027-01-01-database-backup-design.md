# Database backup script: design

Status: approved 2027-01-01

## Intent

A Python script, run from the command line, that saves a backup of the sync
server's database to a file whose name starts with the date, year first. The
documentation is updated to match.

## Approaches

| Approach | Trade-off |
|---|---|
| **PyMySQL, writing SQL (chosen)** | Uses what the server already installs and `server/.env`. Restores with phpMyAdmin or the `mysql` command. |
| `mysqldump` | The usual tool, but an extra install on each computer. |
| JSON export | Simple to write, but needs its own restore program. |

## Design

- **Run:** `server/.venv/bin/python server/backup.py`, with the server running or stopped.
- **File:** `server/backups/YYYY-MM-DD-HHMMSS-journal.sql.gz`, in local time. Git
  ignores the folder. The time keeps a second backup on the same day from
  replacing the first.
- **Contents:** the three journal tables, screenshots included, all from the same moment.
- **Failures:** a clear message, a non-zero exit, and no half-written file.
- **Tests:** back up test tables, restore them and compare.

## Restoring and the database ID

Each browser remembers the database ID (`db_id`) and the last change number it
fetched. Restoring moves the change counter back, so a browser that still
recognised the ID could miss new changes. The backup therefore ends with SQL
that makes a new ID while it is being restored. An ID stored in the file would
repeat if the same file were restored twice.

A new ID makes every browser sync from the start. Deleted entries come back.
Edits still in a browser are merged in, not undone.

## Non-goals

- Scheduled backups, deleting old backups, and a restore script.
- Changes to `server.py` or `index.html`.
