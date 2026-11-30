// Game rules. No screen code here, so everything can be tested with Node.
// All randomness comes from the seed, so a run can be replayed.

import { ACTIONS, CARDS, OFFICERS, ORDERS } from './cards.js';

export const LAST_DAY = 5;
export const SHIFTS = ['Dawn', 'Long', 'Dark'];
export const MAX_ORDERS = 2;
const MAX_OFFERS = 2;
const CONVOY_FOOD = 6;

// mulberry32: small seeded random generator whose position is kept in the state.
function random(state) {
  state.rng = (state.rng + 0x6d2b79f5) >>> 0;
  let t = state.rng;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}

const pick = (state, list) => list[Math.floor(random(state) * list.length)];
const resolve = (value, state) => (typeof value === 'function' ? value(state) : value);

export function newGame(seed) {
  const state = {
    seed: seed >>> 0, rng: seed >>> 0, phase: 'setup',
    day: 1, shift: 0, food: 6, halfRation: false, convoyDay: LAST_DAY,
    fault: 1, faultKnown: false, noRise: false, flooded: false, coolingLost: false,
    haleArrested: false, injured: false, exception: false, swappedToday: false,
    orders: [], o02Order: null, o10Order: null,
    officers: {}, used: {}, offers: [], pendingDeaths: [], memories: [], log: [], results: [],
  };
  for (const id of Object.keys(OFFICERS)) state.officers[id] = { bold: random(state) < 0.5 };
  return state;
}

function checkOrders(orders) {
  if (orders.length > MAX_ORDERS) throw new Error(`Choose at most ${MAX_ORDERS} orders.`);
  if (new Set(orders).size !== orders.length) throw new Error('Orders must be different.');
}

export function takeCommand(state, orders) {
  if (state.phase !== 'setup') throw new Error('Already in command.');
  checkOrders(orders);
  if (!orders.every((o) => ORDERS[o])) throw new Error('Unknown order.');
  state.orders = [...orders];
  state.memories.push({
    type: 'wrong', group: 'commons', text: "Deck 31's bunk repairs were cancelled.",
    day: 0, shift: 0, cause: 'A decision made before you took command.', who: 'a resident of Deck 31',
  });
  state.phase = 'play';
  beginShift(state);
  return state;
}

/** The officer who handles a card now. Quell covers for Hale after an arrest. */
export function ownerOf(state, cardId) {
  const owner = resolve(CARDS[cardId].owner, state);
  return owner === 'hale' && state.haleArrested ? 'quell' : owner;
}

export const placeOf = (state, cardId) => resolve(CARDS[cardId].place, state);

export function choicesFor(state, cardId) {
  return CARDS[cardId].choices(state);
}

export function quoteFor(state, cardId) {
  return CARDS[cardId].quote(state, state.officers[ownerOf(state, cardId)].bold);
}

export function actionsFor(state) {
  if (state.injured) return [];
  return Object.entries(ACTIONS).filter(([, a]) => a.available(state)).map(([id, a]) => ({ id, ...a }));
}

function chooseOffers(state) {
  const standard = state.orders.filter((o) => ORDERS[o]);
  if (standard.length) {
    state.o02Order = pick(state, standard);
    state.o10Order = pick(state, standard);
  }
  const eligible = Object.keys(CARDS).filter((id) => !state.used[id] && CARDS[id].eligible(state));
  if (state.day === 1 && state.shift === 0) return ['R11', 'R05'];
  // Forced cards (crisis, late convoy) come first, then a shuffle of the rest.
  const queue = eligible.filter((id) => CARDS[id].forced);
  const rest = eligible.filter((id) => !CARDS[id].forced);
  while (rest.length) queue.push(...rest.splice(Math.floor(random(state) * rest.length), 1));
  const offers = [];
  for (const id of queue) {
    const taken = offers.some((other) => placeOf(state, other) === placeOf(state, id));
    if (!taken && offers.length < MAX_OFFERS) offers.push(id);
  }
  return offers;
}

function logLine(state, text, cause) {
  state.log.push({ day: state.day, shift: state.shift, text, cause });
}

/** Skips empty shifts until the captain has something to decide, or the run ends. */
function beginShift(state) {
  while (state.phase === 'play') {
    state.offers = chooseOffers(state);
    if (state.offers.length || actionsFor(state).length) return;
    state.injured = false;
    logLine(state, 'The shift passes quietly.', 'Nothing needed you.');
    advance(state);
  }
}

