# Next steps

The goal is to use the app on a real phone while out selling. Everything up to the shift cards and maps is in `main` and on GitHub. Working without signal is on the local branch `work-without-signal`, not yet merged or pushed. The app isn't online yet: it has only been used on a phone through the Mac.

## Plan for next session

Do these in order. The server comes first because real shifts aren't recorded until it's running. If the server isn't ready, finish step 3, which doesn't need it.

### 1. Put the app online

This needs you at the server and the phone. Follow [Self-hosting](#self-hosting), then check on the phone, **with Wi-Fi off**:

- the address opens over HTTPS and the password works;
- a short test shift with two leads saves, and its card shows the right map;
- the shift is still there after the server restarts.

The Docker image was last tested on 2026-12-11, before the cards, maps and working without signal, so rebuild it and try it on the Mac first. Add `.claude/` to `.dockerignore` first, or it's copied into the image.

The test shift stays in the live database, because the app can't delete shifts. Before real use, check the phone has nothing waiting to send, then stop the app, delete `data/sales_tracker.db` and start it again.

### 2. Back up the live database

Do this before relying on the app for real leads. Everything is in one file, `data/sales_tracker.db`, including the saved maps.

- Make a copy every night with SQLite's own backup feature. Copying the file directly while the app is writing can give a broken copy.
- Keep the last 14 copies on the server, and a second copy on the Mac, sent over Tailscale. A copy on the same disk is lost with it. The Mac may be asleep at night, so it should catch up when it wakes.
- Restore one into a separate folder, start the app on it, and check the shifts and maps are there. It isn't done until this works.

### 3. Keep working when the signal is weak

Built on 2026-12-16 and tested only on the Mac. The aim is that **every tap counts and is never lost or counted twice**, and that a whole shift can be worked without signal. [Working without signal](#working-without-signal) says how it works.

**Known gap: a force-quit can lose the last taps made without signal.** The browser writes `localStorage` to disk a moment after the tap. Killing it right after a tap lost the tap in Safari's engine in one of two runs at 0 seconds (none at 1 or 6), and in Chromium at 0 and 1 seconds (none at 6). These were only a few runs. Quitting the browser normally hasn't been tested.

**Left to do**
- On the iPhone, opened from the home screen: start a shift, turn on airplane mode, log a lead, swipe the app away at once, then reopen it with signal. If the lead is gone, try IndexedDB with strict durability (untested).
- On the iPhone, work a whole shift in airplane mode and check its times, count and map.
- Settle the decisions below.

### To decide

- **Two shifts running at once**, when one was started without signal. For now both are kept and each is ended separately. Recommended: keep it so.
- **Leads tapped after another device ended the shift.** For now the server refuses them and the phone keeps them, marked refused, with no way to save or clear them. Recommended if only one phone is used for selling: extend the shift so they count.
- **The wait on Start and End.** They check for signal first, so on a bad connection they take up to 10 seconds before asking "anyway?", and leads can't be logged during that wait on End. Recommended: try it on the phone, then shorten it if it's annoying.

### Decided on 2026-12-14

- The second backup copy goes on the Mac.
- Starting and ending a shift work without signal, after an "are you sure" message.

### On hold: should the app open with no signal?

Once open, the app stays open when the signal drops. But it can't be opened or reloaded without signal, and an iPhone may drop it from memory after a while in the background and reload it on return. Making it open means storing the whole page on the phone. These tests decide whether that's worth building.

**Measured on 2026-12-14**, in Chrome on the Mac with a slowed connection. This is the time until the buttons work:

| Connection | First visit | Later visits |
| --- | --- | --- |
| Normal | 3.5 s | 0.9 s |
| Weak (400 kbps, 0.4 s delay) | 25 s | 1.8 s |
| Very weak (100 kbps, 1 s delay) | 96 s | 6.5 s |
| None | Doesn't open | Doesn't open |

**Phone tests.** Run these once the app is on the server, with it opened from the home screen. Start a test shift first. For tests 1 to 3, turn on airplane mode, with Wi-Fi off too, before coming back to the app. It passes if the shift is still on screen.

| Test | What to do | Result |
| --- | --- | --- |
| 1. Short lock | Lock the phone for 5 minutes | |
| 2. Long lock | Lock the phone for 30 minutes | |
| 3. Other apps | Use the camera, maps and messages for 10 minutes | |
| 4. Real shifts | Over three shifts, count the times the app wouldn't open when it was needed | |

**Build it if** test 1, 2 or 3 fails, or test 4 counts even one. **Otherwise drop it.** Tests 1 to 3 don't need step 3, so run them first: if one fails, plan this together with step 3.

### Smaller fixes

- **The page is heavy on a weak signal.** It downloads about 1 MB of Plotly from another company's server before showing anything. Load it after the buttons work, from a fixed version kept in `static/vendor/`, and keep Bootstrap there too. It also slows the browser tests, which download it every time.
- **Signing out without signal leaves the app**, which can't open again until the signal returns.
- **Refused items are only tried again when the page loads**, not when the app returns from the background, although the message says "when the app reopens".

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

## Working without signal

`static/js/outbox.js` keeps the queue and sends it. The buttons are in `templates/index.html`.

- A tap is written to `localStorage` with its time and a random ID before anything is sent. It's removed only when the app's own server confirms it, so a proxy's or Wi-Fi sign-in page doesn't count.
- Each shift goes in order: start, leads and locations, end. It retries on signal, on reopening and every 30 seconds, and gives up on a request after 10 seconds.
- Start and End ask the server before doing anything. Without an answer they ask "anyway?", so Cancel has sent nothing.
- The IDs are in `shift_client_id` and `lead_client_id`. A repeated ID returns the saved shift or lead.
- The earliest end stands, but never before the shift's last lead.
- Anything that changes a finished shift's path deletes its map. A map drawn from an older path is refused, using the path's `revision`.
- Times come from the phone's clock.
- Safari and the home-screen app each have their own queue, so always use the home-screen app.
- Code from before 2026-12-16 can read the newer database, but don't run its `seed_data.py` on one: it doesn't clear the ID tables, and SQLite reuses the numbers.

## Locations

The reading starts at the tap and is queued after it, so a tap is never held up. Closing the app before the reading arrives saves the lead without a location. Locations are in `lead_location` and `shift_location`: latitude, longitude, accuracy in metres, and when the phone took the reading.

- Only a reading taken from 10 seconds before the tap to 15 seconds after is used, so a lead is never placed at another door, even if the phone was locked meanwhile. The page checks each reading's own time because iOS Safari hands back old cached readings even when asked not to (seen on an iPhone on 2026-12-11).
- If no reading arrives within 15 seconds, or location is off, the lead or shift simply has no location.
- The permission prompt appears when a shift starts. A shift restored after reloading the page doesn't take a new start point.
- These are separate tables because `create_all()` adds new tables to an existing database but never adds columns, and there are no migrations.

## Shift cards and maps

Each finished shift is a card in "Past Shifts", newest first. Swiping, flipping, the maps and the loading screen were all checked on a real iPhone on 2026-12-14.

| File in `static/js/` | What it does |
| --- | --- |
| `shift-cards.js` | The cards, their stats and the swiping |
| `shift-map.js` | Draws a shift's map once and saves it as an image |
| `finish-shift.js` | The loading screen after a shift ends |
| `full-map.js` | The full-screen map |

**Cards**
- Stats come from `/api/stats`. One that a shift can't support, such as the max gap with a single lead, is left out.
- The shift with the most leads is gold, and ties are all gold. It needs at least two shifts. Reaching `dailyGoal` (15, in `index.html`) earns a "Goal reached" badge.
- Each side is hidden with `visibility` halfway through the flip. `backface-visibility` alone showed the back mirrored on the front in Safari's engine.

**Maps**
- The path comes from `GET /api/shift/<id>/path`. Points worse than 100 m are vague: they're faded, and the line and zoom ignore them.
- The browser draws the map on OpenStreetMap, and the server keeps the image in `shift_map`, at 100–200 KB each. It waits for every location still on its way, because the image is kept for good.
- If drawing is interrupted, it's tried again when the card next comes into view.
- Only the icon in the map's corner opens it full screen. Tapping the rest of the map flips the card.
- Leaflet 1.9.4 is in `static/vendor/leaflet/` and loads only for the full-screen map.

**OpenStreetMap's rules**
- Never fetch tiles for a map nobody is looking at, and never in bulk.
- Keep the "© OpenStreetMap contributors" credit.
- Tests must not download real tiles. `tests/e2e/conftest.py` answers those requests with a blank image.

**Privacy:** the coordinates themselves stay on the server, but OpenStreetMap can tell roughly which area is being viewed. If that ever matters, the tiles can be hosted at home, for example with Protomaps.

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

Fake routes start around Times Square. To use streets you know, add `SEED_CENTER=lat,lon` to `.env`.

It refuses to run without `LOCAL_DEV=1`, so it can't wipe the live database by accident.

## Running the tests

```bash
pytest                  # everything, about 10 minutes
pytest -m "not e2e"     # skip the browser tests, about 20 seconds
```

Run one suite at a time, and use `caffeinate -i pytest` so the Mac doesn't sleep partway through.

In Playwright's WebKit (`--browser webkit`), tests that use CDP can't run, and location tests fail because its timestamps are in microseconds. Neither is a bug in the app.

## Running the app

```bash
flask --app app run --debug --host 127.0.0.1 --port 5007
```

Code changes load by themselves, so just refresh the page.
