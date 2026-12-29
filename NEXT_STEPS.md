# Next steps

The goal is to use the app on a real phone while out selling. One person uses it.

## Start here next session

1. If `backups` isn't merged into `main` and pushed yet, do that first, from the Mac. It doesn't change the app, so the server needs a `git pull` but no rebuild.
2. [Install the backups](#backups) on the server, then the Mac, and check a restore. This needs both computers. Without them, the next one that doesn't is in [step 5](#5-smaller-fixes).
3. Ask what `git -C ~/sales_tracker --no-pager log --oneline -1` showed on the server, if it wasn't checked. It needs `d49b326` or later for the display fixes.

**No real shifts yet:** the backups aren't installed, and [step 4](#4-start-real-use) deletes the server's database to clear the test shifts.

## Where things are

As of 2026-12-29:

| Part | State | Where |
| --- | --- | --- |
| The app, including working without signal | Works on an iPhone, including the fixes for the two [display glitches](#1-fix-the-two-display-glitches). Not tried there: a hanging connection | `main`, on GitHub |
| Docker image | Works on the Mac and the server, tested 2026-12-28 | Built from `main` |
| Server | Running the app. The phone can use it away from home, and it comes back by itself after a restart, without anyone logging in | An Acer Aspire E 17 laptop at home, on Linux Mint 21.3, in `~/sales_tracker`. Its shell is zsh, and the Mac reaches it by SSH |
| Backups | Written and tested with made-up data on Linux. Not installed, and never run on the Mac or the server | `backup/`, on `backups` until it's merged into `main` |

**Known gaps:**

- Force-quitting right after a tap without signal [can lose that tap](#the-force-quit-gap). Accepted for now.
- The app [can't be opened or reloaded without signal](#working-without-signal). It isn't being tested, and no fix is planned.
- A failed backup [only shows in a log](#if-backups-stop).

## Plan

Do these in order.

### 1. Fix the two display glitches

- [x] **The timer can skip a second when a lead is logged.** Only the display: saved times are right. Redrawing the charts held up a tick that was due late in the second. Fixed by ticking just as each second changes: in Chromium at a quarter of the CPU speed, six leads skipped up to six seconds before and none after. Checked on the iPhone on 2026-12-28.
- [x] **A card's text reverses for a moment as it flips.** The sides swap at 0.2 seconds, but with the default `ease` the card was edge-on at 0.12. Fixed with `ease-in-out`, which is edge-on at 0.2 in Chromium and in Playwright's WebKit. Checked on the iPhone on 2026-12-28.
- [x] Merge `display-glitches` into `main` and push, from the Mac. The server installs from there. This [doesn't wait for the iPhone check](#decided).

### 2. Put the app online

- [x] Add `.claude/` to `.dockerignore`, or it's copied into the image.
- [x] Rebuild the image and try it on the Mac: it refuses to start without a password, the login works, and a shift with a lead survives a restart. Use a throwaway data folder and password: `docker compose` as it stands mounts `data/`, and the Mac's `.env` has no password. Then update [The Docker image](#the-docker-image).
- [x] At the server, follow [Self-hosting](#self-hosting).
- [x] On the phone, **with Wi-Fi off**: the address opens over HTTPS and the password works. Add it to the home screen and delete the old "Sales Test" icon.
- [x] Check the two fixes from [step 1](#1-fix-the-two-display-glitches) during the test shift below, and tick them there.
- [x] A short test shift with two leads saves, its card shows the right map, and it's still there after the server restarts.

### 3. Back up the live database

Everything is in one file, `data/sales_tracker.db`, including the saved maps.

- [x] Write the [backups](#backups) and test them with made-up data, 2026-12-29. The items below need the real server and Mac.
- [ ] Make a copy every night with SQLite's own backup feature. Copying the file directly while the app is writing can give a broken copy.
- [ ] Keep the last 14 copies on the server, and a second copy on the Mac, sent over Tailscale. The Mac sleeps when idle, so it should catch up when it wakes.
- [ ] Restore one into a separate folder, start the app on it, and check the test shifts and maps are there. It isn't done until this works.

### 4. Start real use

- [ ] Remove the test shifts, because the app can't delete them: check the phone has nothing waiting to send, stop the app, delete the server's `data/sales_tracker.db` and start it again.
- [ ] Over three real shifts, ask whether the 10-second wait on Start and End was a problem.

### 5. Smaller fixes

- [ ] **The page is heavy on a weak signal.** It downloads about 1 MB of Plotly from another company's server before showing anything: a first visit took 25 seconds at 400 kbps and 96 at 100 kbps. Load it after the buttons work, from a fixed version in `static/vendor/`, and keep Bootstrap there too.
- [ ] **Signing out without signal leaves the app**, which can't open again until the signal returns.
- [ ] **Refused items are only tried again when the page loads**, though the message says "when the app reopens". They also can't be cleared.
- [ ] **`static/js/main.js` is unused.** Delete it.

## To decide

Nothing until there are results from real use.

## Decided

| Date | Decision |
| --- | --- |
| 2026-12-14 | The second backup copy goes on the Mac |
| 2026-12-14 | Starting and ending a shift work without signal, after an "are you sure" message |
| 2026-12-16 | One person uses the app. Several would need accounts, so plan those before adding anyone |
| 2026-12-16 | A shift works only on the [device that started it](#one-device-per-shift) |
| 2026-12-17 | A disabled Log New Lead is grey, not faded blue |
| 2026-12-17 | While the yellow box shows, Start [waits to ask for location](#locations) |
| 2026-12-17 | The force-quit gap is accepted for now, without more testing |
| 2026-12-17 | Start and End keep their wait of up to 10 seconds, until real shifts show it's a problem |
| 2026-12-28 | The display fixes are merged before the iPhone check, which moves to step 2 |
| 2026-12-29 | The tests for opening without signal are dropped, and it stays a known gap |

## Self-hosting

The app runs on an always-on Linux server at home. The phone reaches it over Tailscale, a private network between your own devices. Nothing is opened to the internet, and Tailscale provides the HTTPS the login cookie needs.

Run exactly one copy of the app. The database is a single SQLite file, and wrong password guesses are counted in memory.

### Once

1. On the server, install Docker with the compose plugin, and Tailscale. Run `sudo tailscale up` and sign in.
2. In the Tailscale admin console, under DNS, turn on MagicDNS and HTTPS Certificates.
3. Install the Tailscale app on the phone and sign in to the same account.
4. In the console, under Machines, turn off key expiry for the server, or it eventually drops off Tailscale until someone signs in again.
5. Stop the laptop sleeping, including with the lid closed: `sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`. Keep it plugged in.
6. For SSH from the Mac, run `sudo apt install openssh-server`.

Linux Mint 21.3 gets updates until April 2027, so upgrade it before then.

### Put it online

```bash
git clone https://github.com/kdanger777/sales_tracker.git
cd sales_tracker

# The password and key live in .env, which git ignores. Never put LOCAL_DEV=1 here.
# Use only letters, numbers and hyphens: Docker reads some symbols, such as $ and #, as instructions.
printf "Password (12+ characters): "; read -rs pw; echo   # Works in bash and zsh
printf 'APP_PASSWORD=%s\nSECRET_KEY=%s\n' "$pw" "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" > .env
chmod 600 .env

sudo docker compose up -d --build
sudo tailscale serve --bg 8000
```

`tailscale serve` prints the address, something like `https://server-name.tailnet-name.ts.net`. Open it on the phone and add it to the home screen.

The app restarts by itself after a crash or a reboot, as long as Docker starts at boot (`sudo systemctl enable docker`). Leads are stored in `data/` inside the repo folder.

### Update

```bash
git pull && sudo docker compose up -d --build
```

Changing `APP_PASSWORD` signs every device out.

## The Docker image

`docker-entrypoint.sh` starts as root only to give `/app/data` to the app's user (5678), because hosts usually mount storage there owned by root. Then it drops root. If the database can't be opened, the app refuses to start rather than failing every save.

Tested on the Mac on 2026-12-28, with throwaway storage: it refuses to start without the password and key, the login works, and a shift with a lead survives a restart.

Tested on 2026-12-11, and not repeated since: it refuses to start without the password and key, the login works, leads save, and they survive restarts and a fresh container on the same storage, including root-owned storage.

## Backups

Everything is in `backup/`, and runs outside Docker with each computer's own Python: 3.10 on the server, 3.9 on the Mac. So `backup.py` can't use anything newer than 3.9 or outside the standard library.

- **Server:** at 3:00, or at the next start if it was off, a systemd user timer copies the database with SQLite's backup feature into `~/sales_tracker_backups`. It retries every 10 minutes if that fails.
- **Mac:** at a quarter past each hour, on waking and at login, launchd fetches what's missing into `~/SalesTrackerBackups`.
- A copy is checked before it counts. Each side keeps the newest 14, and the Mac never deletes one just because the server lost it.
- The Mac's `~/.ssh/sales_backup` key has no passphrase, so it can run unattended. All it can do on the server is list and fetch backups.
- The names are in UTC.

### Install

On the server:

```bash
cd ~/sales_tracker
git pull
sh backup/install-server.sh
```

It prints the login and server names that the Mac's installer asks for. Then on the Mac, in the repo, on `main`:

```bash
sh backup/install-mac.sh
sh backup/check-restore.sh
```

The last one opens the app on a throwaway copy of the newest backup. Both installers are safe to run again, and need it after a change in `backup/`.

### Restore for real

This replaces the live database. Check the phone has nothing waiting to send, then on the server, one line at a time, with a name from the list in place of `NAME`:

```bash
cd ~/sales_tracker
ls ~/sales_tracker_backups
sudo docker compose stop
sudo mv data ../data-before-restore-$(date +%s)
mkdir data
cp ~/sales_tracker_backups/NAME data/sales_tracker.db
chmod 644 data/sales_tracker.db
sudo docker compose up -d --force-recreate
```

The `chmod` matters: backups are private, and without it the next nightly backup can't read the database.

### If backups stop

Nothing sends an alert. On the server, run `systemctl --user --no-pager status sales-backup`. On the Mac, run `tail ~/Library/Logs/sales-backup.log`, which also says when the server's newest copy is over two days old.

A database that was emptied still backs up without error, and would replace all 14 good copies in two weeks.

### What was tested

On 2026-12-29, on Linux with made-up data: the backup tests, both installers over real SSH with zsh and Python 3.10 and 3.9, backups while the app was saving, and both kinds of restore without Docker.

Not tested: systemd running the timer, launchd, macOS's own tools, Tailscale, and catching up after sleep. The rest of the test suite wasn't run for this change, which doesn't touch the app.

## Working without signal

`static/js/outbox.js` keeps the queue and sends it. The buttons are in `templates/index.html`.

- A tap is written to `localStorage` with its time and a random ID before anything is sent. It's removed only when the app's own server confirms it, so a proxy's or Wi-Fi sign-in page doesn't count.
- Each shift goes in order: start, leads and locations, end. It retries on signal, on reopening and every 30 seconds, and gives up on a request after 10 seconds.
- Start and End ask the server before doing anything. Without an answer they ask "anyway?", so Cancel has sent nothing.
- The IDs are in `shift_client_id` and `lead_client_id`. A repeated ID returns the saved shift or lead.
- An end is never before the shift's last lead.
- Anything that changes a finished shift's path deletes its map. A map drawn from an older path is refused, using the path's `revision`.
- Times come from the phone's clock.
- Safari and the home-screen app each have their own queue, so always use the home-screen app.
- The app stays open when the signal drops, but can't be opened or reloaded without it, and an iPhone may reload it after a while in the background. Fixing that would mean storing the whole page on the phone.

### The force-quit gap

The browser writes `localStorage` to disk a moment after the tap. Killing it at once lost the tap in some runs in Chromium (at up to 1 second) and Safari's engine (at 0 seconds), and never at 6 seconds. On the iPhone, the one confirmed force-quit kept its lead, which is too few to rule it out. Quitting normally hasn't been tested.

In Chromium, force-quitting right after the first Start on a new install also lost the device ID, so the phone saw its shift as another device's. "End it from here" is the way out.

If leads go missing in real use, IndexedDB with strict durability is the likely fix, untested.

## One device per shift

A shift belongs to the device that started it, not to the login, which can end mid-shift.

- Each browser makes a random device ID on its first visit, and every shift ID it makes begins with it. Working a shift takes that shift ID, never the server's number, and the server only gives the ID back to that device. That is also how a device recovers a shift whose saved copy it lost.
- Other devices see that a shift is running. With signal they can't start another. Without signal they can, and both shifts are kept, each on its own device.
- Their one action is "End it from here", for a lost or flat phone. It needs signal.
- The starting device has the final word. Its end replaces one from elsewhere, and a lead tapped after that end moves the end to the lead. Once it hears of that end, within 30 seconds with signal, it closes the shift.
- Safari, the home-screen app and each browser are separate devices. Clearing a browser's storage or removing the home-screen app makes a new one, which can only end the old one's shift.
- The active shift from `seed_data.py` has no device, so every browser shows it as another device's. End it from there to start your own.
- This stops mistakes, not intruders: anyone with the password can still end a shift.

## Locations

The reading starts at the tap, with the exception below, and is queued after it, so a tap is never held up. Closing the app before the reading arrives saves the lead without a location. Locations are in `lead_location` and `shift_location`: latitude, longitude, accuracy in metres, and when the phone took the reading.

- Only a reading taken from 10 seconds before the tap to 15 seconds after is used, so a lead is never placed at another door, even if the phone was locked meanwhile. The page checks each reading's own time because iOS Safari hands back old cached readings even when asked not to (seen on an iPhone on 2026-12-11).
- **The exception:** while the yellow box shows, Start is likely to be refused, so its reading waits until the shift goes ahead or "anyway?" appears. The 15 seconds still count from the tap. Two gaps:
  - If the other shift started before the box caught up, up to 30 seconds, a refused Start still asks for location.
  - If the box shows and the connection hangs, "anyway?" takes 10 seconds, leaving 5 for the reading. A slower reading is lost.
- If no reading arrives within 15 seconds, or location is off, the lead or shift simply has no location.
- The permission prompt appears when a shift starts. A shift restored after reloading the page doesn't take a new start point.
- These are separate tables because `create_all()` adds new tables to an existing database but never adds columns, and there are no migrations.

## Shift cards and maps

Each finished shift is a card in "Past Shifts", newest first.

| File in `static/js/` | What it does |
| --- | --- |
| `shift-cards.js` | The cards, their stats and the swiping |
| `shift-map.js` | Draws a shift's map once and saves it as an image |
| `finish-shift.js` | The loading screen after a shift ends |
| `full-map.js` | The full-screen map |

**Cards**
- Stats come from `/api/stats`. One that a shift can't support, such as the max gap with a single lead, is left out.
- The shift with the most leads is gold, and ties are all gold. It needs at least two shifts. Reaching `dailyGoal` (15, in `index.html`) earns a "Goal reached" badge.
- Each side is hidden with `visibility` at half the flip's time. The flip must stay `ease-in-out`, so that's also half the turn. `backface-visibility` alone showed the back mirrored on the front in Safari's engine.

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
pytest -m "not e2e"     # skip the browser tests, about 10 seconds
```

Run one suite at a time, and use `caffeinate -i pytest` so the Mac doesn't sleep partway through.

In Playwright's WebKit (`--browser webkit`), tests that use CDP can't run, and location tests fail because its timestamps are in microseconds. Neither is a bug in the app.

## Running the app

```bash
flask --app app run --debug --host 127.0.0.1 --port 5007
```

Code changes load by themselves, so just refresh the page.

### Trying a change on the iPhone

This uses a throwaway database. Ask before sharing it: anyone on the tailnet can use it without a password while it runs.

```bash
rm -f "$TMPDIR/phone-test.db"
DATABASE_URL="sqlite:///$TMPDIR/phone-test.db" caffeinate -i sales_env/bin/flask --app app run --host 127.0.0.1 --port 5007
tailscale serve 5007      # in a second terminal, prints the phone's address
```

- Never add `--debug` here, because the phone's route would expose the debugger. So restart it after each change.
- On the Mac, open it only in a private window, so old development taps can't be sent into the test.
- Press Ctrl-C in both terminals afterwards.
