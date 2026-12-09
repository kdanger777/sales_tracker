# Next steps

All work so far is on the `add-test-suite` branch, which is on GitHub. `main` doesn't have it yet.

## 1. Push anything still local

```bash
git push
```

## 2. Merge into `main`

Merging deletes `sales_env/`, `venv/` and `instance/sales_tracker.db` from disk, because they're no longer tracked. The database is fake, so it doesn't need a backup. To merge and rebuild the environment:

```bash
deactivate
git switch main
git merge add-test-suite
rm -rf sales_env venv
uv venv --python 3.11 sales_env
source sales_env/bin/activate
uv pip install -r requirements-dev.txt
playwright install chromium
```

Once the environment is on Python 3.11, the `python_version < "3.10"` lines in `requirements.txt` and `requirements-dev.txt` can be removed, along with the header comment in `requirements.txt` that explains them.

## 3. Reseed the database

The current database still has the old hours, so the insights will say 4am until it's replaced. This wipes the configured database, or creates a fresh one after the merge above:

```bash
python seed_data.py
```

## 4. Check everything still works

```bash
pytest                  # everything, about 2 minutes
pytest -m "not e2e"     # skip the browser tests, about 2 seconds
```

## 5. Work on the smart insights

Double-click duplicates and small sample sizes are fine as they are. The code is `generateSmartInsights` in `templates/index.html`.

- **Sparse results:** on fresh seed data, the insights mostly said "Keep collecting data" and gave no recommendations at all. Start here.
- **Shift start times only:** the hour-based insights use when a shift started, not when each lead came in, so the "most effective" hour may not match the hourly chart.

## Running the app

`python app.py` listens on all network interfaces, and `/admin/db` has no login. To keep it local:

```bash
flask --app app run --host 127.0.0.1 --port 5007
```
