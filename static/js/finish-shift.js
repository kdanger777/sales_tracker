// The loading screen after a shift ends. It waits for the last locations, makes the map, then
// opens the finished card. The shift is already saved, so giving up early loses nothing: the
// map is made when its card is next looked at.
//
// Uses outbox.js, shift-map.js, shift-cards.js, and loadStats() from index.html.

const MAX_LOCATION_WAIT_MS = 20000; // A reading can take 15 seconds
const MAX_SEND_WAIT_MS = 15000;     // One stuck request takes 10 seconds to give up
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

let finishingShift = null; // Its key, while the loading screen is up

async function finishShift(shiftKey) {
    finishingShift = shiftKey;
    const screen = document.getElementById('finishing-screen');
    const step = document.getElementById('finishing-step');
    const screenLock = keepScreenOn();
    step.textContent = 'Getting your final location';
    screen.showModal();
    try {
        await atMost(MAX_LOCATION_WAIT_MS, locationsSettled(shiftKey));

        step.textContent = 'Sending your shift';
        await atMost(MAX_SEND_WAIT_MS, sendWaiting());
        const shiftId = savedShift(shiftKey)?.id;
        // Without everything there's no card yet. The page says what's waiting.
        if (!shiftId || unsentItems().some(item => item.shift === shiftKey)) return;

        step.textContent = 'Drawing your map';
        const statsLoaded = loadStats(); // After the locations, so the card counts them
        await atMost(MAX_MAP_WAIT_MS, ensureShiftMap(shiftId).catch(error => console.warn('No map yet:', error)));
        await atMost(MAX_STATS_WAIT_MS, statsLoaded);
    } finally {
        finishingShift = null;
        screen.close();
        screenLock.then(lock => lock && lock.release());
    }
    document.getElementById('past-shifts').scrollIntoView({ block: 'start', behavior: 'instant' });
}

// Escape would close it before the map is done
document.getElementById('finishing-screen').addEventListener('cancel', event => event.preventDefault());
