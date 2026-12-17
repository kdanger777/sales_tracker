// Draws a finished shift's path on OpenStreetMap once and saves it as an image on the server.
//
// Only call ensureShiftMap() for a shift the user is looking at. OpenStreetMap forbids
// fetching map tiles ahead of time. Uses outbox.js, and apiFetch() from index.html.

const MAP_WIDTH = 600;   // Twice the size it's shown at, so it's sharp on a phone
const MAP_HEIGHT = 424;
const MAP_PADDING = 50;  // Keeps the points away from the edges
const MAP_MAX_ZOOM = 17; // A single point still shows the streets around it
const TILE_SIZE = 256;
const TILE_TIMEOUT_MS = 15000;

// Where a point falls on the whole world map at this zoom, in pixels (Web Mercator)
function worldPixel(point, zoom) {
    const size = TILE_SIZE * 2 ** zoom;
    const latitude = Math.max(-85, Math.min(85, point.latitude)) * Math.PI / 180;
    return {
        x: (point.longitude + 180) / 360 * size,
        y: (1 - Math.asinh(Math.tan(latitude)) / Math.PI) / 2 * size
    };
}

// Works out the zoom, the tiles needed and where everything goes. Vague points are marked,
// but they don't affect the zoom or the line, so one bad reading can't distort the map.
function planShiftMap(points) {
    const precise = points.filter(point => !point.vague);
    const framed = precise.length > 0 ? precise : points;

    let zoom = MAP_MAX_ZOOM;
    let bounds;
    for (; ; zoom--) {
        const pixels = framed.map(point => worldPixel(point, zoom));
        const xs = pixels.map(p => p.x);
        const ys = pixels.map(p => p.y);
        bounds = { left: Math.min(...xs), right: Math.max(...xs), top: Math.min(...ys), bottom: Math.max(...ys) };
        const fits = bounds.right - bounds.left <= MAP_WIDTH - 2 * MAP_PADDING
            && bounds.bottom - bounds.top <= MAP_HEIGHT - 2 * MAP_PADDING;
        if (fits || zoom === 0) break;
    }
    const left = Math.round((bounds.left + bounds.right - MAP_WIDTH) / 2);
    const top = Math.round((bounds.top + bounds.bottom - MAP_HEIGHT) / 2);

    const tiles = [];
    const tilesAcross = 2 ** zoom;
    for (let x = Math.floor(left / TILE_SIZE); x * TILE_SIZE < left + MAP_WIDTH; x++) {
        for (let y = Math.floor(top / TILE_SIZE); y * TILE_SIZE < top + MAP_HEIGHT; y++) {
            if (y < 0 || y >= tilesAcross) continue;
            const wrappedX = (x % tilesAcross + tilesAcross) % tilesAcross;
            tiles.push({
                url: `https://tile.openstreetmap.org/${zoom}/${wrappedX}/${y}.png`,
                x: x * TILE_SIZE - left,
                y: y * TILE_SIZE - top
            });
        }
    }

    const marks = points.map(point => {
        const pixel = worldPixel(point, zoom);
        return { kind: point.kind, vague: point.vague, x: pixel.x - left, y: pixel.y - top };
    });
    return { zoom, tiles, marks, line: marks.filter(mark => !mark.vague) };
}

function loadTile(url) {
    return new Promise((resolve, reject) => {
        const image = new Image();
        const timer = setTimeout(() => {
            image.src = '';
            reject(new Error('Map tile timed out'));
        }, TILE_TIMEOUT_MS);
        image.crossOrigin = 'anonymous'; // Without this the canvas can't be saved
        image.onload = () => { clearTimeout(timer); resolve(image); };
        image.onerror = () => { clearTimeout(timer); reject(new Error('Map tile failed to load')); };
        image.src = url;
    });
}

function drawMark(context, mark) {
    context.globalAlpha = mark.vague ? 0.35 : 1;
    context.fillStyle = { start: '#198754', lead: '#0d6efd', end: '#212529' }[mark.kind];
    context.strokeStyle = '#fff';
    context.lineWidth = 3;
    context.beginPath();
    if (mark.kind === 'end') context.rect(mark.x - 12, mark.y - 12, 24, 24);
    else context.arc(mark.x, mark.y, mark.kind === 'start' ? 14 : 9, 0, 2 * Math.PI);
    context.fill();
    context.stroke();
    context.globalAlpha = 1;
}

