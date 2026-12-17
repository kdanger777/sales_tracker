# Sales Tracker

A door-to-door lead tracker for one person, used on an iPhone: Flask, SQLite and plain JavaScript.

## Follow the plan

`NEXT_STEPS.md` is the plan and the source of truth for where things are.

- **At the start of a session,** read it from the top down to "Self-hosting", and check `git status` and the branch against its "Where things are" table. Say if they disagree.
- **Choosing work:** unless asked for something else, take the first unchecked item in "Plan". If it needs the user, such as the phone or the server, say so and offer the next one that doesn't.
- **Don't settle anything under "To decide"** or reopen anything under "Decided" without asking.
- **Before changing a feature,** read its section further down that file.
- **When work finishes,** update it in the same commit: tick the item, fix the table, record decisions and gaps. Tick only what was really checked: a test on the Mac isn't a check on the phone.

## Rules

- **Real data:** never test against `instance/` or `data/`. Use temporary databases or copies. `seed_data.py` erases the local database, so ask first.
- **Every tap counts:** save it on the phone before sending, and remove it only when the server confirms it. Repeats must count once.
- **One device per shift:** never let a shift be worked by its number, or give its random ID to another device.
- **No migrations:** `create_all()` can't add columns, so add a table instead.
- **OpenStreetMap:** no tiles for maps nobody is viewing, none in bulk, none real in tests. Keep the credit.

## Commands

```bash
source sales_env/bin/activate
flask --app app run --debug --host 127.0.0.1 --port 5007
pytest -m "not e2e"               # server tests, seconds
pytest tests/e2e/test_<area>.py   # one area in the browser
caffeinate -i pytest              # everything, about 10 minutes
```

While working, run only the affected tests. Run everything once, before committing code, and never two suites at once.
