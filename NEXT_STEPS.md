# Next steps

The goal is to use the app on a real phone while out selling. The login and safety checks are in `main`. Nothing is online yet.

## What to do next

1. **Set up the home server** (see [Self-hosting](#self-hosting)): Docker and Tailscale on the server, Tailscale on the phone.
2. **Put it online** with `docker compose`, then `tailscale serve` for HTTPS.
3. **Set up backups** of the live database, and test restoring one.
4. **Handle weak signal.** A lead that fails to save shows an error and has to be tapped again. It should be kept on the phone and sent later, along with its location.
5. **Show each shift's path** on a map, from the stored lead locations. Seed data will need random locations too.

## Self-hosting

The app runs on an always-on Linux server at home. The phone reaches it over Tailscale, a private network between your own devices. Nothing is opened to the internet, and Tailscale provides the HTTPS the login cookie needs.

Run exactly one copy of the app. The database is a single SQLite file, and wrong password guesses are counted in memory.

### Once

1. On the server, install Docker with the compose plugin, and Tailscale. Run `sudo tailscale up` and sign in.
2. In the Tailscale admin console, under DNS, turn on MagicDNS and HTTPS Certificates.
3. Install the Tailscale app on the phone and sign in to the same account.

### Put it online

```bash
git clone https://github.com/kdanger777/sales_tracker.git
cd sales_tracker

# The password and key live in .env, which git ignores. Never put LOCAL_DEV=1 here.
read -rsp "Password (12+ characters): " pw; echo
printf 'APP_PASSWORD=%s\nSECRET_KEY=%s\n' "$pw" "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" > .env
chmod 600 .env

docker compose up -d --build
sudo tailscale serve --bg 8000
```

`tailscale serve` prints the address, something like `https://server-name.tailnet-name.ts.net`. Open it on the phone and add it to the home screen.

The app restarts by itself after a crash or a reboot, as long as Docker starts at boot (`sudo systemctl enable docker`). Leads are stored in `data/` inside the repo folder.

### Update

```bash
git pull && docker compose up -d --build
```

Changing `APP_PASSWORD` signs every device out.

## The Docker image

`docker-entrypoint.sh` starts as root only to give `/app/data` to the app's user (5678), because hosts usually mount storage there owned by root. Then it drops root. If the database can't be opened, the app refuses to start rather than failing every save.

Tested on 2026-12-11: it refuses to start without the password and key, the login works, leads save, and they survive restarts and a fresh container on the same storage, including root-owned storage.

## Lead locations

Each lead is saved first. The page then asks the phone for a fresh location and sends it to `POST /api/lead/<id>/location`, which stores it in the `lead_location` table: latitude, longitude, accuracy in metres, and when the phone took the reading. The page uses only a reading taken at most 10 seconds before the tap, so a lead is never placed at an earlier door. It checks each reading's own time because iOS Safari hands back old cached readings even when asked not to (seen on an iPhone on 2026-12-11). If location is off or no reading arrives within 15 seconds, the lead keeps no location and a note under the button says so. The permission prompt appears when a shift starts.

`lead_location` is its own table because `create_all()` adds new tables to an existing database but never adds columns, and there are no migrations. Points with a large accuracy, such as readings based on cell towers, are vague, and the path display should skip or soften them.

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