async function drawShiftMap(points) {
    const plan = planShiftMap(points);
    // All or nothing: a map with holes in it would be saved for good
    const images = await Promise.all(plan.tiles.map(tile => loadTile(tile.url)));

    const canvas = document.createElement('canvas');
    canvas.width = MAP_WIDTH;
    canvas.height = MAP_HEIGHT;
    const context = canvas.getContext('2d');
    context.fillStyle = '#e9ecef';
    context.fillRect(0, 0, MAP_WIDTH, MAP_HEIGHT);
    plan.tiles.forEach((tile, i) => context.drawImage(images[i], tile.x, tile.y, TILE_SIZE, TILE_SIZE));

    context.strokeStyle = '#0d6efd';
    context.lineWidth = 5;
    context.lineJoin = 'round';
    context.beginPath();
    plan.line.forEach(mark => context.lineTo(mark.x, mark.y));
    context.stroke();

    // Start and end go on top, so a lead at the same door doesn't cover them
    plan.marks.filter(mark => mark.kind === 'lead').forEach(mark => drawMark(context, mark));
    plan.marks.filter(mark => mark.kind !== 'lead').forEach(mark => drawMark(context, mark));

    return new Promise((resolve, reject) => canvas.toBlob(
        blob => (blob ? resolve(blob) : reject(new Error('Map image could not be made'))), 'image/jpeg', 0.85));
}

// Locations still being read, by the shift's key on this phone. A map is saved for good, so it
// waits for them, and then for everything to be sent.
const pendingLocations = new Map();

function trackLocation(shiftKey, reading) {
    if (!pendingLocations.has(shiftKey)) pendingLocations.set(shiftKey, new Set());
    pendingLocations.get(shiftKey).add(reading);
    const done = () => pendingLocations.get(shiftKey).delete(reading);
    reading.then(done, done);
}

const locationsSettled = shiftKey => Promise.allSettled([...(pendingLocations.get(shiftKey) || [])]);
const allLocationsSettled = () => Promise.all([...pendingLocations.keys()].map(locationsSettled));
const hasPendingLocations = shiftKey => Boolean(pendingLocations.get(shiftKey)?.size);

class MapWaitingError extends Error {}

async function makeShiftMap(shiftId) {
    const shiftKey = savedShifts().find(shift => shift.id === shiftId)?.key ?? String(shiftId);
    await locationsSettled(shiftKey);
    await sendWaiting();
    if (unsentItems().some(item => item.shift === shiftKey)) throw new MapWaitingError('Not everything is sent yet');

    const response = await apiFetch(`/api/shift/${shiftId}/path`);
    if (!response.ok) throw new Error(`Path not loaded: ${response.status}`);
    const { points, revision } = await response.json();
    if (points.length === 0) return null;

    const saved = await apiFetch(`/api/shift/${shiftId}/map?revision=${revision}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'image/jpeg' },
        body: await drawShiftMap(points)
    });
    if (!saved.ok) throw new Error(`Map not saved: ${saved.status}`);
    return (await saved.json()).map_version;
}

const shiftMaps = new Map();
const mapsFinished = new Set();

// For a path that has changed. One still being made is left alone: the server refuses it if it's out of date.
function forgetShiftMap(shiftId) {
    if (mapsFinished.delete(shiftId)) shiftMaps.delete(shiftId);
}

// Resolves with the saved map's version, or null if the shift has no locations. Asking again
// while a map is being made waits for the same one. After a failure, asking again retries.
function ensureShiftMap(shiftId) {
    if (!shiftMaps.has(shiftId)) {
        const making = makeShiftMap(shiftId);
        shiftMaps.set(shiftId, making);
        making.then(() => mapsFinished.add(shiftId), () => shiftMaps.delete(shiftId));
    }
    return shiftMaps.get(shiftId);
}
