# Next steps

The test suite and bug fixes are merged into `main`, and the local `sales_env` is on Python 3.11.

## Work on the smart insights

The code is `static/js/insights.js`, and its tests are in `tests/e2e/test_insights.py`. Weekday, hour, trend and goal insights are done. A pattern is only named if chance would rarely produce it, and findings from fewer than five shifts say "Early sign".

Still to do:

- **Fading:** whether leads slow down between the start and end of a shift.
- **Today's pace:** when the active shift is likely to reach the daily goal.

Keep the seed data random. Don't shape it to suit the insights.

## Setting up

The pinned versions need Python 3.10 or newer; Docker and `sales_env` use 3.11.

```bash
uv venv --python 3.11 sales_env
source sales_env/bin/activate
uv pip install -r requirements-dev.txt
playwright install chromium
```

To replace everything in the configured database with fake data:

```bash
python seed_data.py
```

## Running the tests

```bash
pytest                  # everything, about 2 minutes
pytest -m "not e2e"     # skip the browser tests, about 2 seconds
```

## Running the app

`python app.py` listens on all network interfaces, and `/admin/db` has no login. To keep it local:

```bash
flask --app app run --host 127.0.0.1 --port 5007
```
