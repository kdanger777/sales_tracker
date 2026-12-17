// Keeps every tap on the phone until the server confirms it, and sends them in order.
//
// Two kinds of entry are kept in localStorage, which saves before the tap's handler returns:
//   outbox:<id>   one thing to send. Each has its own entry, so two tabs can't overwrite each other's.
//   shift:<key>   a shift this phone started. The key is its random ID, which begins with the
//                 device's own and is what lets this phone, and no other, work the shift.
// Only a confirmation from the server removes something from the outbox.

const SEND_TIMEOUT_MS = 10000;
const RETRY_MS = 30000;
const ITEM_PREFIX = 'outbox:';
const SHIFT_PREFIX = 'shift:';
const SEND_RANK = { 'start': 0, 'lead': 1, 'lead-location': 1, 'shift-location': 1, 'end': 2 };

// Not crypto.randomUUID, which only exists over HTTPS
function newId() {
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
}

// Made on the first visit and kept, so the server can give this device back its own shift if the
// phone's copy of it is lost. It doesn't depend on the login, which can end mid-shift.
function deviceId() {
    let id = localStorage.getItem('device');
    if (!/^[0-9a-f]{16}$/.test(id || '')) {
        id = newId().slice(0, 16);
        localStorage.setItem('device', id);
    }
    return id;
}

const newShiftKey = () => deviceId() + newId().slice(0, 16);

function readStored(prefix) {
    const stored = [];
    for (let i = 0; i < localStorage.length; i++) {
        const name = localStorage.key(i);
        if (!name.startsWith(prefix)) continue;
        try {
            stored.push(JSON.parse(localStorage.getItem(name)));
        } catch (error) {
            console.warn('Unreadable entry left on the phone:', name, error);
        }
    }
    return stored;
}

const savedShifts = () => readStored(SHIFT_PREFIX);
const savedShift = key => savedShifts().find(shift => shift.key === key);
const saveShift = shift => localStorage.setItem(SHIFT_PREFIX + shift.key, JSON.stringify(shift));
const forgetShift = key => localStorage.removeItem(SHIFT_PREFIX + key);

// A shift's start, then its leads and locations, then its end
function waitingItems() {
    return readStored(ITEM_PREFIX).sort((a, b) =>
        a.shiftStart - b.shiftStart
        || a.shift.localeCompare(b.shift)
        || SEND_RANK[a.type] - SEND_RANK[b.type]
        || a.queued - b.queued);
}

let lastQueued = 0;

// Throws if the phone can't save it, so the caller never counts a tap that isn't kept
function queueItem(type, shift, url, body) {
    lastQueued = Math.max(Date.now(), lastQueued + 1);
    const item = { id: newId(), type, shift: shift.key, shiftStart: shift.start, queued: lastQueued, url, body };
    localStorage.setItem(ITEM_PREFIX + item.id, JSON.stringify(item));
    return item;
}

// Resolves with the status and JSON body. Rejects if there's no answer in time.
async function requestJson(url, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), SEND_TIMEOUT_MS);
    try {
        const response = await fetch(url, { ...options, cache: 'no-store', signal: controller.signal });
        const text = await response.text();
        let data = null;
        try {
            data = JSON.parse(text);
        } catch {
            // Not from the app: a proxy's error page, or a Wi-Fi sign-in page
        }
        return { status: response.status, data };
    } finally {
        clearTimeout(timeout);
    }
}

// 'saved', 'refused', 'signed-out', or 'retry' when the answer can't be trusted to be the app's
function readAnswer(item, { status, data }) {
    if (status === 401) return 'signed-out';
    if (!data) return 'retry';
    if (status === 200 || status === 201) {
        return data.shift_id !== undefined || data.lead_id !== undefined ? 'saved' : 'retry';
    }
    if (!data.error) return 'retry';
    if (status === 409 && item.type.endsWith('location')) return 'saved'; // It's already there
    return [400, 404, 409].includes(status) ? 'refused' : 'retry';
}

// What the server wouldn't take. It stays on the phone and is tried again when the app reopens,
// without holding up everything behind it.
const refusedItems = new Map();

const unsentItems = () => waitingItems().filter(item => !refusedItems.has(item.id));

let sending = null;
let sendAgain = false;

// Sends until nothing is left or the server can't be reached. Asking again while it runs waits
// for the same run, which tries once more if it had stopped.
function sendWaiting() {
    if (sending) {
        sendAgain = true;
        return sending;
    }
    sending = (async () => {
        do {
            sendAgain = false;
            await sendInOrder();
        } while (sendAgain);
    })().finally(() => { sending = null; });
    return sending;
}

async function sendInOrder() {
    for (;;) {
        const item = unsentItems()[0];
        if (!item) return;

        let answer;
        try {
            answer = await requestJson(item.url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(item.body)
            });
        } catch (error) {
            console.warn('Not sent yet:', item.type, error);
            return;
        }

        const result = readAnswer(item, answer);
        if (result === 'signed-out') {
            document.dispatchEvent(new CustomEvent('outbox:signed-out'));
            return;
        }
        if (result === 'retry') {
            console.warn('Not sent yet:', item.type, answer.status);
            return;
        }
        if (result === 'refused') {
            refusedItems.set(item.id, answer.data.error);
        } else {
            const shift = savedShift(item.shift);
            if (shift && answer.data.shift_id && shift.id !== answer.data.shift_id) {
                saveShift({ ...shift, id: answer.data.shift_id });
            }
            localStorage.removeItem(ITEM_PREFIX + item.id);
        }
        document.dispatchEvent(new CustomEvent('outbox:changed', { detail: { item, result } }));
    }
}

const listed = parts => (parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0]);

function describeItems(items) {
    const count = (...types) => items.filter(item => types.includes(item.type)).length;
    const several = (total, one, many) => (total === 1 ? one : `${total} ${many}`);
    const parts = [];
    if (count('lead')) parts.push(several(count('lead'), '1 lead', 'leads'));
    if (count('start')) parts.push(several(count('start'), 'a shift start', 'shift starts'));
    if (count('end')) parts.push(several(count('end'), 'a shift end', 'shift ends'));
    // Locations are only mentioned alone, or every lead would be listed twice
    if (!parts.length && items.length) parts.push(several(items.length, '1 location', 'locations'));
    return listed(parts);
}
