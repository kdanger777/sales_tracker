# Next steps

The goal is to use the app on a real phone while out selling. One person uses it.

## Start here next session

1. **Do [step 2](#2-put-the-app-online), on a new branch from `main`.** Its first two items only need the Mac, with Docker Desktop open. The rest takes the server and the iPhone.

## Where things are

As of 2026-12-17:

| Part | State | Where |
| --- | --- | --- |
| Shifts, leads, cards, maps, insights, login | Done, checked on an iPhone | `main`, on GitHub |
| Working without signal | Done, check C passed on an iPhone, B cut short | `main`, on GitHub |
| One device per shift | Done, check A passed on an iPhone | `main`, on GitHub |
| Docker image | Last tested 2026-12-11, so out of date | |
| Server | Not set up | |
| Backups | Not set up | |

**Known gap: a force-quit can lose the last taps made without signal.** The browser writes `localStorage` to disk a moment after the tap. In a few runs, killing the browser right after a tap lost it in Safari's engine at 0 seconds once in two tries (never at 1 or 6), and in Chromium at 0 and 1 seconds (not at 6). Quitting normally hasn't been tested. On an iPhone on 2026-12-17, one force-quit kept its lead, which is too few to close the gap ([check B](#1-check-the-branch-on-the-phone-then-merge-it)).

The same delay applies to a new install's device ID. In Chromium, force-quitting right after the very first Start on a new install left the phone seeing its shift as another device's, where "End it from here" is the way out. An install opened 8 seconds earlier got its shift back, as did Safari's engine both times.

## Plan

Do these in order.

### 1. Check the branch on the phone, then merge it

No server is needed: the Mac plays the server, with a throwaway database.

**Set up**

1. On the Mac, in a terminal in the repo:

   ```bash
   git switch work-without-signal
   rm -f "$TMPDIR/phone-test.db"
   DATABASE_URL="sqlite:///$TMPDIR/phone-test.db" caffeinate -i sales_env/bin/flask --app app run --host 127.0.0.1 --port 5007
   ```

   Don't add `--debug`: the phone's route to it would expose the debugger.
2. In a second terminal, run `tailscale serve 5007`. It prints an `https://` address. Anyone on your tailnet can use the app without a password while it runs.
3. On the iPhone, with Tailscale on, open that address in Safari, add it to the home screen with "Open as Web App" on, and **use only that icon**. It has no address bar. It asks for location at the first Start: allow it.

For airplane mode, turn Wi-Fi off too. Turn it on only once the app is open, because the app can't open without signal.

**Check A: one device per shift**

- Do: double-tap Start on the phone. Then open `http://127.0.0.1:5007` on the Mac in a private window, so old development taps in a normal one can't reach the test. Keep it open for B.
- Pass: the phone's shift keeps running. The Mac says "A shift is running on another device" with "End it from here", and can't log a lead. Start Shift still shows there, but says "A new shift wasn't started."
- [x] A passed on 2026-12-17. It also showed two problems: the disabled Log New Lead looked too much like a working one, and the Mac asked for its location though no shift started.
- [x] The disabled Log New Lead, now grey, looks right on the Mac
- [x] It looks right on the phone
- [x] A passed again on 2026-12-17 after the location fix, on a reopened app, and Start on the Mac in a new private window didn't ask for location

**Check B: force-quit without signal** (the known gap)

- Do: with that shift running, turn on airplane mode, log a lead and swipe the app away at once. Turn signal back on and reopen it. Do this three times.
- Pass: every time, the phone's count goes up by one and stays, and the Mac's yellow box shows the same number after a refresh. The Mac's own Lead Counter stays at 0.
- If it fails: fix it before merging. IndexedDB with strict durability is the likely way, untested. Then do B again.
- **Cut short on 2026-12-17, by decision, so not ticked and not to be repeated.** Round 1 passed: the lead arrived when the app reopened. In round 2 the lead arrived, but the server's log showed no reopening before it, so it may not have tested a force-quit. Round 3 wasn't run.

**Check C: a whole shift without signal**

- Do: end the shift from A, and wait for "Making your shift card" to close. Turn on airplane mode. Start ("Start anyway"), log two leads a minute apart, lock the phone for a minute, then End ("End anyway"). Note the times, then turn signal back on with the app open.
- Pass: the timer was right after the lock. "Waiting to send" shows, then clears. The card has two leads and a map. Its back has the start and end you noted (not when the signal returned) and a max gap of about a minute.
- [x] C passed on 2026-12-17

**Check D: the wait on a bad connection** (to make a decision, so there's no pass or fail)

- Do: press Ctrl-Z in the first terminal, which leaves requests hanging. Tap Start on the phone and wait for "anyway?", up to 10 seconds, then Cancel. Type `fg` to resume. Start a shift and do the same with End.
- Decide: is that wait acceptable? If not, how long should it be? Move the answer to [Decided](#decided).
- **Skipped on 2026-12-17, by decision, so not ticked and not to be run:** the 10-second wait stays. It was never tried on the phone.

**Finish**

- [x] End any shift, check nothing is waiting to send, then press Ctrl-C in both terminals.
- [x] Record the results here and in "Where things are", and commit. If code changed, repeat the checks it affects and run all the tests first.
- [x] Ask before pushing, then merge and push: `git switch main && git merge --ff-only work-without-signal && git push origin main`. If `--ff-only` refuses, `main` has moved: merge it into the branch, run the tests, then try again. Afterwards, remove item 1 of "Start here next session" and point it at step 2.

The server will have a different address, so it needs its own home-screen icon. Delete this test one then.

### 2. Put the app online

- [ ] Add `.claude/` to `.dockerignore`, or it's copied into the image.
- [ ] Rebuild the image and try it on the Mac, on a throwaway data folder: it refuses to start without a password, the login works, and a shift with a lead survives a restart. Then update [The Docker image](#the-docker-image).
- [ ] At the server, follow [Self-hosting](#self-hosting).
- [ ] On the phone, **with Wi-Fi off**: the address opens over HTTPS and the password works.
- [ ] A short test shift with two leads saves, its card shows the right map, and it's still there after the server restarts.
- [ ] Run the [phone tests for opening without signal](#on-hold-should-the-app-open-with-no-signal).
- [ ] Before real use, remove the test shifts, because the app can't delete them: check the phone has nothing waiting to send, stop the app, delete `data/sales_tracker.db` and start it again.

### 3. Back up the live database

Do this before relying on the app for real leads. Everything is in one file, `data/sales_tracker.db`, including the saved maps.

- [ ] Make a copy every night with SQLite's own backup feature. Copying the file directly while the app is writing can give a broken copy.
- [ ] Keep the last 14 copies on the server, and a second copy on the Mac, sent over Tailscale. A copy on the same disk is lost with it. The Mac sleeps when idle, so it should catch up when it wakes.
- [ ] Restore one into a separate folder, start the app on it, and check the shifts and maps are there. It isn't done until this works.

### 4. Smaller fixes

- [ ] **The page is heavy on a weak signal.** It downloads about 1 MB of Plotly (3.5 MB unpacked) from another company's server before showing anything. Load it after the buttons work, from a fixed version kept in `static/vendor/`, and keep Bootstrap there too. The browser tests would stop downloading it every time.
- [ ] **Signing out without signal leaves the app**, which can't open again until the signal returns.
- [ ] **Refused items are only tried again when the page loads**, though the message says "when the app reopens". They also can't be cleared.
- [ ] **`static/js/main.js` is unused.** Delete it.
- [ ] **The timer can skip a second when a lead is logged** (seen on 2026-12-17, new with working without signal). The time saved is right. Only the display jumps. The tap redraws the charts (up to 0.38 seconds in the test), and the timer ticks at whatever point in the second the shift was shown, so a tick due late in a second gets pushed into the next. In Chromium at a quarter and an eighth of the CPU speed, 4 of 40 taps skipped, all with ticks 0.9 seconds or later into the second. None of the 20 at full speed did, and nor did any run without taps. Likely fix, untested: time each tick for just after the second changes. Then check it on the iPhone.
- [ ] **A card's text reverses for a moment as it flips** (seen on 2026-12-17). The flip code predates working without signal. The likely cause: the sides swap at 0.2 seconds, half the time, but the turn's default `ease` timing is edge-on at 0.12. For those 0.08 seconds Safari can show the old side mirrored. An `ease-in-out` turn is edge-on at 0.2 in Chromium, so try that, then check both directions on the iPhone.

## To decide

Nothing at the moment.

## Decided

| Date | Decision |
| --- | --- |
| 2026-12-14 | The second backup copy goes on the Mac |
| 2026-12-14 | Starting and ending a shift work without signal, after an "are you sure" message |
| 2026-12-16 | One person uses the app. Several would need accounts, so plan those before adding anyone |
| 2026-12-16 | A shift works only on the [device that started it](#one-device-per-shift) |
| 2026-12-17 | Log New Lead is grey when it can't be used, not faded blue |
| 2026-12-17 | While the yellow box shows, Start doesn't ask for [location](#locations) until the shift goes ahead or "anyway?" appears |
| 2026-12-17 | Check B doesn't need finishing, and its known gap doesn't hold up the merge |
| 2026-12-17 | The wait on Start and End stays at up to 10 seconds for now, to be judged on real shifts |

## On hold: should the app open with no signal?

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

**Build it if** test 1, 2 or 3 fails, or test 4 counts even one. **Otherwise drop it.**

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
- An end is never before the shift's last lead.
- Anything that changes a finished shift's path deletes its map. A map drawn from an older path is refused, using the path's `revision`.
- Times come from the phone's clock.
- Safari and the home-screen app each have their own queue, so always use the home-screen app.
- Code from before 2026-12-16 can read the newer database, but don't run its `seed_data.py` on one: it doesn't clear the ID tables, and SQLite reuses the numbers.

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
  - If the box shows and the connection hangs, "anyway?" takes 10 seconds, leaving 5 for the reading. In a test, readings taking 1 and 3 seconds were kept and one taking 7 was lost. A shorter wait would narrow this.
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
- Each side is hidden with `visibility` at half the flip's time, which isn't yet half the turn ([known glitch](#4-smaller-fixes)). `backface-visibility` alone showed the back mirrored on the front in Safari's engine.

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
