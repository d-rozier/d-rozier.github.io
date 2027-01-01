# Journal sync server

**Optional.** The journal works without this. Use it if you want to store your data on your own MySQL or MariaDB server. It also lets several computers share one journal.

The sync server is a small program that runs on your own computer, serves the trading journal at <http://localhost:8765> and saves to your database. The MySQL (or MariaDB) server can be on the same computer, or on another one reached over your local network or Tailscale.

 
```text
┌───────────────────────┐        ┌────────────────┐               ┌────────────┐
│ [1] Web browser       │  HTTP  │ [2] Python     │      SQL      │ [3] MySQL  │
│ http://localhost:8765 │───────►│     program    │──────────────►│     server │
│                       │◄───────│ (runs locally) │◄──────────────│            │
└───────────────────────┘        └────────────────┘  Tailnet or   └────────────┘
└───────────────── your computer ─────────────────┘ local network
```

The journal saves in your browser first, as before, then syncs in the background. It keeps working if the sync server or the database server is unreachable, and catches up later.

## What you need

- Python 3.8 or later, on a Mac or in WSL on Windows.
  - Mac: run `python3 --version` in Terminal. If macOS offers to install the command line developer tools, accept, then run it again.
  - WSL: on Ubuntu or Debian you may also need `sudo apt install python3-venv`.
- A MariaDB or MySQL database, on this computer or one it can reach over Tailscale or your home network. To use Tailscale, it must be installed and connected on this computer.
- A copy of this repo on each computer.

Run all the commands below from the repo folder.

## 1. Create the database (once)

As the database admin, for example in phpMyAdmin, with a password of your own:

```sql
CREATE DATABASE journal CHARACTER SET utf8mb3 COLLATE utf8mb3_general_ci;
CREATE USER 'journal'@'%' IDENTIFIED BY 'choose-a-long-password';
GRANT ALL PRIVILEGES ON journal.* TO 'journal'@'%';
```

- Use a login that can reach only this database, not your admin login.
- On a Synology, turn on TCP/IP connections in the MariaDB 10 package. If its firewall is on, allow port 3306 from your home network and from Tailscale (`100.64.0.0/10`).
- Don't forward port 3306 on your router.

## 2. Add your details (on each computer)

```
cp server/env.example server/.env
```

Open `server/.env` in an editor and fill in the address and password. If the database is on this computer, use `127.0.0.1`. In WSL that normally means WSL itself, not Windows. To switch between the Tailscale and home network address later, change `DB_HOST` and restart.

`.env` holds your password as plain text. Git ignores it, so don't rename it or copy the password into `env.example`.

## 3. Start it

```
./server/start.sh
```

The first run installs PyMySQL into `server/.venv`. When you see `Database: connected`, open <http://localhost:8765> in your browser. On Windows, use your normal Windows browser.

Press Ctrl+C or close the terminal to stop it.

The first connection creates three tables: `journal_items`, `journal_image_parts` and `journal_meta`.

## If something goes wrong

| Message | What to do |
|---|---|
| `server/.env is missing` | Do step 2. |
| `Fill in … in server/.env` | Add the values it names. |
| `Database: can't connect` | Check `server/.env` and that the database server is running. If it's on another computer, check the network or Tailscale connection too. |
| Badge says **Can't reach the server** | Either the sync server isn't running on this computer, or it can't reach the database. **Settings → Sync** shows which. Start the sync server with step 3, or check the database as in the row above. Your changes are kept in the browser meanwhile. |
| Badge says **Sync problem** | Something other than a lost connection went wrong. **Settings → Sync** shows the reason. |
| `Too large to sync: …` | That day or note is over the server's 700 KB limit, usually from very long notes. It stays in this browser and keeps waiting. Shorten the notes to sync it. |
| `… missing from this backup` when exporting | Some images couldn't be downloaded from the server. Export again once the badge says **Synced**. |
| The journal is empty or out of date | Open <http://localhost:8765>, not the public site or another address. Each address has its own storage. |
| `The journal is already running` | Open <http://localhost:8765>, or stop the other copy first. |
| `Can't use port 8765` | Another program is using that port. Close it and try again. |

To check the connection step by step, run `python3 server/db_test.py`. It asks for the details itself, and deletes the test table it makes.

## 4. Move your journal over (once)

The journal looks empty at <http://localhost:8765> at first, because browsers store data separately for each address. Your existing journal is still at the old one.

1. On the computer with your journal, open it at the old address and use **Settings → Export backup (JSON)**.
2. Start the server, open <http://localhost:8765>, and use **Settings → Restore backup** with that file.
3. Wait until the badge at the bottom of the side menu says **Synced**.
4. On each other computer, start the server and open <http://localhost:8765>. The journal downloads.

If another computer has entries the first one doesn't, restore its backup there too. Backups merge, so nothing is duplicated.

Keep the backup files until you've checked your totals.

## Using it

- The badge at the bottom of the side menu shows **Synced**, **N changes waiting** or **Can't reach the server**. **Settings → Sync** has the details and **Sync now**.
- Changes from your other computers arrive every minute, and when you return to the tab.
- If two computers change the same thing before syncing, the changes are merged. Text from both is kept, with a "from another computer" line between them. For anything else, the newer change wins.
- **Delete everywhere** deletes your trades, notes and screenshots on every computer. **Reset this browser** clears only this browser's copy and downloads it again.
- Keep exporting backups now and then. A deletion reaches every computer, and a backup is the way to undo it.
- Close the server only when the badge says **Synced**. Unsent changes are kept in the browser either way, but other computers won't see them until this one syncs again.
- **Reset this browser** refuses to run while changes are waiting, so you can't lose unsent work with it.
- Backups still work as before. **Export backup** includes images that are only on the server. **Restore backup** merges the file into the journal, and the result syncs to every computer.
- For now, keep the journal open in only one tab per browser. Several tabs are meant to work but haven't been tested.
- Images you delete in the journal stay in the database and keep using space there.

