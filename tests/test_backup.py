"""Backups, on made-up databases in temporary folders."""

import importlib.util
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import create_app
from config import TestConfig
from models import Lead, Shift, ShiftMap, db

SCRIPT = Path(__file__).parent.parent / "backup" / "backup.py"
MAP = b"\xff\xd8made-up map" * 10000


@pytest.fixture
def backup():
    spec = importlib.util.spec_from_file_location("backup_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.CONNECT_WAIT_SECONDS = 0
    return module


@pytest.fixture
def live(tmp_path):
    path = tmp_path / "live data #1?.db"  # Characters that mean something in a SQLite address

    class FileConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'made.db'}"

    app = create_app(FileConfig)
    with app.app_context():
        shift = Shift(end_time=datetime(2026, 1, 15, 10))
        db.session.add(shift)
        db.session.flush()
        db.session.add_all([Lead(shift_id=shift.id), Lead(shift_id=shift.id)])
        db.session.add(ShiftMap(shift_id=shift.id, image=MAP, version=1))
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
    (tmp_path / "made.db").rename(path)
    return path


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "copies"
    path.mkdir()
    return path


def name(days_ago=0):
    made = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return f"sales_tracker-{made:%Y%m%dT%H%M%SZ}.db"


@pytest.fixture
def server(backup, live, monkeypatch):
    """Stands in for the server: a dict of the copies it has."""
    files = {}

    def ask(host, request, output=None):
        if request == "list":
            return "\n".join(files).encode()
        output.write(files[request[4:]])

    monkeypatch.setattr(backup, "ask_server", ask)
    return files


def test_copy_has_the_shifts_leads_and_maps(backup, live, folder):
    backup.backup(live, folder)

    [copy] = backup.copies(folder)
    assert backup.check(folder / copy) == "1 shifts, 2 leads"
    with closing(sqlite3.connect(str(folder / copy))) as saved:
        assert saved.execute("SELECT image FROM shift_map").fetchone()[0] == MAP


def test_copy_is_private_and_new_folder_too(backup, live, tmp_path):
    folder = tmp_path / "new"
    backup.backup(live, folder)

    assert folder.stat().st_mode & 0o077 == 0
    assert (folder / backup.copies(folder)[0]).stat().st_mode & 0o077 == 0


def test_backup_never_changes_the_live_database(backup, live, folder):
    before = live.read_bytes(), live.stat().st_mtime_ns
    backup.backup(live, folder)

    assert (live.read_bytes(), live.stat().st_mtime_ns) == before


def test_works_when_the_database_cannot_be_written(backup, live, folder):
    live.chmod(0o444)  # On the server it belongs to the container's user
    backup.backup(live, folder)

    assert len(backup.copies(folder)) == 1


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no system Python")
def test_works_with_the_computers_own_python(live, folder):
    # It doesn't run in sales_env: the server has 3.10 and the Mac 3.9
    done = subprocess.run(
        ["/usr/bin/python3", "-I", str(SCRIPT), "backup", str(live), str(folder)], capture_output=True, text=True
    )

    assert done.returncode == 0, done.stderr
    assert "1 shifts, 2 leads" in done.stdout


def test_leaves_out_what_is_not_committed(backup, live, folder):
    with closing(sqlite3.connect(str(live))) as writer:
        writer.execute("INSERT INTO lead (shift_id) VALUES (1)")
        backup.backup(live, folder)
        writer.rollback()

    assert backup.check(folder / backup.copies(folder)[0]) == "1 shifts, 2 leads"


def test_gives_up_if_the_database_stays_locked(backup, live, folder):
    backup.LOCKED_LIMIT_SECONDS = 0
    with closing(sqlite3.connect(str(live))) as writer:
        writer.execute("BEGIN EXCLUSIVE")
        with pytest.raises(backup.BackupError, match="locked"):
            backup.backup(live, folder)

    assert list(folder.iterdir()) == []


@pytest.mark.parametrize(
    "content", [None, b"", b"not a database" * 100, "truncated"], ids=["missing", "empty", "junk", "truncated"]
)
def test_bad_database_leaves_the_good_copies_alone(backup, live, folder, content):
    old = [name(day) for day in range(1, 15)]
    for copy in old:
        (folder / copy).write_bytes(b"earlier copy")
    if content is None:
        live.unlink()
    else:
        live.write_bytes(live.read_bytes()[:20000] if content == "truncated" else content)

    assert backup.main(["backup", str(live), str(folder)]) == 1
    assert sorted(path.name for path in folder.iterdir()) == sorted(old)
    assert live.exists() == (content is not None)


