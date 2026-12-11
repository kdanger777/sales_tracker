# Next steps

The test suite and bug fixes are merged into `main`, and the local `sales_env` is on Python 3.11.

## Work on the smart insights

Double-click duplicates and small sample sizes are fine as they are. The code is `generateSmartInsights` in `templates/index.html`.

- **Sparse results:** on fresh seed data, the insights mostly said "Keep collecting data" and gave no recommendations at all. Start here. A weekday or start hour needs at least two shifts to count, and `seed_data.py` only creates five completed shifts.
- **Seed data:** `seed_data.py` says it creates at most one shift per day, but it can put two on the same day. Fix that and seed several weeks of shifts before changing the insight thresholds.
- **Shift start times only:** the hour-based insights use when a shift started, not when each lead came in, so the "most effective" hour may not match the hourly chart.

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
