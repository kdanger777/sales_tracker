# Next steps

The goal is to use the app on a real phone while out selling. The login and safety checks are in `main`. Nothing is online yet.

## What to do next

1. **Set up the home server** (see [Self-hosting](#self-hosting)): Docker and Tailscale on the server, Tailscale on the phone.
2. **Put it online** with `docker compose`, then `tailscale serve` for HTTPS.
3. **Set up backups** of the live database, and test restoring one.
4. **Handle weak signal.** A lead that fails to save shows an error and has to be tapped again. It should be kept on the phone and sent later, along with its location.
5. **Show each shift's path** on a map. Recording where shifts start and end is done, and so are the [shift cards](#shift-cards) and their maps, including full screen. All of it is built. See [Shift path map: plan](#shift-path-map-plan).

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

## Shift cards

Each finished shift is a card in "Past Shifts" on the main screen, newest first. Swipe to move between them and tap one to flip it. The code is `static/js/shift-cards.js` and `static/css/shift-cards.css`, and its tests are in `tests/e2e/test_shift_cards.py`.

- Every stat comes from `/api/stats`. One that a shift can't support, such as the max gap with a single lead, is left out.
- Each side is hidden with `visibility` halfway through the flip. `backface-visibility` alone showed the back mirrored on the front in Safari's engine.
- Swiping, scrolling over the cards and flipping were checked on a real iPhone on 2026-12-14, and so were the maps and the loading screen.
- The shift with the most leads is gold. If several tie, they're all gold. It needs at least two shifts. Any shift with 15 or more leads, the `dailyGoal` in `index.html`, has a "Goal reached" badge.

## Shift path map: plan

Agreed on 2026-12-11. Show one finished shift at a time on a map: where it started, each lead in order, and where it ended. Points are drawn at the real coordinates the phone recorded, over the real streets. The map appears on the shift's card once it has ended, which keeps it simpler: nothing updates live during a shift. It must stay light and free.

### Choices

- **Leaflet with OpenStreetMap tiles.** Leaflet is about 42 KB compressed and needs no API key. Its files go in `static/vendor/leaflet/` at a pinned version, not a CDN, so the map doesn't depend on someone else's server.
- **OpenStreetMap's rules:** keep the "© OpenStreetMap contributors" credit (Leaflet shows it by default), and never download tiles in bulk. Light personal use like this is allowed.
- **Privacy:** coordinates never leave the server. The phone fetches map images from OpenStreetMap, so they can see roughly which area is being viewed. Hosting tiles ourselves can come later if that matters, with little code change.
- **Rejected:**
  - Plotly's map: Plotly is already loaded, but `plotly-latest` is an old frozen version and its maps are clumsy on a phone.
  - MapLibre: heavier, and needs WebGL.
  - Google or Mapbox: these need a key, cost money at volume, and would send the coordinates to a third party.
  - Dots with no map behind them: nothing to show where they are.

### Steps

1. **Done: record a location when a shift starts and when it ends.** This came first, so real shifts start collecting these points as soon as possible.
   - New table `shift_location`: `shift_id`, `kind` (`start` or `end`), latitude, longitude, accuracy in metres, and when the reading was taken. It allows one row per shift for each kind. It's a new table for the same reason as `lead_location`: `create_all()` can add tables to an existing database but not columns.
   - New endpoint `POST /api/shift/<id>/location` with `kind` in the body. It checks values the same way as the lead endpoint, through the shared `parse_location`. It also refuses a second `start` or `end` for the same shift.
   - **Start:** the page already takes a reading when a shift starts, to trigger the permission prompt. Send that reading as the start point, under the same rule: taken at most 10 seconds before the Start tap.
   - **End:** note the time of the End tap. After the shift is saved as ended, take a fresh reading and send it. It's allowed to arrive after the shift has ended, like a lead's location.
   - **When it fails:** the shift is never held up. If the phone is locked straight after ending, the end point may be lost, and the map just stops at the last lead. A shift restored after reloading the page doesn't take a new start point.
2. **Done: path endpoint** `GET /api/shift/<id>/path`:
   - returns the start, each lead in time order with its number, and the end;
   - each point has latitude, longitude, accuracy and time, which is when the shift started or ended or the lead was logged;
   - a lead keeps its number even if an earlier one has no location;
   - leads without a location are counted, so the map can say "2 of 9 leads have no location";
   - a point whose accuracy is worse than 100 m is marked `vague`.
3. **Done: Leaflet** files go in `static/vendor/leaflet/`. They're loaded only when a map is opened full screen. Add the version and licence (BSD-2) to the folder.
4. **Done: map on each shift card.** `static/js/shift-map.js` draws it, `static/js/finish-shift.js` is the loading screen and `static/js/full-map.js` is the full-screen map. See [Shift cards](#shift-cards).
   - **Drawing:** a green dot for the start, a plain dot for each lead, a dark square for the end, and a line joining them in time order. Put "© OpenStreetMap contributors" under the map.
   - **Vague points** appear faded, and the line skips them so one bad reading doesn't zigzag the path.
   - **Saved image:** the page draws the map once on a canvas, without Leaflet, and the server keeps the image in the `shift_map` table, at 100–200 KB each. The card loads fast, and a finger dragged across it swipes the cards.
   - **When a shift ends:** the shift is saved first. A loading screen then waits for the end point and any lead location still on its way, draws and saves the map, and opens the finished card. It asks the phone not to lock itself meanwhile.
   - **If that's interrupted,** the map is made the first time its card comes into view. Never make maps for cards nobody is looking at: OpenStreetMap forbids fetching tiles ahead of time.
   - **Full screen:** the icon in the map's corner opens it in Leaflet, with dragging, zooming, numbered leads, accuracy circles, and the time when a point is tapped. Only the icon opens it; tapping the rest of the map flips the card. The ✕, Escape and the phone's back gesture close it. Leaflet loads only then.
   - **Empty state:** "No locations for this shift". If only some leads have none, a line under the map says how many.
5. **Done: seed data:**
   - Give each fake shift a start point, a random walk of lead locations 20–150 m apart, and an end point.
   - Use random accuracy, mostly 5–40 m, with an occasional vague reading of several hundred metres. Leave some leads without a location.
   - This is only fake data for local testing; real shifts always use the real coordinates. Centre it on a made-up default point, not anyone's real area. Setting `SEED_CENTER=lat,lon` in `.env`, which git ignores, moves the fake paths to your own area, so they can be checked against streets you know. Keep it random, as with the insights.
6. **Tests:**
   - Unit tests for both endpoints: validation, duplicates, ordering, `vague`, and leads without a location.
   - Browser tests:
     - start and end points are stored;
     - the map draws the right number of points;
     - vague points are faded;
     - the loading screen waits for the last locations, then shows the finished card;
     - a saved map is reused, without asking for tiles again;
     - the empty state shows.
   - Tests must not download real tiles. Answer tile requests with a blank image using `page.route`; refusing them would log console errors, which the browser tests treat as failures.

### Later

- If the tile requests ever feel too revealing, host tiles locally from one file covering only the area you work in, for example with Protomaps.
- When the weak-signal work keeps unsent leads on the phone, start and end points must be kept and sent later with them. A location that arrives after its shift's map was saved must also delete that map, so it's drawn again.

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