def test_refuses_damage_that_counting_would_miss(backup, live, folder):
    data = bytearray(live.read_bytes())
    data[-4096:] = b"\xff" * 4096  # The end of the saved map
    live.write_bytes(data)

    with pytest.raises(backup.BackupError, match="damaged"):
        backup.backup(live, folder)
    assert list(folder.iterdir()) == []


def test_keeps_the_last_14_and_only_deletes_backups(backup, live, folder):
    for day in range(1, 21):
        (folder / name(day)).write_bytes(b"earlier copy")
    (folder / "notes.db").write_bytes(b"mine")
    backup.backup(live, folder)

    kept = backup.copies(folder)
    assert len(kept) == 14
    assert name(13)[:22] in {copy[:22] for copy in kept}
    assert name(14)[:22] not in {copy[:22] for copy in kept}
    assert (folder / "notes.db").exists()


def test_serve_lists_only_backups(backup, folder, capsys):
    copy = name()
    (folder / copy).write_bytes(b"x")
    (folder / ".partial-abc").write_bytes(b"x")
    backup.serve(folder, "list")

    assert capsys.readouterr().out == f"{copy}\n"


def test_serve_sends_a_backup_exactly(backup, folder, capsysbinary):
    copy = name()
    (folder / copy).write_bytes(MAP)
    backup.serve(folder, f"get {copy}")

    assert capsysbinary.readouterr().out == MAP


@pytest.mark.parametrize("request_text", [
    "", "sh", "list; id", "get ../.env", "get /etc/passwd", "get sales_tracker-20260101T030000Z.db; id",
    "get ../sales_tracker-20260101T030000Z.db", "get sales_tracker-20260101T030000Z.db\n",
])
def test_serve_refuses_anything_else(backup, folder, request_text):
    with pytest.raises(backup.BackupError, match="can only"):
        backup.serve(folder, request_text)


def test_pull_catches_up_on_what_it_missed(backup, live, folder, server):
    server.update({name(day): live.read_bytes() for day in range(5)})
    backup.pull("user@server", folder)

    assert backup.copies(folder) == sorted(server)


def test_pull_fetches_nothing_twice(backup, live, folder, server, capsys):
    server[name()] = live.read_bytes()
    backup.pull("user@server", folder)
    capsys.readouterr()
    backup.pull("user@server", folder)

    assert capsys.readouterr().out == ""


def test_pull_keeps_the_newest_14(backup, live, folder, server):
    for day in range(10, 24):
        (folder / name(day)).write_bytes(live.read_bytes())
    server.update({name(day): live.read_bytes() for day in range(10)})
    backup.pull("user@server", folder)

    assert len(backup.copies(folder)) == 14
    assert set(server) <= set(backup.copies(folder))


def test_wiped_server_does_not_wipe_the_mac(backup, live, folder, server):
    (folder / name(1)).write_bytes(live.read_bytes())
    before = backup.copies(folder)

    with pytest.raises(backup.BackupError, match="no backups"):
        backup.pull("user@server", folder)
    assert backup.copies(folder) == before


@pytest.mark.parametrize(
    "damage",
    [lambda data: b"", lambda data: data[:20000], lambda data: b"html" * 500],
    ids=["empty", "truncated", "junk"],
)
def test_pull_keeps_good_copies_and_refuses_bad_ones(backup, live, folder, server, damage):
    good, bad = name(1), name()
    server.update({bad: damage(live.read_bytes()), good: live.read_bytes()})

    with pytest.raises(backup.BackupError, match="couldn't fetch"):
        backup.pull("user@server", folder)
    assert [path.name for path in folder.iterdir()] == [good]


def test_pull_says_when_the_server_has_stopped_making_backups(backup, live, folder, server):
    server[name(3)] = live.read_bytes()

    with pytest.raises(backup.BackupError, match="hasn't made a backup"):
        backup.pull("user@server", folder)


@pytest.mark.parametrize("failure", ["no network", "timeout"])
def test_pull_waits_for_the_network_after_waking(backup, live, folder, server, monkeypatch, failure):
    server[name()] = live.read_bytes()
    answer, asked = backup.ask_server, []

    def flaky(*args):
        asked.append(args)
        if len(asked) < 3:
            raise backup.BackupError(failure) if failure == "no network" else subprocess.TimeoutExpired("ssh", 1)
        return answer(*args)

    monkeypatch.setattr(backup, "ask_server", flaky)
    backup.pull("user@server", folder)

    assert backup.copies(folder) == list(server)