## Back up the database

After starting the server once, run this from the repo folder. The server can be running or stopped.

```
server/.venv/bin/python server/backup.py
```

It saves everything in the database, screenshots included, to a file named with the date and time, such as `server/backups/2027-01-31-183000-journal.sql.gz`. Git ignores that folder.

- The file holds your whole journal and isn't encrypted, so keep it private.
- Copy it to another device too. In `server/backups` it's lost if this computer is.
- Changes still waiting in a browser aren't in the database yet. Check that the badge says **Synced** first.
- Old backups are never deleted. Remove the ones you don't need, and any `.part` file, which is an unfinished backup.

**Export backup** in the journal's Settings is still useful: it restores from the journal itself, and merges instead of replacing.

### Restore a database backup

**This replaces everything in the journal's tables.** To keep a copy of what's there now, run `backup.py` first.

1. Stop the server on every computer.
2. Load the file into the journal database, in one of these ways:
   - **phpMyAdmin:** select the `journal` database, then **Import**, and choose the `.sql.gz` file. Untick the option that allows the import to be interrupted. If the file is over the upload limit, or the import runs out of time, use the other way.
   - **Command line**, with the `mysql` or `mariadb` program installed, and your own file name and database address:
     ```
     gunzip -c server/backups/2027-01-31-183000-journal.sql.gz | mysql -h 192.168.1.10 -u journal -p journal
     ```
     If `DB_PORT` in your `.env` isn't 3306, add `-P` and the port.
3. Start the server again on each computer. Each browser notices the restore and syncs from the beginning.

If the import stops partway, don't resume it. Import the whole file again from the beginning, before starting the server.

Browsers keep their own copies, so a restore merges with them:

- Things deleted since the backup come back.
- Entries and edits still in a browser are kept, and sent to the database again. If a text has changed since the backup, both versions are kept, with a "from another computer" line between them.
- A screenshot added since the backup may be missing until the computer it was added on syncs again.

To go back to exactly what's in the backup, clear each browser's own copy between steps 1 and 3: close the journal, then delete the stored data for `localhost` in the browser's site data settings. This also loses any changes that were still waiting to sync, and the stored data of anything else you run at `localhost`.

## Disaster recovery

Your journal is in up to three places: the database, each browser that has synced it, and your backup files. Any one of them can bring most or all of it back.

**First, whatever happened:** don't use **Reset this browser** or clear browser data, unless a step here says to. A browser's copy may be the newest one you have. If a browser still shows your journal, use **Settings → Export backup (JSON)** there and keep the file.

| What happened | What to do |
|---|---|
| A computer was lost or replaced | [Set up the new computer](#set-up-a-new-computer) |
| The database or its server was lost, or its data is damaged | [Rebuild the database](#rebuild-the-database) |
| You deleted something by mistake | [Restore a database backup](#restore-a-database-backup) from before the deletion. Or use **Settings → Restore backup** with an older JSON backup, which merges and is simpler |
| You lost both the computer and the database | Rebuild the database first, then set up the new computer |

### Set up a new computer

The database still has everything that was synced.

1. Get a copy of this repo, then do steps [2](#2-add-your-details-on-each-computer) and [3](#3-start-it) above.
2. Open <http://localhost:8765>. The journal downloads.

Changes that were waiting to sync on the lost computer are gone, unless you have a JSON backup from it. If the computer was stolen, change the database password, because `.env` holds it as plain text. Then update `.env` on your other computers.

### Rebuild the database

1. Stop the server on every computer.
2. Install MariaDB or MySQL if needed, then [create the database](#1-create-the-database-once). If the old database still exists but is damaged, create the new one under another name, and keep the old one until you've finished.
3. Update `server/.env` on each computer if the address, password or database name changed.
4. Load your newest `.sql.gz` file, as in [Restore a database backup](#restore-a-database-backup), using the new address and database name. **No backup file?** Skip this step: the server creates empty tables when it starts.
5. Start the server on the computer with the most complete journal, and open <http://localhost:8765>. Its browser sends its copy to the database. Wait for the badge to say **Synced**.
6. Do the same on each other computer, one at a time. Anything only they have is added.
7. If something is still missing, use **Settings → Restore backup** with a JSON backup. It merges, so nothing is duplicated.

Without a database backup, a screenshot comes back only from the browser it was added in, or from a JSON backup that includes it.

### Check that it worked

- The badge says **Synced** on every computer.
- The number of trades, the net P&L and your latest entries are what you expect.
- Some older screenshots open.
- Run `backup.py` again, and copy the new file to another device.

### Be ready

- Run `backup.py` regularly, and keep copies on another device, not on the database server.
- Export a JSON backup now and then as well. It doesn't need a database to restore.
- Keep the details in `.env` in a password manager. They aren't in the backups or in Git.
- Practice once: load a backup into a spare database, so you know the steps work before you need them.

## Files in this folder

| File | What it is |
|---|---|
| `start.sh` | Starts the server, installing PyMySQL the first time |
| `server.py` | The server |
| `env.example` | Template for `.env` |
| `.env` | Your database details and password. Not in git |
| `db_test.py` | Checks the database connection step by step |
| `backup.py` | Saves a backup of the database |
| `backups/` | Where the backups go. Not in git |
| `test_server.py` | The server's tests |
| `test_backup.py` | The backup's tests |

## Run the tests

After starting the server once, so PyMySQL is installed:

```
server/.venv/bin/python server/test_server.py
server/.venv/bin/python server/test_backup.py
```

They use the database in `server/.env`, but only their own `test_…` tables, which they delete at the end.
