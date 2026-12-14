// The loading screen after a shift ends. It waits for the last locations, makes the map, then
// opens the finished card. The shift is already saved, so giving up early loses nothing: the
// map is made when its card is next looked at.
//
// Uses shift-map.js, shift-cards.js, and loadStats() from index.html.

const MAX_LOCATION_WAIT_MS = 20000; // A reading can take 15 seconds, then it has to be sent
const MAX_MAP_WAIT_MS = 20000;
const MAX_STATS_WAIT_MS = 3000;

const atMost = (ms, work) => Promise.race([work, new Promise(resolve => setTimeout(resolve, ms))]);

// Stops the phone locking by itself. Not every phone supports it, and it's only a nicety.
async function keepScreenOn() {
    try {
        return await navigator.wakeLock.request('screen');
    } catch {
        return null;
    }
}

async function finishShift(shiftId) {
    const screen = document.getElementById('finishing-screen');
    const step = document.getElementById('finishing-step');
    const screenLock = keepScreenOn();
    step.textContent = 'Getting your final location';
    screen.showModal();
    try {
        await atMost(MAX_LOCATION_WAIT_MS, locationsSettled(shiftId));

        step.textContent = 'Drawing your map';
        const statsLoaded = loadStats(); // After the locations, so the card counts them
        await atMost(MAX_MAP_WAIT_MS, ensureShiftMap(shiftId).catch(error => console.warn('No map yet:', error)));
        await atMost(MAX_STATS_WAIT_MS, statsLoaded);
    } finally {
        screen.close();
        screenLock.then(lock => lock && lock.release());
    }
    document.getElementById('past-shifts').scrollIntoView({ block: 'start', behavior: 'instant' });
}

// Escape would close it before the map is done
document.getElementById('finishing-screen').addEventListener('cancel', event => event.preventDefault());
