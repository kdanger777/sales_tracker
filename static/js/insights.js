// Smart insights: turns completed shifts into a few findings, with advice tied to each.
//
// A difference only counts as a pattern if chance alone would rarely produce one as big.
// That is checked by shuffling the user's own data many times and seeing how often the
// shuffled version looks at least as extreme.

const INSIGHT_RULES = {
    minShifts: 3,          // Below this, show placeholders
    minGroupShifts: 2,     // A weekday or hour needs this many shifts to be compared
    earlySignShifts: 5,    // Fewer than this gets "Early sign" wording
    chanceLimit: 0.05,     // How often chance may look this extreme
    shuffles: 1000,
    trendDays: 14,
    goalDays: 10,
    minGoalDays: 3,
    maxExtraMinutes: 120,  // Never suggest working longer than this
    maxPerCard: 2,
    minFadeHours: 1,       // Shorter shifts have no meaningful first and second half
    usualPaceHours: 1,     // The usual pace counts as much as this many hours of today
    minPaceMinutes: 30,    // With no history, wait this long before predicting
    minPaceLeads: 3        // ...and for this many leads
};

const HOUR_MS = 3600000;
const DAY_MS = 24 * HOUR_MS;
const INSIGHT_DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

// Random numbers from a fixed seed, so the same data always gives the same insights.
function seededRandom(seed) {
    return function () {
        seed = (seed + 0x6D2B79F5) | 0;
        let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

function shuffled(values, random) {
    const copy = [...values];
    for (let i = copy.length - 1; i > 0; i--) {
        const j = Math.floor(random() * (i + 1));
        [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
}

const sumOf = values => values.reduce((total, value) => total + value, 0);
const rateOf = shifts => sumOf(shifts.map(s => s.leads)) / sumOf(shifts.map(s => s.hours));
const perHour = rate => `${rate.toFixed(1)} leads/hr`;
const plural = (count, noun) => `${count} ${noun}${count === 1 ? '' : 's'}`;

function hourLabel(hour) {
    const h = hour % 24;
    return `${h % 12 || 12}${h < 12 ? 'am' : 'pm'}`;
}

// "Early sign" wording for findings that rest on only a few shifts.
function withCertainty(shiftCount, text) {
    return shiftCount < INSIGHT_RULES.earlySignShifts
        ? `Early sign, from ${plural(shiftCount, 'shift')}: ${text}`
        : text;
}

// Scores how far each group of shifts is from the overall pace, and how big a score
// chance alone would give. groupOf returns a group key for a shift.
function compareGroups(shifts, groupOf) {
    const keys = shifts.map(groupOf);
    const sizes = new Map();
    keys.forEach(key => sizes.set(key, (sizes.get(key) || 0) + 1));
    const groups = [...sizes.keys()].filter(key =>
        sizes.get(key) >= INSIGHT_RULES.minGroupShifts && sizes.get(key) < shifts.length);

    // Leads above or below what the overall pace predicts for a shift of that length,
    // so very short shifts can't distort the result.
    const pace = rateOf(shifts);
    const surplus = shifts.map(s => s.leads - pace * s.hours);
    const spread = Math.sqrt(sumOf(surplus.map(x => x * x)) / shifts.length);
    if (groups.length === 0 || spread < 1e-9) return [];

    const scoresFor = values => {
        const totals = new Map();
        values.forEach((value, i) => totals.set(keys[i], (totals.get(keys[i]) || 0) + value));
        return groups.map(key => {
            const n = sizes.get(key);
            return totals.get(key) / (spread * Math.sqrt(n * (1 - n / shifts.length)));
        });
    };

    const random = seededRandom(1);
    const limit = chanceThreshold(() => scoresFor(shuffled(surplus, random)));
    return scoresFor(surplus).map((score, i) => ({
        key: groups[i], score, standsOut: Math.abs(score) > limit
    }));
}

// The score that chance exceeds only chanceLimit of the time. It uses the most extreme
// group in each shuffle, because looking at many groups gives luck more chances.
function chanceThreshold(shuffledScores) {
    const extremes = [];
    for (let i = 0; i < INSIGHT_RULES.shuffles; i++) {
        extremes.push(Math.max(...shuffledScores().map(Math.abs)));
    }
    extremes.sort((a, b) => a - b);
    const index = Math.ceil(extremes.length * (1 - INSIGHT_RULES.chanceLimit)) - 1;
    return extremes[index] + 1e-9;
}

function strongestAndWeakest(results) {
    const clear = results.filter(r => r.standsOut).sort((a, b) => b.score - a.score);
    return {
        best: clear.length && clear[0].score > 0 ? clear[0] : null,
        worst: clear.length && clear[clear.length - 1].score < 0 ? clear[clear.length - 1] : null
    };
}

function weekdayInsights(shifts) {
    const { best, worst } = strongestAndWeakest(compareGroups(shifts, s => s.start.getDay()));
    const describe = (result, label) => {
        const onDay = shifts.filter(s => s.start.getDay() === result.key);
        const others = shifts.filter(s => s.start.getDay() !== result.key);
        return withCertainty(onDay.length,
            `${INSIGHT_DAY_NAMES[result.key]} is your ${label} day, at ${perHour(rateOf(onDay))} ` +
            `across ${plural(onDay.length, 'shift')}. Other days average ${perHour(rateOf(others))}.`);
    };
    return {
        strength: best && {
            score: best.score,
            text: describe(best, 'strongest'),
            advice: `Keep ${INSIGHT_DAY_NAMES[best.key]}s as working days when you can.`
        },
        opportunity: worst && {
            score: -worst.score,
            text: describe(worst, 'slowest'),
            advice: `If you're choosing a day off, ${INSIGHT_DAY_NAMES[worst.key]} costs you the fewest leads per hour.`
        }
    };
}

// Splits a shift at each local clock hour.
function clockHours(shift) {
    const pieces = [];
    let from = shift.start.getTime();
    const end = from + shift.hours * HOUR_MS;
    while (from < end) {
        const local = new Date(from);
        const intoHour = local.getMinutes() * 60000 + local.getSeconds() * 1000 + local.getMilliseconds();
        const to = Math.min(end, from + HOUR_MS - intoHour);
        pieces.push({ hour: local.getHours(), hours: (to - from) / HOUR_MS });
        from = to;
    }
    return pieces;
}

// Compares clock hours by leads per hour actually worked in them.
function compareHours(shifts) {
    const worked = Array(24).fill(0);
    const expected = Array(24).fill(0);  // Leads if each shift's leads were spread evenly
    const shiftsInHour = Array.from({ length: 24 }, () => new Set());
    const prepared = shifts.map((shift, i) => {
        const pieces = clockHours(shift);
        pieces.forEach(piece => {
            worked[piece.hour] += piece.hours;
            expected[piece.hour] += shift.leadOffsets.length * piece.hours / shift.hours;
            shiftsInHour[piece.hour].add(i);
        });
        return { pieces, length: shift.hours, offsets: shift.leadOffsets };
    });

    // shiftBy moves all of a shift's leads along together, wrapping at the end. That keeps
    // natural bursts of leads intact while breaking any link to the time of day.
    const countLeads = shiftBy => {
        const counts = Array(24).fill(0);
        prepared.forEach(({ pieces, length, offsets }) => {
            const move = shiftBy(length);
            offsets.forEach(offset => {
                let at = offset + move;
                if (at > length) at -= length;
                const index = at < pieces[0].hours ? 0 : 1 + Math.floor(at - pieces[0].hours);
                counts[pieces[Math.min(index, pieces.length - 1)].hour]++;
            });
        });
        return counts;
    };

    const hours = [...worked.keys()].filter(h =>
        worked[h] >= 1 && expected[h] > 0 && shiftsInHour[h].size >= INSIGHT_RULES.minGroupShifts);
    if (hours.length < 2) return [];

    const scoresFor = counts => hours.map(h => (counts[h] - expected[h]) / Math.sqrt(expected[h]));
    const random = seededRandom(2);
    const limit = chanceThreshold(() => scoresFor(countLeads(length => random() * length)));
    const actual = countLeads(() => 0);
    const pace = sumOf(actual) / sumOf(worked);

    return scoresFor(actual).map((score, i) => {
        const rate = actual[hours[i]] / worked[hours[i]];
        return {
            key: hours[i], score, rate, pace,
            shiftCount: shiftsInHour[hours[i]].size,
            // The plain rate has to agree, or the numbers shown would contradict the claim
            standsOut: Math.abs(score) > limit && (rate - pace) * score > 0
        };
    });
}

function hourInsights(shifts) {
    const { best, worst } = strongestAndWeakest(compareHours(shifts));
    const span = result => `${hourLabel(result.key)} to ${hourLabel(result.key + 1)}`;
    const describe = (result, label) => withCertainty(result.shiftCount,
        `${span(result)} is your ${label} hour, at ${perHour(result.rate)} ` +
        `across ${plural(result.shiftCount, 'shift')}. You average ${perHour(result.pace)} overall.`);
    return {
        strength: best && {
            score: best.score,
            text: describe(best, 'strongest'),
            advice: `Plan your shifts so you're working from ${span(best)}.`
        },
        opportunity: worst && {
            score: -worst.score,
            text: describe(worst, 'slowest'),
            advice: `If you need a break, ${span(worst)} is when it costs you the fewest leads.`
        }
    };
}

// Compares the first and second half of each shift.
function fadeInsight(allShifts) {
    const shifts = allShifts.filter(s => s.hours >= INSIGHT_RULES.minFadeHours);
    const total = sumOf(shifts.map(s => s.leads));
    if (shifts.length < INSIGHT_RULES.minGroupShifts || total === 0) return {};

    // Moves each shift's leads along together, wrapping at the end, as compareHours does
    const secondHalfLeads = shiftBy => sumOf(shifts.map(s => {
        const move = shiftBy(s.hours);
        return s.leadOffsets.filter(offset => {
            const at = offset + move;
            return (at > s.hours ? at - s.hours : at) >= s.hours / 2;
        }).length;
    }));
    const scoreFor = second => (2 * second - total) / Math.sqrt(total);
    const random = seededRandom(3);
    const limit = chanceThreshold(() => [scoreFor(secondHalfLeads(hours => random() * hours))]);
    const second = secondHalfLeads(() => 0);
    const score = scoreFor(second);
    if (Math.abs(score) <= limit) return {};

    const halfHours = sumOf(shifts.map(s => s.hours)) / 2;
    const fading = score < 0;
    const insight = {
        score: Math.abs(score),
        text: withCertainty(shifts.length,
            `You ${fading ? 'slow down' : 'pick up'} as your shifts go on: ` +
            `${perHour((total - second) / halfHours)} in the first half, ` +
            `${perHour(second / halfHours)} in the second, across ${plural(shifts.length, 'shift')}.`),
        advice: fading
            ? 'Try a short break halfway through your shift, and see if the second half picks up.'
            : 'Your first half is slower, so see if getting set up before you start the shift helps.'
    };
    return fading ? { opportunity: insight } : { strength: insight };
}

function trendInsight(shifts, now) {
    const age = shift => (now - shift.start) / DAY_MS;
    const days = INSIGHT_RULES.trendDays;
    const recent = shifts.filter(s => age(s) >= 0 && age(s) < days);
    const before = shifts.filter(s => age(s) >= days && age(s) < days * 2);
    if (Math.min(recent.length, before.length) < INSIGHT_RULES.minGroupShifts) return {};

    const result = compareGroups([...recent, ...before], s => age(s) < days)
        .find(r => r.key === true);
    const recentRate = perHour(rateOf(recent));
    const beforeRate = perHour(rateOf(before));
    if (!result || !result.standsOut) {
        return {
            steady: {
                text: `Your pace is within its usual range: ${recentRate} over the last two weeks, ` +
                    `${beforeRate} in the two before.`
            }
        };
    }

    const improving = result.score > 0;
    const insight = {
        score: Math.abs(result.score),
        text: withCertainty(Math.min(recent.length, before.length),
            `You averaged ${recentRate} over the last two weeks, ` +
            `${improving ? 'up' : 'down'} from ${beforeRate} in the two before.`),
        advice: improving
            ? 'Your pace is up, so keep doing whatever you changed in the last two weeks.'
            : 'Your pace is down, so think about what has changed in the last two weeks.'
    };
    return improving ? { strength: insight } : { opportunity: insight };
}

function goalInsight(shifts, now, goal) {
    // Today is left out because it isn't over yet
    const dayOf = date => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
    const totals = new Map();
    shifts.filter(s => dayOf(s.start) < dayOf(now)).forEach(s =>
        totals.set(dayOf(s.start), (totals.get(dayOf(s.start)) || 0) + s.leads));
    const recent = [...totals.entries()].sort((a, b) => b[0] - a[0])
        .slice(0, INSIGHT_RULES.goalDays).map(([, leads]) => leads);
    if (recent.length < INSIGHT_RULES.minGoalDays) return {};

    const reached = recent.filter(leads => leads >= goal).length;
    const average = sumOf(recent) / recent.length;
    const insight = {
        score: 0,
        text: `You reached ${goal} leads on ${reached} of your last ${recent.length} working days, ` +
            `averaging ${average.toFixed(1)} a day.`
    };
    if (reached * 2 >= recent.length) return { strength: insight };

    const pace = rateOf(shifts);
    const extraMinutes = pace > 0 ? Math.ceil((goal - average) / pace * 60 / 5) * 5 : Infinity;
    if (average >= goal) {
        insight.advice = 'A few big days are lifting your average, so aim for steadier days.';
    } else if (extraMinutes <= INSIGHT_RULES.maxExtraMinutes) {
        insight.advice = `At your usual ${perHour(pace)}, about ${extraMinutes} more minutes a day ` +
            `would bring your average up to ${goal}.`;
    } else {
        insight.advice = `${goal} is a big step from your current average, so aim for ` +
            `${Math.floor(average) + 1} a day first.`;
    }
    return { opportunity: insight };
}

function prepareShifts(rawShifts) {
    return rawShifts.filter(s => s.duration > 0).map(s => {
        const start = new Date(s.start_time);
        const hours = s.duration / 3600;
        return {
            start, hours,
            leads: s.lead_times.length,
            leadOffsets: s.lead_times.map(time =>
                Math.min(Math.max((new Date(time) - start) / HOUR_MS, 0), hours))
        };
    });
}

// Returns the text for each card. Needs each shift's start_time, duration and lead_times.
function buildInsights(rawShifts, now, goal) {
    const shifts = prepareShifts(rawShifts);

    if (shifts.length < INSIGHT_RULES.minShifts) {
        return {
            strengths: [`Need at least ${INSIGHT_RULES.minShifts} shifts to generate insights`],
            opportunities: ['Complete more shifts to see patterns'],
            recommendations: ['Recommendations will appear after more data']
        };
    }

    const weekday = weekdayInsights(shifts);
    const hour = hourInsights(shifts);
    const trend = trendInsight(shifts, now);
    const found = [weekday, hour, fadeInsight(shifts), trend, goalInsight(shifts, now, goal)];

    const strongest = kind => found.map(f => f[kind]).filter(Boolean)
        .sort((a, b) => b.score - a.score).slice(0, INSIGHT_RULES.maxPerCard);
    const strengths = strongest('strength');
    const opportunities = strongest('opportunity');

    // Advice only ever comes from a finding that is on screen, taking the top one from each card first
    const inTurn = [...Array(INSIGHT_RULES.maxPerCard).keys()].flatMap(i => [opportunities[i], strengths[i]]).filter(Boolean);
    const recommendations = inTurn.map(i => i.advice).filter(Boolean)
        .slice(0, INSIGHT_RULES.maxPerCard);

    // Fill gaps with what is true rather than asking for more data
    const fillers = [];
    if (trend.steady) fillers.push(trend.steady);
    if (![weekday, hour].some(f => f.strength || f.opportunity)) {
        fillers.push({
            text: `No day or hour clearly stands out. You average ${perHour(rateOf(shifts))} ` +
                `across ${plural(shifts.length, 'shift')}.`
        });
    }
    while (strengths.length < INSIGHT_RULES.maxPerCard && fillers.length) strengths.push(fillers.shift());

    const textOr = (items, fallback) => items.length ? items.map(i => i.text) : [fallback];
    return {
        strengths: textOr(strengths, `You average ${perHour(rateOf(shifts))} across ${plural(shifts.length, 'shift')}.`),
        opportunities: textOr(opportunities, 'Nothing is clearly holding you back right now.'),
        recommendations: recommendations.length
            ? recommendations
            : ['Nothing in your numbers calls for a change right now.']
    };
}

function showInsights(shifts, goal) {
    const insights = buildInsights(shifts, new Date(), goal);
    const fill = (id, lines) => {
        document.getElementById(id).replaceChildren(...lines.map(line => {
            const li = document.createElement('li');
            li.className = 'list-group-item';
            li.textContent = line;
            return li;
        }));
    };
    fill('strength-insights', insights.strengths);
    fill('opportunity-insights', insights.opportunities);
    fill('recommendations', insights.recommendations);
}

function durationLabel(minutes) {
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return [hours && `${hours} hr`, rest && `${rest} min`].filter(Boolean).join(' ');
}

function clockLabel(date) {
    const minutes = String(date.getMinutes()).padStart(2, '0');
    return hourLabel(date.getHours()).replace(/([ap]m)/, `:${minutes}$1`);
}

// Predicts when today's goal will be reached. Returns null when there is nothing to say.
// today has: active (whether a shift is running), leads (whole day), and shiftLeads and
// shiftSeconds (the active shift).
function buildTodayInsight(today, rawShifts, now, goal) {
    if (!today.active) return null;
    const soFar = `${plural(today.leads, 'lead')} so far today.`;
    if (today.leads >= goal) return `You've reached your goal of ${goal}, with ${soFar}`;

    const shifts = prepareShifts(rawShifts);
    const hours = today.shiftSeconds / 3600;
    let pace;
    let basis;
    if (shifts.length >= INSIGHT_RULES.minShifts) {
        // A few early leads say little, so lean on the usual pace until today has more hours
        const weight = INSIGHT_RULES.usualPaceHours;
        pace = (today.shiftLeads + rateOf(shifts) * weight) / (hours + weight);
        basis = 'Going by this shift and your usual pace';
    } else {
        if (hours * 60 < INSIGHT_RULES.minPaceMinutes || today.shiftLeads < INSIGHT_RULES.minPaceLeads) {
            return `${soFar} Too early to say when you'll reach ${goal}.`;
        }
        pace = today.shiftLeads / hours;
        basis = 'Going by this shift';
    }

    const hoursLeft = pace > 0 ? (goal - today.leads) / pace : Infinity;
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    if (now.getTime() + hoursLeft * HOUR_MS >= midnight.getTime()) {
        return `${soFar} ${basis} (${perHour(pace)}), you're unlikely to reach ${goal} today.`;
    }

    const roundUp = (value, step) => Math.ceil(value / step) * step;
    const minutesLeft = roundUp(hoursLeft * 60, 5);
    const finish = new Date(roundUp(now.getTime() + hoursLeft * HOUR_MS, 5 * 60000));
    let text = `${soFar} ${basis} (${perHour(pace)}), you'd reach ${goal} in about ` +
        `${durationLabel(minutesLeft)}, around ${clockLabel(finish)}.`;

    if (shifts.length >= INSIGHT_RULES.minShifts) {
        const lengths = shifts.map(s => s.hours).sort((a, b) => a - b);
        const usualLength = lengths[Math.floor(lengths.length / 2)];
        const over = Math.round((hours + hoursLeft - usualLength) * 12) * 5;
        if (hours < usualLength && over >= 15) {
            text += ` That's about ${durationLabel(over)} longer than your usual shift.`;
        }
    }
    return text;
}

function showTodayInsight(today, shifts, goal) {
    const element = document.getElementById('today-insight');
    const text = buildTodayInsight(today, shifts, new Date(), goal);
    element.hidden = !text;
    element.textContent = text || '';
}
