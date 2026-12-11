# Next steps

The test suite and bug fixes are merged into `main`, and the local `sales_env` is on Python 3.11.

## Work on the smart insights

Double-click duplicates and small sample sizes are fine as they are. The code is `generateSmartInsights` in `templates/index.html`.

- **Chance results:** the seed data is random with no built-in patterns, yet the insights still name "best" and "worst" days and hours. A weekday or start hour only needs two shifts to count. Don't shape the seed data to suit the insights.
- **Sparse results:** now that `seed_data.py` creates about six weeks of shifts, recommendations appeared in all 10 sample runs. "Keep collecting data" can still show when no day stands out.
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
