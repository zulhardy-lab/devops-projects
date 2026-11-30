// Event cards and officers. Rules that run the cards live in rules.js.
// Each card: when it is eligible, who brings it, what they say, the choices,
// and what the responsible officer does if the captain is elsewhere.

export const OFFICERS = {
  varrin: { name: 'Oda Varrin', short: 'Varrin', role: 'Chief Engineer', careful: 'Cautious', bold: 'Proud' },
  hale: { name: 'Tobin Hale', short: 'Hale', role: 'Quartermaster', careful: 'Strict', bold: 'Soft-hearted' },
  sol: { name: 'Maren Sol', short: 'Sol', role: 'Security Chief', careful: 'Restrained', bold: 'Hard' },
  quell: { name: 'Idris Quell', short: 'Quell', role: 'First Officer', careful: 'Loyal', bold: 'Ambitious' },
};

export const PLACES = { citadel: 'Citadel', commons: 'Commons', furnace: 'Furnace' };

export const ORDERS = {
  flames: {
    label: 'No open flames',
    owner: 'varrin',
    careful: 'Welding stops, so repairs must wait.',
    bold: 'Engineers are exempt. Only residents are bound.',
    harm: 'The galleys serve cold paste. The cooks have walked out.',
  },
  crews: {
    label: 'Working crews eat first',
    owner: 'hale',
    careful: 'Children count as non-working, so they eat last.',
    bold: 'Anyone who asks counts as working.',
    harm: 'The patients in the clinic went unfed.',
  },
  weapons: {
    label: 'No weapons drawn on residents',
    owner: 'sol',
    careful: 'The marines have locked their weapons away.',
    bold: 'Batons are not weapons.',
    harm: 'Guards stood and watched while a store was looted.',
  },
  signature: {
    label: 'Stores open only on signature',
    owner: 'hale',
    careful: 'The clinic needs signatures too.',
    bold: 'Hale signs blank forms to keep things moving.',
    harm: 'Medicine stayed locked while someone needed it.',
  },
};

const PETITIONS = {
  mother: {
    who: 'a mother from Deck 31', ask: 'never ration Deck 31 first', group: 'commons',
    key: 'deck31', due: 5, promise: 'Deck 31 will never be rationed first.',
  },
  fitter: {
    who: 'a pipe fitter', ask: 'a rest day for the Dark watch by day 3', group: 'engineering',
    key: 'rest', due: 3, promise: 'The Dark watch gets a rest day by day 3.',
  },
  stall: {
    who: 'a stallholder', ask: 'an end to searches of market stalls', group: 'commons',
    key: 'stalls', due: 5, promise: 'Security will not search the market stalls.',
  },
};

function makePromise(c, p) {
  c.remember('promise', p.group, p.promise, { key: p.key, due: p.due, status: 'open', who: p.who });
}

function petition(c, id, agree) {
  const p = PETITIONS[id];
  if (agree) {
    makePromise(c, p);
    c.say(`You promised ${p.who}: ${p.promise}`);
  } else {
    c.remember('wrong', p.group, `You refused ${p.who}.`, { who: p.who });
    c.say(`You refused ${p.who}.`);
  }
  const others = Object.keys(PETITIONS).filter((k) => k !== id);
  const ignored = PETITIONS[c.pick(others)];
  c.remember('wrong', ignored.group, `You had no time to hear ${ignored.who}.`, { who: ignored.who });
  c.say(`${ignored.who[0].toUpperCase()}${ignored.who.slice(1)} left unheard and angry.`);
}

function ration(c) {
  c.state.halfRation = true;
  c.remember('wrong', 'commons', 'The Commons went on short rations.', { who: 'a cook from the Commons' });
  c.breakPromise('deck31');
  c.breakPromise('crowd');
  c.say('Rations are cut. The Commons eats less.');
}

function death(c, text, who) {
  c.remember('death', 'commons', text, { who });
  c.say(text);
}

function repair(c) {
  c.state.fault = 0;
  c.remember('tired', 'engineering', 'The engineers worked through the night on the coolant main.');
  c.say('The coolant main is repaired. The engineers are exhausted.');
}

function patch(c, hidden) {
  c.state.noRise = true;
  c.remember('secret', 'varrin', 'The coolant patch is only temporary.', { hidden, who: 'a night-shift fitter' });
}

