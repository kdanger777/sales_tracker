// The full-screen map, opened from the icon on a card's map. Unlike the saved picture it can be
// dragged and zoomed, its leads are numbered, and tapping a point says when it happened.
//
// Leaflet loads the first time a map is opened, so the main screen stays light. Uses apiFetch()
// from index.html and clockTime() from shift-cards.js.

const fullMapScreen = document.getElementById('full-map-screen');
const fullMapMessage = document.getElementById('full-map-message');
let leafletLoading = null;
let fullMap = null;
let fullMapOpening = 0; // Counts openings, so a slow answer for a closed map is ignored

function loadLeaflet() {
    if (!leafletLoading) {
        const { leafletCss, leafletJs } = fullMapScreen.dataset;
        const loaded = element => new Promise((resolve, reject) => {
            element.onload = resolve;
            element.onerror = () => { element.remove(); reject(new Error('Leaflet failed to load')); };
            document.head.append(element);
        });
        const style = Object.assign(document.createElement('link'), { rel: 'stylesheet', href: leafletCss });
        const script = Object.assign(document.createElement('script'), { src: leafletJs });
        leafletLoading = Promise.all([loaded(style), loaded(script)]);
        leafletLoading.catch(() => { leafletLoading = null; }); // Opening again retries
    }
    return leafletLoading;
}

function pointLabel(point) {
    const name = { start: 'Shift started', lead: `Lead ${point.number}`, end: 'Shift ended' }[point.kind];
    return `${name} · ${clockTime(new Date(point.time))}${point.vague ? ' · rough location' : ''}`;
}

function drawFullMap(points) {
    const position = point => [point.latitude, point.longitude];
    const precise = points.filter(point => !point.vague);

    fullMap = L.map('full-map');
    fullMap.attributionControl.setPrefix(false);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        // A new tab, because the app has no back button when opened from the home screen
        attribution: '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>'
    }).addTo(fullMap);
    fullMap.fitBounds((precise.length > 0 ? precise : points).map(position), { padding: [40, 40], maxZoom: 17 });

    // As on the card, vague points are faded and the line skips them
    points.forEach(point => L.circle(position(point), {
        radius: point.accuracy, weight: 1, opacity: 0.3, fillOpacity: point.vague ? 0.04 : 0.1,
        interactive: false, className: 'full-map-accuracy'
    }).addTo(fullMap));
    L.polyline(precise.map(position), { color: '#0d6efd', weight: 3, interactive: false, className: 'full-map-line' })
        .addTo(fullMap);

    points.forEach(point => {
        const label = pointLabel(point);
        L.marker(position(point), {
            icon: L.divIcon({
                className: `full-map-point ${point.kind}${point.vague ? ' vague' : ''}`,
                html: point.kind === 'lead' ? String(point.number) : '',
                iconSize: [28, 28]
            }),
            title: label,
            zIndexOffset: point.kind === 'lead' ? 0 : 1000 // A lead at the same door doesn't cover the start or end
        }).bindPopup(label).addTo(fullMap);
    });
}

async function openFullMap(shiftId) {
    const opening = ++fullMapOpening;
    fullMapMessage.textContent = 'Loading map…';
    fullMapMessage.hidden = false;
    fullMapScreen.showModal();
    history.pushState({ fullMap: true }, ''); // So the phone's back gesture closes the map, not the app
    try {
        const [response] = await Promise.all([apiFetch(`/api/shift/${shiftId}/path`), loadLeaflet()]);
        if (!response.ok) throw new Error(`Path not loaded: ${response.status}`);
        const { points } = await response.json();
        if (opening !== fullMapOpening || !fullMapScreen.open) return;
        drawFullMap(points);
        fullMapMessage.hidden = true;
    } catch (error) {
        console.warn('Full map not shown:', error);
        if (opening === fullMapOpening) {
            fullMapMessage.textContent = "Couldn't load the map. Close it and try again when you have signal.";
        }
    }
}

document.getElementById('close-full-map-btn').addEventListener('click', () => fullMapScreen.close());

// Runs however it was closed: the button, Escape or going back
fullMapScreen.addEventListener('close', () => {
    if (fullMap) fullMap.remove();
    fullMap = null;
    if (history.state && history.state.fullMap) history.back();
});

window.addEventListener('popstate', () => {
    if (fullMapScreen.open) fullMapScreen.close();
});