function context(state, { cardId, cause, text, owner }) {
  const c = {
    state, cause, text, owner,
    bold: owner ? state.officers[owner].bold : false,
    say(line) {
      state.results.push(line);
      logLine(state, line, cause);
    },
    remember(type, group, line, extra = {}) {
      state.memories.push({ type, group, text: line, day: state.day, shift: state.shift, card: cardId, cause, ...extra });
    },
    food(amount) {
      state.food = Math.max(0, state.food + amount);
      c.say(`Food ${amount > 0 ? '+' : ''}${amount} (now ${state.food}).`);
    },
    breakPromise(key) {
      for (const m of state.memories.filter((x) => x.key === key && x.status === 'open')) {
        m.status = 'broken';
        m.brokenBy = cause;
        c.remember('wrong', m.group, `Broken promise: ${m.text}`, { who: m.who });
        c.say(`Promise broken: ${m.text}`);
      }
    },
    settleWrong() {
      const wrong = state.memories.findLast((m) => m.type === 'wrong' && m.group === 'commons' && m.status !== 'settled');
      if (wrong) wrong.status = 'settled';
    },
    keepCard() { delete state.used[cardId]; },
    pick: (list) => pick(state, list),
    coin: () => random(state) < 0.5,
  };
  return c;
}

const wordCount = (text) => text.trim().split(/\s+/).filter(Boolean).length;

function findChoice(state, cardId, choiceId) {
  const choice = choicesFor(state, cardId).find((x) => x.id === choiceId);
  if (!choice) throw new Error(`Unknown choice ${choiceId} for ${cardId}.`);
  return choice;
}

// What a bold officer adds when carrying out a remote order their own way.
const TWISTS = {
  varrin: (c) => c.remember('secret', 'varrin', 'Varrin cut corners while following your message.', { hidden: true, who: 'a night-shift fitter' }),
  hale: (c) => c.food(-1),
  sol: (c) => c.remember('wrong', 'commons', 'Sol carried out your message roughly.', { who: 'a bruised resident' }),
  quell: (c) => c.remember('secret', 'quell', 'Quell passed your message off as their own decision.', { hidden: true, who: 'a signals clerk' }),
};

function resolveElsewhere(state, cardId, remote, captainAt) {
  const owner = ownerOf(state, cardId);
  const name = OFFICERS[owner].short;
  const ordered = remote?.cardId === cardId;
  const cause = ordered
    ? `${name} acted on your message while you were ${captainAt}.`
    : `${name} decided while you were ${captainAt}.`;
  state.used[cardId] = true;
  const c = context(state, { cardId, cause, owner });
  const card = CARDS[cardId];
  state.results.push(`Elsewhere, ${card.title.toLowerCase()} (${OFFICERS[owner].name}):`);
  card.before?.(c);
  if (ordered) {
    findChoice(state, cardId, remote.choiceId).run(c);
    if (c.bold) TWISTS[owner](c);
  } else {
    card.absent(c, c.bold);
  }
}

/**
 * Plays one shift. move is one of:
 *   { cardId, choiceId, text }  handle an offered event in person
 *   { actionId }                do something in a place
 *   {}                          stay on the bridge (or recover)
 * and may carry remote: { cardId, choiceId }, one order sent to another event.
 */
export function playShift(state, move = {}) {
  if (state.phase !== 'play') throw new Error('The run is not in play.');
  const { cardId, choiceId, actionId, remote } = move;
  if (state.injured && (cardId || actionId || remote)) throw new Error('You are injured and must recover.');

  // Check the whole move before changing anything.
  let choice;
  let text = '';
  if (cardId) {
    if (!state.offers.includes(cardId)) throw new Error('That event is not waiting for you.');
    choice = findChoice(state, cardId, choiceId);
    if (choice.needsText) {
      text = String(move.text ?? '').trim().slice(0, 120);
      if (!text) throw new Error('Say something first.');
      if (choice.maxWords && wordCount(text) > choice.maxWords) throw new Error(`Use ${choice.maxWords} words or fewer.`);
    }
  }
  if (actionId && !actionsFor(state).some((a) => a.id === actionId)) throw new Error('That is not possible now.');
  if (remote) {
    if (remote.cardId === cardId || !state.offers.includes(remote.cardId)) throw new Error('Send the order to a different waiting event.');
    if (findChoice(state, remote.cardId, remote.choiceId).presence) throw new Error('That choice needs you there in person.');
  }

  state.results = [];
  const recovering = state.injured;
  state.injured = false;
  let captainAt = recovering ? 'recovering' : 'on the bridge';
  const offers = [...state.offers];

  if (cardId) {
    const card = CARDS[cardId];
    const place = placeOf(state, cardId);
    captainAt = `in the ${place[0].toUpperCase()}${place.slice(1)}`;
    state.used[cardId] = true;
    const c = context(state, { cardId, text, owner: ownerOf(state, cardId), cause: `You chose "${choice.label}" ${captainAt}.` });
    card.before?.(c);
    choice.run(c);
  } else if (actionId) {
    const action = ACTIONS[actionId];
    captainAt = 'in the Furnace';
    action.run(context(state, { cardId: actionId, cause: `You chose "${action.label}".` }));
  }

  for (const id of offers) {
    // A card can stop being relevant during the shift, for example after a repair.
    if (id === cardId || (id === 'R11' && state.fault === 0)) continue;
    resolveElsewhere(state, id, remote, captainAt);
  }
  state.offers = [];
  const results = state.results;
  advance(state);
  beginShift(state);
  state.results = results;
  return state;
}