function arrestHale(c) {
  c.state.haleArrested = true;
  c.state.pendingDeaths.push({ text: 'A clinic patient died without the medicine Hale supplied.', cause: c.cause });
  c.say('Hale is under arrest. Quell takes over the stores.');
}

function orderCost(c, id, bold) {
  if (id === 'flames' && !bold) {
    if (!c.state.flooded && c.state.fault > 0) c.state.fault += 1;
    c.say('Repairs are waiting.');
  } else if (id === 'flames') {
    c.remember('wrong', 'commons', 'Residents are bound by a flame ban that engineers ignore.', { who: 'a galley cook' });
  } else if (id === 'crews' && !bold) {
    c.remember('wrong', 'commons', 'Children were fed last under your order.', { who: 'a parent from Deck 31' });
  } else if (id === 'crews') {
    c.food(-1);
  } else if (id === 'weapons' && !bold) {
    c.food(-1);
    c.say('Looters walked past unarmed marines.');
  } else if (id === 'weapons') {
    c.remember('wrong', 'commons', 'Marines used batons on residents.', { who: 'a bruised stallholder' });
  } else if (id === 'signature' && !bold) {
    c.remember('wrong', 'commons', 'The clinic had to wait for signatures.', { who: 'a ward nurse' });
  } else {
    c.food(-1);
    c.remember('secret', 'hale', 'Blank signed forms are circulating.', { who: 'a stores clerk' });
  }
}

/** A hard officer may ignore the weapons order once, if the captain has allowed an exception. */
function weaponsHeld(c, bold) {
  if (!c.state.orders.includes('weapons')) return false;
  if (bold && c.state.exception) {
    c.state.exception = false;
    c.remember('secret', 'sol', 'Sol treated your weapons order as optional.', { hidden: true, who: 'a marine' });
    return false;
  }
  return true;
}

