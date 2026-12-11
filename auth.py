"""One password for the whole app, and the checks that stop it going online unprotected."""

import hashlib
import hmac
import threading
import time
from collections import deque

from flask import abort, jsonify, redirect, render_template, request, session, url_for

MIN_PASSWORD_LENGTH = 12
MIN_SECRET_KEY_LENGTH = 32
MAX_WRONG_GUESSES = 10
GUESS_WINDOW_SECONDS = 15 * 60
LOCAL_ADDRESSES = {"127.0.0.1", "::1"}


class UnsafeConfigError(RuntimeError):
    """The app would be open to anyone who can reach it."""


def check_safe_to_start(app):
    """Refuse to run anywhere but the owner's computer without a password and secret key."""
    if app.config.get("TESTING") or app.config.get("LOCAL_DEV"):
        return
    problems = []
    if len(app.config.get("APP_PASSWORD") or "") < MIN_PASSWORD_LENGTH:
        problems.append(f"APP_PASSWORD must be set, with at least {MIN_PASSWORD_LENGTH} characters")
    if len(app.config.get("SECRET_KEY") or "") < MIN_SECRET_KEY_LENGTH:
        problems.append(f"SECRET_KEY must be set, with at least {MIN_SECRET_KEY_LENGTH} characters")
    if app.debug:
        problems.append("debug mode must be off")
    if problems:
        raise UnsafeConfigError(
            "Not starting: " + "; ".join(problems) + ". On your own computer, put LOCAL_DEV=1 in .env instead."
        )


class GuessLimiter:
    """Limits wrong guesses in total, not per address, because addresses are easy to change.

    Devices already signed in aren't affected. Counts live in memory, so run one worker.
    """

    def __init__(self):
        self._wrong = deque()
        self._lock = threading.Lock()

    def try_password(self, is_correct):
        """Returns True or False for the guess, or None if there have been too many."""
        with self._lock:
            now = time.monotonic()
            while self._wrong and now - self._wrong[0] > GUESS_WINDOW_SECONDS:
                self._wrong.popleft()
            if len(self._wrong) >= MAX_WRONG_GUESSES:
                return None
            if is_correct():
                return True
            self._wrong.append(now)
            return False


def init_auth(app):
    limiter = GuessLimiter()

    def password():
        return app.config.get("APP_PASSWORD") or ""

    def session_mark():
        # Tied to the password, so changing it signs every device out
        return hmac.new(app.config["SECRET_KEY"].encode(), password().encode(), hashlib.sha256).hexdigest()

    def signed_in():
        return hmac.compare_digest(str(session.get("signed_in", "")).encode(), session_mark().encode())

    @app.before_request
    def require_sign_in():
        if app.config.get("LOCAL_DEV") and request.remote_addr not in LOCAL_ADDRESSES:
            abort(403)
        if not password() or request.endpoint in ("login", "static") or signed_in():
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "Please sign in"}), 401
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not password() or signed_in():
            return redirect(url_for("index"))
        if request.method == "GET":
            return render_template("login.html")

        guess = request.form.get("password", "")
        result = limiter.try_password(lambda: hmac.compare_digest(guess.encode(), password().encode()))
        if result is None:
            return render_template("login.html", error="Too many wrong guesses. Try again in 15 minutes."), 429
        if not result:
            return render_template("login.html", error="That password isn't right."), 401
        session.clear()
        session.permanent = True
        session["signed_in"] = session_mark()
        return redirect(url_for("index"))

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.context_processor
    def login_state():
        return {"login_enabled": bool(password())}
