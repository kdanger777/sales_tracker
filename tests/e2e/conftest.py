import base64
import threading

import pytest
from werkzeug.serving import make_server

from app import create_app
from config import TestConfig
from models import db
from tests.conftest import DEVICE

# plotly-latest.min.js logs this itself on every load. Remove this allowance once
# templates/index.html pins an explicit Plotly version.
KNOWN_CONSOLE_ERROR = "WARNING: plotly-latest.min.js and plotly-latest.js are NO LONGER"


BLANK_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def tiles(request):
    """Answers map tile requests with a blank image, so tests never download real ones.
    Returns the addresses asked for."""
    asked_for = []
    if "page" in request.fixturenames:

        def answer(route):
            asked_for.append(route.request.url)
            route.fulfill(body=BLANK_PNG, content_type="image/png", headers={"Access-Control-Allow-Origin": "*"})

        request.getfixturevalue("page").route("https://tile.openstreetmap.org/**", answer)
    return asked_for


@pytest.fixture
def app(tmp_path):
    """Overrides the in-memory app: a file database handles the concurrent
    requests the page makes on load."""

    class BrowserTestConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'e2e.db'}"

    app = create_app(BrowserTestConfig)
    with app.app_context():
        assert str(tmp_path) in db.engine.url.database
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def app_url(app):
    """Serves the app on a free local port for the length of one test."""
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join()


@pytest.fixture
def own_device(page):
    """Makes the browser the device that make_shift's shifts were started on."""
    page.add_init_script(f"localStorage.setItem('device', '{DEVICE}')")


@pytest.fixture
def dialogs(page):
    """Accepts alert() dialogs and records their text."""
    messages = []

    def handle(dialog):
        messages.append(dialog.message)
        dialog.accept()

    page.on("dialog", handle)
    return messages


@pytest.fixture(autouse=True)
def no_browser_errors(request):
    """Fails any browser test that raises an uncaught error or logs console.error."""
    if "page" not in request.fixturenames:
        yield
        return
    page = request.getfixturevalue("page")
    errors = []
    page.on("pageerror", lambda error: errors.append(f"uncaught: {error}"))

    expects_401 = request.node.get_closest_marker("expects_401") is not None
    expects_failures = request.node.get_closest_marker("expects_failed_requests") is not None

    def record_console(message):
        if expects_401 and "status of 401" in message.text:
            return
        if expects_failures and "Failed to load resource" in message.text:
            return
        if message.type == "error" and not message.text.startswith(KNOWN_CONSOLE_ERROR):
            errors.append(f"console.error: {message.text}")

    page.on("console", record_console)
    yield
    assert errors == []
