# Next steps

The goal is to use the app on a real phone while out selling. The login and safety checks are in `main`. Nothing is online yet.

## What to do next

1. **Pick a host.** It needs HTTPS, support for the `Dockerfile`, and permanent storage mounted at `/app/data`. Without that storage, leads are lost on restart. The container runs as user 5678, which must be able to write there.
2. **Test the Docker image.** It hasn't been built since the `Dockerfile` changed.
3. **Put it online** with `APP_PASSWORD` (12+ characters) and `SECRET_KEY` (32+ characters) set in the host's settings, never in git. Don't set `LOCAL_DEV` there. Make a key with `python -c "import secrets; print(secrets.token_hex(32))"`.
4. **Set up backups** of the live database, and test restoring one.
5. **Handle weak signal.** A lead that fails to save shows an error and has to be tapped again. It should be kept on the phone and sent later.

## Smart insights

The code is `static/js/insights.js`, and its tests are in `tests/e2e/test_insights.py`. It covers weekdays, hours, fading within a shift, the two-week trend, the daily goal, and when the active shift is likely to reach it.

- A pattern is only named if chance would rarely produce it. On random data, about 18% of datasets still show one. `chanceLimit` in `INSIGHT_RULES` makes it bolder or more careful.
- Findings from fewer than five shifts say "Early sign".
- Keep the seed data random. Don't shape it to suit the insights.

## Setting up

The pinned versions need Python 3.10 or newer; Docker and `sales_env` use 3.11.

```bash
uv venv --python 3.11 sales_env
source sales_env/bin/activate
uv pip install -r requirements-dev.txt
playwright install chromium
```

Create a file called `.env` containing `LOCAL_DEV=1`. It marks this as your own computer, so no password is needed and only this computer can connect. Without it, the app won't start unless a password and secret key are set.

To replace everything in the local database with fake data:

```bash
python seed_data.py
```

It refuses to run without `LOCAL_DEV=1`, so it can't wipe the live database by accident.

## Running the tests

```bash
pytest                  # everything, about 2 minutes
pytest -m "not e2e"     # skip the browser tests, about 2 seconds
```

## Running the app

```bash
flask --app app run --debug --host 127.0.0.1 --port 5007
```

Code changes load by themselves, so just refresh the page.
