// Past shifts as cards: swipe between them, tap one to flip it over to its stats.
//
// The stats come from /api/stats. Each map is a saved image, made by shift-map.js the first time
// it's needed, and opens full screen with full-map.js. Uses plural() and perHour() from insights.js.

const MIN_RATE_SECONDS = 300; // Below this, leads/hr is too noisy to show, as on the gauges
const MAX_HOUR_BARS = 24;     // A shift left running for days would draw unreadable bars
const MAX_HOUR_LABELS = 6;
const MAP_PAUSE_MS = 300;     // A card swiped straight past doesn't need its map made

// Made once and reused: creating one for every label is slow with hundreds of shifts
const dateFormat = options => {
    const format = new Intl.DateTimeFormat('en-US', options);
    return date => format.format(date);
};
const clockTime = dateFormat({ hour: 'numeric', minute: '2-digit' });
const hourOfDay = dateFormat({ hour: 'numeric' });
const dayThisYear = dateFormat({ weekday: 'short', month: 'short', day: 'numeric' });
const dayInOtherYear = dateFormat({ weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });

function timeSpan(ms) {
    const minutes = Math.round(ms / 60000);
    if (minutes < 1) return 'under 1 min';
    if (minutes < 60) return `${minutes} min`;
    return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function cardDate(date, now) {
    return date.getFullYear() === now.getFullYear() ? dayThisYear(date) : dayInOtherYear(date);
}

// Leads in each clock hour the shift touched, including hours with none
function hourlyLeads(start, end, leadTimes) {
    const firstHour = new Date(start);
    firstHour.setMinutes(0, 0, 0);
    const hourIndex = time => Math.floor((time - firstHour) / 3600000);
    const last = Math.max(hourIndex(end - 1), ...leadTimes.map(hourIndex), 0);
    const hours = Array.from({ length: last + 1 }, (_, i) => ({
        label: hourOfDay(new Date(firstHour.getTime() + i * 3600000)),
        leads: 0
    }));
    leadTimes.forEach(time => { hours[hourIndex(time)].leads++; });
    return hours;
}

function versusAverage(leads, average) {
    const difference = (leads - average).toFixed(1);
    if (Number(difference) === 0) return 'Same';
    return `${difference > 0 ? '+' : ''}${difference} leads`;
}

// Works out what each card says, newest shift first. A stat that a shift is too short or
// has too few leads for is left out, rather than shown as zero.
function buildShiftCards(rawShifts, now, goal) {
    const oldestFirst = [...rawShifts].sort((a, b) =>
        new Date(a.start_time) - new Date(b.start_time) || a.id - b.id);
    const average = oldestFirst.reduce((sum, s) => sum + s.lead_count, 0) / oldestFirst.length;
    // Gold cards have the most leads so far, including any ties. A first shift has nothing to beat.
    const mostLeads = Math.max(...oldestFirst.map(s => s.lead_count));
    const hasBest = oldestFirst.length > 1 && mostLeads > 0;

    return oldestFirst.map((shift, index) => {
        const start = new Date(shift.start_time).getTime();
        const end = new Date(shift.end_time).getTime();
        const leadTimes = shift.lead_times.map(time => new Date(time).getTime()).sort((a, b) => a - b);
        const leads = leadTimes.length;
        const hours = leads > 0 ? hourlyLeads(start, end, leadTimes) : [];
        const peak = hours.reduce((best, hour) => (hour.leads > best.leads ? hour : best), { leads: 0 });

        const length = timeSpan(end - start);
        const stats = [['Shift window', `${clockTime(new Date(start))} to ${clockTime(new Date(end))}`]];
        if (leads > 0) {
            stats.push(['Avg. time per lead', timeSpan((end - start) / leads)]);
            stats.push(['Time to first lead', timeSpan(leadTimes[0] - start)]);
        }
        if (leads > 1) {
            const gaps = leadTimes.slice(1).map((time, i) => time - leadTimes[i]);
            stats.push(['Max gap between leads', timeSpan(Math.max(...gaps))]);
        }
        if (oldestFirst.length > 1) {
            const rank = 1 + oldestFirst.filter(s => s.lead_count > leads).length;
            stats.push(['Vs. your average', versusAverage(leads, average)]);
            stats.push(['Leads rank', `#${rank} of ${oldestFirst.length}`]);
        }
        if (leads > 1) stats.push(['Peak hour', `${peak.label} · ${plural(peak.leads, 'lead')}`]);

        return {
            id: shift.id,
            date: cardDate(new Date(start), now),
            number: `No. ${index + 1}`,
            leads: plural(leads, 'lead'),
            pace: shift.duration >= MIN_RATE_SECONDS
                ? `${length} · ${perHour(leads / (shift.duration / 3600))}`
                : length,
            isBest: hasBest && leads === mostLeads,
            reachedGoal: leads >= goal,
            hasLocations: shift.has_locations,
            mapVersion: shift.map_version,
            mapNote: shift.has_locations && shift.leads_without_location > 0
                ? `${shift.leads_without_location} of ${plural(leads, 'lead')} ${shift.leads_without_location === 1 ? 'has' : 'have'} no location`
                : '',
            stats,
            hours: hours.length <= MAX_HOUR_BARS ? hours : [],
            peakLeads: peak.leads
        };
    }).reverse();
}

function cardElement(tag, className, ...children) {
    const element = document.createElement(tag);
    element.className = className;
    element.append(...children);
    return element;
}

function hourBars(card) {
    const labelEvery = Math.ceil(card.hours.length / MAX_HOUR_LABELS);
    const peakIndex = card.hours.findIndex(hour => hour.leads === card.peakLeads);
    return cardElement('div', 'shift-card-hours', ...card.hours.map((hour, i) => {
        const bar = cardElement('div', i === peakIndex ? 'shift-card-bar peak' : 'shift-card-bar');
        bar.style.height = `${60 * hour.leads / card.peakLeads}px`;
        return cardElement('div', 'shift-card-hour',
            cardElement('span', 'shift-card-hour-count', hour.leads ? String(hour.leads) : ''),
            bar,
            cardElement('span', 'shift-card-hour-label', i % labelEvery === 0 ? hour.label : ''));
    }));
}

// Only this icon opens the map. Tapping the rest of the map flips the card, like anywhere else on it.
function expandButton(shiftId) {
    const button = cardElement('button', 'shift-card-expand');
    button.type = 'button';
    button.setAttribute('aria-label', 'Open the map full screen');
    button.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M9.5 2H14v4.5M14 2 9 7M6.5 14H2V9.5M2 14l5-5"/></svg>';
    button.addEventListener('click', event => {
        event.stopPropagation();
        openFullMap(shiftId);
    });
    return button;
}

const shownMapVersions = new Map();

function showSavedMap(map, shiftId, version) {
    shownMapVersions.set(shiftId, version);
    const image = document.createElement('img');
    image.loading = 'lazy';
    image.alt = `Map of the shift's path`;
    image.src = `/api/shift/${shiftId}/map?v=${version}`;
    map.replaceChildren(image, expandButton(shiftId));
}

function mapCredit() {
    const link = document.createElement('a');
    link.href = 'https://www.openstreetmap.org/copyright';
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = '© OpenStreetMap contributors';
    link.addEventListener('click', event => event.stopPropagation()); // Don't flip the card too
    return link;
}

// Makes the map for a card the user has stopped at, if it doesn't have one yet
async function fillMissingMap(slot) {
    const map = slot.querySelector('.shift-card-map');
    const shiftId = Number(slot.dataset.shiftId);
    map.textContent = 'Drawing map…';
    try {
        const version = await ensureShiftMap(shiftId);
        mapObserver.unobserve(slot);
        delete slot.dataset.needsMap;
        if (version) showSavedMap(map, shiftId, version);
        else map.textContent = 'No locations for this shift';
    } catch (error) {
        if (error instanceof MapWaitingError) {
            map.textContent = 'The map will be drawn once everything has been sent.';
            return;
        }
        console.warn('Map not made:', error);
        map.textContent = "Couldn't draw the map. It'll try again when you come back to this card.";
    }
}

const mapTimers = new WeakMap();
const mapObserver = new IntersectionObserver(entries => entries.forEach(({ target, isIntersecting }) => {
    clearTimeout(mapTimers.get(target));
    if (isIntersecting) mapTimers.set(target, setTimeout(() => fillMissingMap(target), MAP_PAUSE_MS));
}), { threshold: 0.6 });

function shiftCardElement(card) {
    const map = cardElement('div', 'shift-card-map', card.hasLocations ? '' : 'No locations for this shift');
    if (card.mapVersion) showSavedMap(map, card.id, card.mapVersion);
    const heading = () => cardElement('div', 'shift-card-heading',
        cardElement('strong', '', card.date), cardElement('span', 'text-muted', card.number));

    const front = cardElement('div', 'shift-card-side shift-card-front',
        heading(),
        map,
        cardElement('div', 'shift-card-map-notes',
            cardElement('span', '', card.mapNote), card.hasLocations ? mapCredit() : ''),
        cardElement('div', 'shift-card-leads', card.leads),
        cardElement('div', 'shift-card-pace', card.pace));
    const badges = [];
    if (card.isBest) badges.push(cardElement('span', 'shift-card-badge best', '★ Best shift'));
    if (card.reachedGoal) badges.push(cardElement('span', 'shift-card-badge goal', 'Goal reached'));
    if (badges.length > 0) front.append(cardElement('div', 'shift-card-badges', ...badges));

    const back = cardElement('div', 'shift-card-side shift-card-back',
        heading(),
        cardElement('dl', 'shift-card-stats', ...card.stats.map(([name, value]) =>
            cardElement('div', '', cardElement('dt', '', name), cardElement('dd', '', value)))));
    if (card.hours.length > 0) {
        back.append(cardElement('div', 'text-muted', 'Hourly lead count'), hourBars(card));
    }

    // One button above both sides, so it keeps the keyboard focus when the card turns
    const flip = cardElement('button', 'shift-card-flip', 'Tap to flip');
    flip.type = 'button';
    flip.setAttribute('aria-label', `Flip the card for ${card.date}, ${card.number}`);

    const slot = cardElement('div', card.isBest ? 'shift-card gold' : 'shift-card',
        cardElement('div', 'shift-card-turner', front, back), flip);
    slot.dataset.shiftId = card.id;
    slot.addEventListener('click', () => slot.classList.toggle('flipped'));
    if (card.hasLocations && !card.mapVersion) {
        slot.dataset.needsMap = '';
        mapObserver.observe(slot);
    }
    return slot;
}

// Observing again reports whether each is in view, so only a card being looked at is drawn
function retryMissingMaps() {
    document.querySelectorAll('.shift-card[data-needs-map]').forEach(slot => {
        mapObserver.unobserve(slot);
        mapObserver.observe(slot);
    });
}

function updateDeckButtons() {
    const deck = document.getElementById('shift-deck');
    document.getElementById('newer-shift-btn').disabled = deck.scrollLeft <= 1;
    document.getElementById('older-shift-btn').disabled =
        deck.scrollLeft >= deck.scrollWidth - deck.clientWidth - 1;
}

// Moves one card along: 1 for older, -1 for newer
function moveDeck(direction) {
    const deck = document.getElementById('shift-deck');
    const [first, second] = deck.children;
    if (second) deck.scrollBy({ left: direction * (second.offsetLeft - first.offsetLeft) });
}

let shownShifts = null;

// mapsShown is which maps were showing when the stats were asked for
function showShiftCards(shifts, goal, mapsShown = new Map()) {
    // Stats also reload when nothing has finished. Redrawing then would lose the user's place.
    // A map made since then is already on its card.
    const key = JSON.stringify(shifts, (name, value) => (name === 'map_version' ? undefined : value));
    // Unless the server has dropped or replaced a map that was showing, because more arrived for its shift
    const changedMaps = shifts.filter(shift => mapsShown.has(shift.id) && mapsShown.get(shift.id) !== shift.map_version);
    changedMaps.forEach(shift => {
        shownMapVersions.delete(shift.id);
        forgetShiftMap(shift.id);
    });
    if (key === shownShifts && changedMaps.length === 0) return;
    shownShifts = key;

    const deck = document.getElementById('shift-deck');
    mapObserver.disconnect();
    deck.replaceChildren(...buildShiftCards(shifts, new Date(), goal).map(shiftCardElement));
    deck.hidden = shifts.length === 0;
    document.getElementById('no-shifts-note').hidden = shifts.length > 0;
    deck.scrollTo({ left: 0, behavior: 'instant' });
    updateDeckButtons();
}

document.getElementById('shift-deck').addEventListener('scroll', updateDeckButtons, { passive: true });
window.addEventListener('resize', updateDeckButtons);
document.getElementById('newer-shift-btn').addEventListener('click', () => moveDeck(-1));
document.getElementById('older-shift-btn').addEventListener('click', () => moveDeck(1));
document.getElementById('past-shifts').addEventListener('keydown', event => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault(); // The browser would also nudge the deck by itself
    moveDeck(event.key === 'ArrowRight' ? 1 : -1);
});
