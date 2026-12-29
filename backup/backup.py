"""Backs up the live database. See "Backups" in NEXT_STEPS.md.

    backup.py backup DATABASE FOLDER   on the server, every night
    backup.py serve FOLDER             on the server, all that the Mac's backup key can run
    backup.py pull USER@HOST FOLDER    on the Mac, every hour it's awake

Only the standard library, and Python 3.9 syntax: it runs outside Docker and sales_env,
with each computer's own Python.
"""

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEEP = 14
LOCKED_LIMIT_SECONDS = 60
BUSY, LOCKED = 5, 6  # SQLite's codes. The sqlite3 module only names them from Python 3.11
STALE_AFTER = timedelta(days=2)
CONNECT_TRIES = 4  # Wi-Fi and Tailscale take a moment after the Mac wakes
CONNECT_WAIT_SECONDS = 30
NAME = re.compile(r"sales_tracker-([0-9]{8}T[0-9]{6}Z)\.db")  # The time is UTC, so names sort by age
TIME_FORMAT = "%Y%m%dT%H%M%SZ"


class BackupError(Exception):
    """No good copy was made or fetched."""


def log(message):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", flush=True)


def copies(folder):
    """The names of the copies in a folder, oldest first."""
    return sorted(path.name for path in folder.iterdir() if NAME.fullmatch(path.name))


def prune(folder):
    for name in copies(folder)[:-KEEP]:
        (folder / name).unlink()


def open_read_only(path):
    # mode=ro also means a missing database is an error, not a new empty one
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def check(path):
    """Raise unless it's an undamaged Sales Tracker database. Returns what's in it."""
    with closing(open_read_only(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("the copy is damaged")
        # An empty file is a valid SQLite database, so look for the tables too
        shifts, leads = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("shift", "lead")]
    return f"{shifts} shifts, {leads} leads"


def save(folder, name, fill):
    """A copy gets its name only once it's complete, checked and on the disk."""
    handle, temporary = tempfile.mkstemp(prefix=".partial-", dir=folder)
    os.close(handle)
    temporary = Path(temporary)
    try:
        fill(temporary)
        contents = check(temporary)
        with open(temporary, "rb+") as file:
            os.fsync(file.fileno())
        os.replace(temporary, folder / name)
    finally:
        if temporary.exists():
            temporary.unlink()
    return contents


def backup(database, folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCKED_LIMIT_SECONDS

    def give_up_if_locked(status, remaining, total):
        if status in (BUSY, LOCKED) and time.monotonic() > deadline:
            raise BackupError("the database stayed locked")

    def fill(path):
        with closing(open_read_only(database)) as live, closing(sqlite3.connect(str(path))) as copy:
            # save() syncs afterwards. Syncing here would hold up the app's saves meanwhile.
            copy.execute("PRAGMA synchronous=OFF")
            live.backup(copy, progress=give_up_if_locked)

    name = f"sales_tracker-{datetime.now(timezone.utc).strftime(TIME_FORMAT)}.db"
    contents = save(folder, name, fill)
    prune(folder)
    log(f"Saved {name}: {contents}")


def serve(folder, request):
    """Answers "list" or "get NAME", and nothing else."""
    if request == "list":
        for name in copies(folder):
            print(name)
        return
    action, _, name = request.partition(" ")
    if action != "get" or not NAME.fullmatch(name):
        raise BackupError("this key can only list and fetch backups")
    with open(folder / name, "rb") as file:
        shutil.copyfileobj(file, sys.stdout.buffer)


def ask_server(host, request, output=subprocess.PIPE):
    command = [
        "ssh",
        "-F", "/dev/null",  # Otherwise ~/.ssh/config can offer the normal key, which ignores "list"
        "-i", str(Path.home() / ".ssh" / "sales_backup"),
        "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=15",
        "-o", "ServerAliveInterval=15",
        host,
        request,
    ]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.PIPE, timeout=600)
    if done.returncode:
        reason = done.stderr.decode(errors="replace").strip() or f"ssh exit {done.returncode}"
        raise BackupError(f"{request}: {reason}")
    return done.stdout


def list_server(host):
    for attempt in range(1, CONNECT_TRIES + 1):
        try:
            lines = ask_server(host, "list").decode().splitlines()
            return [line for line in lines if NAME.fullmatch(line)]
        except (BackupError, subprocess.TimeoutExpired) as error:
            if attempt == CONNECT_TRIES:
                raise
            log(f"Trying again in {CONNECT_WAIT_SECONDS} seconds: {error}")
            time.sleep(CONNECT_WAIT_SECONDS)


def pull(host, folder):
    """Fetch what's missing. Nothing is deleted just because the server no longer has it."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    on_server = list_server(host)
    here = copies(folder)
    newest = sorted(set(on_server) | set(here))[-KEEP:]
    failures = []
    for name in newest:
        if name in here:
            continue

        def fill(path):
            with open(path, "wb") as file:
                ask_server(host, f"get {name}", file)

        try:
            log(f"Fetched {name}: {save(folder, name, fill)}")
        except (BackupError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as error:
            failures.append(f"{name} ({error})")
    prune(folder)

    if failures:
        raise BackupError("couldn't fetch " + "; ".join(failures))
    if not on_server:
        raise BackupError("the server has no backups")
    made = datetime.strptime(NAME.fullmatch(max(on_server)).group(1), TIME_FORMAT).replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - made > STALE_AFTER:
        raise BackupError(f"the server hasn't made a backup since {made.astimezone():%Y-%m-%d %H:%M}")


def main(args):
    try:
        if len(args) == 3 and args[0] == "backup":
            backup(Path(args[1]), Path(args[2]))
        elif len(args) == 2 and args[0] == "serve":
            serve(Path(args[1]), os.environ.get("SSH_ORIGINAL_COMMAND", ""))
        elif len(args) == 3 and args[0] == "pull" and not args[1].startswith("-"):
            pull(args[1], Path(args[2]))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (BackupError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        # On stderr, because serve's stdout is the file being sent
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