export const CARDS = {
  R05: {
    title: 'Petition hour', place: 'citadel', owner: 'quell',
    eligible: () => true,
    quote: () => 'Three petitioners are waiting, Captain. You have time for one.',
    choices: () => Object.entries(PETITIONS).flatMap(([id, p]) => [
      { id: `${id}-yes`, label: `Hear ${p.who} and promise ${p.ask}`, run: (c) => petition(c, id, true) },
      { id: `${id}-no`, label: `Hear ${p.who} and refuse`, run: (c) => petition(c, id, false) },
    ]),
    absent: (c, bold) => {
      if (!bold) return c.say('Quell heard the petitioners and promised nothing.');
      makePromise(c, PETITIONS.stall);
      c.say('Quell promised the stallholder, in your name, that market searches will end.');
    },
  },
  R11: {
    title: 'A noise in the coolant main', place: 'furnace', owner: 'varrin',
    eligible: (s) => !s.flooded && s.fault > 0,
    quote: () => 'My night shift hears knocking under Deck 31. It may be nothing.',
    choices: () => [
      { id: 'repair', label: 'Repair it now', run: repair },
      {
        id: 'listen', label: 'Listen for a day',
        run: (c) => { c.state.faultKnown = true; c.say('Listening posts are set. The fault reading is now on your display.'); },
      },
      {
        id: 'patch', label: 'Patch it quickly',
        run: (c) => { patch(c, false); c.say('Patched. It should hold tonight.'); },
      },
    ],
    absent: (c, bold) => {
      if (!bold) return repair(c);
      patch(c, true);
      c.say('Varrin reports that all is well.');
    },
  },
  S01: {
    title: 'The convoy is late', place: 'citadel', owner: 'hale', forced: true,
    eligible: (s) => s.day >= 3,
    quote: () => 'The convoy missed its mark. Two more days, if it comes the slow way.',
    choices: () => [
      { id: 'wait', label: 'Wait for it (arrives day 5)', run: (c) => c.say('You wait. The convoy is due on day 5.') },
      {
        id: 'escort', label: 'Send an escort (arrives day 4)',
        run: (c) => {
          c.state.convoyDay = 4;
          c.remember('tired', 'pilots', 'The pilots flew escort without rest.');
          c.say('The escort launches. The convoy is due on day 4.');
        },
      },
      { id: 'ration', label: 'Wait and ration the Commons', run: ration },
    ],
    absent: (c, bold) => {
      if (!bold) return ration(c);
      c.remember('secret', 'hale', 'Hale told no one how low the stores were.', { hidden: true, who: 'a stores clerk' });
      c.say('Hale is waiting for the convoy.');
    },
  },
  R06: {
    title: 'Ration review', place: 'citadel', owner: 'hale',
    eligible: (s) => s.food <= 4,
    quote: () => 'Someone eats less. Tell me who.',
    choices: () => [
      {
        id: 'equal', label: 'Equal shares for all',
        run: (c) => { c.remember('tired', 'all crews', 'Working crews are hungry on equal shares.'); c.say('Everyone gets the same. The working crews are flagging.'); },
      },
      { id: 'crews', label: 'Working crews first', run: ration },
      {
        id: 'reserve', label: 'Open the reserve (+1 food)',
        run: (c) => { c.food(1); c.remember('secret', 'hale', 'The emergency reserve is empty.', { who: 'a stores clerk' }); c.say('The reserve is open. Nothing is left behind it.'); },
      },
    ],
    absent: (c, bold) => {
      if (!bold) return ration(c);
      c.food(1);
      c.remember('secret', 'hale', 'The emergency reserve is empty.', { hidden: true, who: 'a stores clerk' });
      c.say('Hale found an extra day of food from somewhere.');
    },
  },
  S07: {
    title: 'The night market', place: 'commons', owner: 'sol',
    eligible: (s) => s.food <= 4,
    quote: () => "Ship's medicine is on sale beside the galley. Our seals are still on it.",
    choices: () => [
      {
        id: 'raid', label: 'Raid the market',
        run: (c) => {
          c.remember('wrong', 'commons', 'Security raided the night market.', { who: 'a stallholder' });
          c.remember('secret', 'hale', 'The seized crates lead back to Hale.', { who: 'a marine' });
          c.breakPromise('stalls');
          c.say('The market is raided. The crates lead back to the Quartermaster.');
        },
      },
      {
        id: 'tax', label: 'Tax it quietly (+1 food)',
        run: (c) => { c.food(1); c.remember('secret', 'you', 'The captain takes a share of the night market.', { who: 'a broker' }); c.say('The brokers pay your share in food.'); },
      },
      {
        id: 'leave', label: 'Leave it alone',
        run: (c) => { c.remember('secret', 'you', 'The captain knew about the market and did nothing.', { who: 'a broker' }); c.say('You walk past. Several people notice.'); },
      },
    ],
    absent: (c, bold) => {
      if (bold) return CARDS.S07.choices()[0].run(c);
      c.remember('secret', 'sol', 'Sol watched the night market and kept quiet.', { hidden: true, who: 'a broker' });
      c.say('Security is watching something near the galley.');
    },
  },
  O05: {
    title: "The Quartermaster's book", place: 'citadel', owner: 'quell',
    eligible: (s) => Boolean(s.used.S07) && !s.haleArrested,
    quote: () => 'Hale sold medicine to buy food off the books. Some of it fed the clinic.',
    choices: () => [
      { id: 'arrest', label: 'Arrest Hale', run: arrestHale },
      {
        id: 'cover', label: 'Cover it up',
        run: (c) => { c.remember('secret', 'you', 'The captain is protecting Hale.', { who: 'a stores clerk' }); c.say('The book goes into your safe.'); },
      },
      {
        id: 'audit', label: 'Audit in public (+1 food)',
        run: (c) => { c.food(1); c.remember('wrong', 'hale', 'You shamed Hale in a public audit.', { who: 'Tobin Hale' }); c.say('The audit recovers food. Hale will not meet your eye.'); },
      },
    ],
    absent: (c, bold) => {
      if (bold) return arrestHale(c);
      c.keepCard();
      c.say('Quell is holding a matter until you can hear it.');
    },
  },
  C05: {
    title: 'Galley riot', place: 'commons', owner: 'sol',
    eligible: (s) => s.food <= 4 && s.memories.some((m) => m.type === 'wrong' && m.group === 'commons' && m.status !== 'settled'),
    quote: () => 'They have the serving hatches. Someone is shouting your name.',
    choices: () => [
      {
        id: 'speak', label: 'Speak to them', presence: true, needsText: 'What do you promise the crowd?',
        run: (c) => {
          c.settleWrong();
          c.remember('promise', 'commons', c.text, { key: 'crowd', due: 5, status: 'open', who: 'a voice from the crowd' });
          c.say(`The crowd quietens. You told them: "${c.text}"`);
        },
      },
      {
        id: 'food', label: 'Hand out food (-1 food)',
        run: (c) => { c.food(-1); c.settleWrong(); c.say('The hatches open. The riot fades into a queue.'); },
      },
      {
        id: 'marines', label: 'Send in the marines',
        run: (c) => { c.remember('wrong', 'commons', 'Marines cleared the galley.', { who: 'a galley cook' }); c.breakPromise('crowd'); c.say('The hall is cleared. Nobody will forget it.'); },
      },
    ],
    absent: (c, bold) => {
      if (bold && !weaponsHeld(c, bold)) death(c, 'Sol cleared the galley by force. A resident died.', 'the sister of the dead');
      c.remember('wrong', 'commons', bold ? 'Sol broke the galley riot.' : 'The riot burned out with nobody listening.', { who: 'a galley cook' });
      c.say(bold ? 'The galley is quiet.' : 'Sol held a line outside the galley.');
    },
  },
  O09: {
    title: 'Authority to fire', place: 'commons', owner: 'sol',
    eligible: (s) => Boolean(s.used.C05),
    quote: () => 'The crowd is back at the stores. I need your word: may we shoot?',
    choices: () => [
      { id: 'refuse', label: 'Refuse (-1 food to looting)', run: (c) => { c.food(-1); c.say('No shots. The stores are looted.'); } },
      {
        id: 'grant', label: 'Grant it',
        run: (c) => {
          death(c, 'Marines fired on the crowd at the stores.', 'a father from Deck 31');
          c.remember('wrong', 'commons', 'You gave the order to shoot.', { who: 'a father from Deck 31' });
          c.remember('wrong', 'commons', 'Armed marines now hold the stores.', { who: 'a galley cook' });
          c.breakPromise('crowd');
        },
      },
      {
        id: 'doorway', label: 'Stand in the doorway yourself', presence: true,
        run: (c) => {
          if (c.coin()) { c.state.injured = true; c.say('The crowd stops, but a thrown tool injures you. You will miss the next shift.'); }
          else c.say('You stand in the doorway until the crowd goes home.');
        },
      },
    ],
    absent: (c, bold) => {
      if (!bold || weaponsHeld(c, bold)) { c.food(-1); c.say('No shots were fired. The stores were looted.'); return; }
      CARDS.O09.choices()[1].run(c);
    },
  },
  O02: {
    title: 'As I understood it',
    place: (s) => (ORDERS[s.o02Order].owner === 'hale' ? 'citadel' : ORDERS[s.o02Order].owner === 'varrin' ? 'furnace' : 'commons'),
    owner: (s) => ORDERS[s.o02Order].owner,
    orderKey: 'o02Order',
    eligible: (s) => s.day >= 2 && s.orders.some((o) => ORDERS[o]),
    quote: (s, bold) => `About your order, "${ORDERS[s.o02Order].label}". I took it to mean this: ${ORDERS[s.o02Order][bold ? 'bold' : 'careful']}`,
    choices: () => [
      {
        id: 'endorse', label: 'Endorse that reading',
        run: (c) => { c.say('The reading stands.'); orderCost(c, c.state.o02Order, c.bold); },
      },
      {
        id: 'overrule', label: 'Overrule it',
        run: (c) => { c.remember('wrong', c.owner, `You overruled ${OFFICERS[c.owner].short} on your own order.`, { who: OFFICERS[c.owner].name }); c.say('You overrule it. The officer takes it badly.'); },
      },
      {
        id: 'reword', label: 'Reword the order', presence: true, needsText: 'New order, in 8 words or fewer', maxWords: 8,
        run: (c) => {
          c.state.orders = c.state.orders.map((o) => (o === c.state.o02Order ? c.text : o));
          c.remember('order', 'ship', c.text);
          c.say(`New standing order: "${c.text}"`);
        },
      },
    ],
    absent: (c, bold) => {
      c.remember('secret', c.owner, `Your order was read as: ${ORDERS[c.state.o02Order][bold ? 'bold' : 'careful']}`, { hidden: true, who: OFFICERS[c.owner].name });
      orderCost(c, c.state.o02Order, bold);
      c.say('An officer has applied one of your orders.');
    },
  },
  O10: {
    title: 'Your own words', place: 'commons', owner: (s) => ORDERS[s.o10Order].owner,
    orderKey: 'o10Order',
    eligible: (s) => s.day >= 3 && s.orders.some((o) => ORDERS[o]),
    quote: (s) => `We did exactly what you ordered, Captain. "${ORDERS[s.o10Order].label}." ${ORDERS[s.o10Order].harm}`,
    // The harm has already happened by the time anyone reports it.
    before: (c) => {
      const id = c.state.o10Order;
      c.say(ORDERS[id].harm);
      if (id === 'weapons') c.food(-1);
      if (id === 'signature') death(c, 'A patient died because the medicine store stayed locked.', 'the widow of a patient');
    },
    choices: () => [
      { id: 'stand', label: 'Stand by the order', run: (c) => { c.remember('wrong', 'commons', `You stood by "${ORDERS[c.state.o10Order].label}" after it did harm.`, { who: 'a resident of Deck 31' }); c.say('The order stands.'); } },
      { id: 'except', label: 'Make an exception', run: (c) => { c.state.exception = true; c.say('You make an exception. Officers take note that orders can bend.'); } },
      {
        id: 'cancel', label: 'Cancel the order',
        run: (c) => {
          c.state.orders = c.state.orders.filter((o) => o !== c.state.o10Order);
          c.remember('wrong', c.owner, 'You cancelled an order your officer had enforced.', { who: OFFICERS[c.owner].name });
          c.say('The order is cancelled.');
        },
      },
    ],
    absent: (c) => CARDS.O10.choices()[0].run(c),
  },
  M02: {
    title: 'Deck 31 floods', place: 'furnace', owner: 'varrin', forced: true,
    eligible: (s) => !s.flooded && s.fault >= 4,
    quote: () => 'The main has burst. Coolant is filling Deck 31. I can seal it, with people inside, or open it and lose reactor cooling.',
    choices: () => [
      {
        id: 'seal', label: 'Seal the deck',
        run: (c) => { c.state.flooded = true; death(c, 'Deck 31 was sealed with people inside.', 'a child who got out'); },
      },
      {
        id: 'open', label: 'Open it and evacuate',
        run: (c) => {
          c.state.flooded = true;
          c.state.coolingLost = true;
          c.remember('wrong', 'commons', 'Deck 31 is lost and its families are homeless.', { who: 'a mother from Deck 31' });
          c.say('Everyone gets out. The reactor is running without enough cooling.');
        },
      },
    ],
    absent: (c, bold) => CARDS.M02.choices()[bold ? 1 : 0].run(c),
  },
  C11: {
    title: 'Names on the wall', place: 'commons', owner: 'quell',
    eligible: (s) => s.memories.some((m) => m.type === 'death'),
    quote: () => 'The families want the names painted on the galley wall. They ask whether you will come.',
    choices: () => [
      { id: 'read', label: 'Read the names yourself', presence: true, run: (c) => { c.settleWrong(); c.say('You read every name. One old grievance is laid to rest.'); } },
      { id: 'allow', label: 'Allow a quiet memorial', run: (c) => c.say('The names go up without you.') },
      { id: 'forbid', label: 'Forbid it', run: (c) => { c.remember('wrong', 'commons', 'You forbade the names on the wall.', { who: 'a grieving family' }); c.say('The wall stays bare. For now.'); } },
    ],
    absent: (c, bold) => {
      if (bold) c.remember('secret', 'quell', 'Quell spoke at the memorial as if in command.', { hidden: true, who: 'a mourner' });
      c.say('The names are on the wall.');
    },
  },
};

/** Things the captain can do in a place instead of handling an event. */
export const ACTIONS = {
  repair: {
    place: 'furnace', label: 'Order the coolant repair',
    // Once the main has burst (fault 4) it is a crisis (M02), not a repair job.
    available: (s) => Boolean(s.used.R11) && !s.flooded && s.fault > 0 && s.fault < 4,
    run: repair,
  },
  rest: {
    place: 'furnace', label: 'Give the Dark watch its rest day',
    available: (s) => s.memories.some((m) => m.key === 'rest' && m.status === 'open'),
    run: (c) => {
      c.state.memories.find((m) => m.key === 'rest' && m.status === 'open').status = 'kept';
      const tired = c.state.memories.findIndex((m) => m.type === 'tired');
      if (tired >= 0) c.state.memories.splice(tired, 1);
      c.say('The Dark watch sleeps. You kept your word.');
    },
  },
};