export function swapOrders(state, orders) {
  if (state.phase !== 'play' || state.shift !== 0 || state.swappedToday) throw new Error('Orders can change once, at the start of a day.');
  checkOrders(orders);
  if (!orders.every((o) => ORDERS[o] || state.orders.includes(o))) throw new Error('Unknown order.');
  state.orders = [...orders];
  state.swappedToday = true;
  // Drop or retarget waiting cards that refer to an order that is gone.
  const standard = orders.filter((o) => ORDERS[o]);
  for (const id of ['O02', 'O10']) {
    const key = CARDS[id].orderKey;
    if (!standard.includes(state[key])) {
      state[key] = standard[0] ?? null;
      state.offers = state.offers.filter((x) => x !== id);
    }
  }
  return state;
}

function advance(state) {
  state.shift += 1;
  if (state.shift < SHIFTS.length) return;
  state.shift = SHIFTS.length - 1;
  endDay(state);
}

function endDay(state) {
  for (const d of state.pendingDeaths.splice(0)) {
    state.memories.push({ type: 'death', group: 'commons', text: d.text, day: state.day, shift: state.shift, cause: d.cause, who: 'a ward nurse' });
    logLine(state, d.text, d.cause);
  }
  for (const m of state.memories.filter((x) => x.status === 'open' && x.type === 'promise' && x.key === 'rest' && x.due <= state.day)) {
    m.status = 'broken';
    m.brokenBy = 'The day passed without a rest day.';
    state.memories.push({ type: 'wrong', group: m.group, text: `Broken promise: ${m.text}`, day: state.day, shift: state.shift, cause: m.brokenBy, who: m.who });
    logLine(state, `Promise broken: ${m.text}`, m.brokenBy);
  }
  if (!state.flooded && state.fault > 0 && !state.noRise) state.fault += 1;
  state.noRise = false;
  state.food = Math.max(0, state.food - (state.halfRation ? 0.5 : 1));

  if (state.food <= 0 || state.day >= LAST_DAY) {
    finish(state);
    return;
  }
  state.day += 1;
  state.shift = 0;
  state.swappedToday = false;
  if (state.day === state.convoyDay) {
    state.food += CONVOY_FOOD;
    logLine(state, `The convoy has arrived. Food +${CONVOY_FOOD}.`, 'Your supply order.');
  }
}

function finish(state) {
  // A main that fails at the very end still has to be dealt with.
  if (CARDS.M02.eligible(state)) resolveElsewhere(state, 'M02', undefined, 'preparing for the hearing');
  for (const m of state.memories) if (m.status === 'open') m.status = 'kept';
  state.offers = [];
  state.phase = 'hearing';
}

const weight = (m) => {
  if (m.status === 'broken') return 5;
  if (m.type === 'death') return 4;
  if (m.type === 'wrong' && m.status !== 'settled') return 3;
  if (m.type === 'secret') return 2;
  if (m.status === 'kept') return 1;
  return 0;
};

/** Up to three memories that testify, broken promises and deaths first, each about a different moment. */
export function witnesses(state) {
  const moments = new Set();
  return state.memories
    // A broken promise also writes a Wrong; let the promise itself testify.
    .filter((m) => weight(m) > 0 && !m.text.startsWith('Broken promise:'))
    .sort((a, b) => weight(b) - weight(a) || b.day - a.day || b.shift - a.shift)
    .filter((m) => {
      const moment = `${m.day}:${m.shift}:${m.brokenBy ?? m.cause}`;
      if (moments.has(moment)) return false;
      moments.add(moment);
      return true;
    })
    .slice(0, 3);
}

export function endings(state) {
  const list = [];
  const wrongs = state.memories.filter((m) => m.type === 'wrong' && m.group === 'commons' && m.status !== 'settled').length;
  if (state.flooded) list.push({ title: 'Deck 31 lost', text: state.coolingLost ? 'Its people live. The reactor is running hot.' : 'The reactor is cool. People were sealed inside.' });
  if (wrongs >= 3) list.push({ title: 'Mutiny', text: `The Commons holds ${wrongs} unanswered grievances and no longer obeys you.` });
  if (state.food <= 0) list.push({ title: 'Empty holds', text: 'There is nothing left to eat.' });
  if (!list.length) list.push({ title: 'Held together', text: 'The Ninth Bastion is still yours, and still whole.' });
  return list;
}
