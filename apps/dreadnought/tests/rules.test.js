import assert from 'node:assert/strict';
import { test } from 'node:test';

import { CARDS, ORDERS } from '../app/static/js/cards.js';
import {
  actionsFor, choicesFor, endings, newGame, ownerOf, playShift, quoteFor, swapOrders, takeCommand, witnesses,
} from '../app/static/js/rules.js';

/** A game in play with every officer set to careful (false) or bold (true). */
function game({ bold = false, orders = [], seed = 1 } = {}) {
  const g = newGame(seed);
  for (const o of Object.values(g.officers)) o.bold = bold;
  return takeCommand(g, orders);
}

/** Plays a whole run with random legal moves. On even seeds the captain never orders the coolant repair. */
function autoplay(seed, seen) {
  let x = seed * 7919 + 1;
  const roll = (n) => { x = (x * 48271) % 2147483647; return x % n; };
  const any = (list) => list[roll(list.length)];
  const g = newGame(seed);
  const negligent = seed % 2 === 0;
  // Not sort() with a random comparator: how often that calls roll() depends on the JavaScript engine.
  const left = Object.keys(ORDERS);
  const orders = Array.from({ length: roll(3) }, () => left.splice(roll(left.length), 1)[0]);
  takeCommand(g, orders);
  let turns = 0;
  while (g.phase === 'play') {
    assert.ok((turns += 1) <= 15, `seed ${seed}: run did not finish`);
    for (const id of g.offers) {
      assert.ok(quoteFor(g, id).length > 0);
      assert.ok(!quoteFor(g, id).includes('undefined'), `seed ${seed}: ${id} quote`);
    }
    const move = {};
    if (!g.injured) {
      const allowed = (id) => !(negligent && id === 'repair');
      const actions = actionsFor(g).filter((a) => allowed(a.id));
      const kind = roll(10);
      if (kind < 7 && g.offers.length) {
        move.cardId = any(g.offers);
        const choice = any(choicesFor(g, move.cardId).filter((c) => allowed(c.id)));
        move.choiceId = choice.id;
        if (choice.needsText) move.text = 'Everyone eats tonight';
        seen.choices.add(`${move.cardId}:${choice.id}`);
      } else if (kind < 9 && actions.length) {
        move.actionId = any(actions).id;
        seen.actions.add(move.actionId);
      }
      const other = g.offers.find((id) => id !== move.cardId);
      if (other && roll(2)) {
        const sendable = choicesFor(g, other).filter((c) => !c.presence && allowed(c.id));
        move.remote = { cardId: other, choiceId: any(sendable).id };
      }
    }
    g.offers.forEach((id) => seen.cards.add(id));
    playShift(g, move);
    assert.ok(g.food >= 0);
  }
  for (const e of endings(g)) seen.endings.add(e.title);
  assert.ok(witnesses(g).length <= 3);
  return g;
}

test('2,000 random runs finish, and every card, action and ending appears', () => {
  const seen = { cards: new Set(), choices: new Set(), actions: new Set(), endings: new Set() };
  for (let seed = 1; seed <= 2000; seed += 1) autoplay(seed, seen);
  assert.deepEqual([...seen.cards].sort(), Object.keys(CARDS).sort());
  assert.deepEqual([...seen.actions].sort(), ['repair', 'rest']);
  for (const title of ['Deck 31 lost', 'Held together', 'Mutiny']) assert.ok(seen.endings.has(title), title);
});

test('the same seed and moves give the same run', () => {
  const empty = () => ({ cards: new Set(), choices: new Set(), actions: new Set(), endings: new Set() });
  assert.deepEqual(autoplay(42, empty()), autoplay(42, empty()));
});

test('a run starts with the coolant noise and the petitions', () => {
  assert.deepEqual(game().offers, ['R11', 'R05']);
});

test('repairing the main removes the fault', () => {
  const g = game();
  playShift(g, { cardId: 'R11', choiceId: 'repair' });
  assert.equal(g.fault, 0);
});

test('an ignored fault bursts on day 4 and forces the flood crisis', () => {
  const g = game();
  playShift(g, { cardId: 'R11', choiceId: 'listen' });
  while (g.day < 4) playShift(g, {});
  assert.equal(g.fault, 4);
  assert.ok(g.offers.includes('M02'));
  assert.ok(!actionsFor(g).some((a) => a.id === 'repair'));
});

test('a proud engineer patches quietly when the captain is elsewhere', () => {
  const g = game({ bold: true });
  playShift(g, { cardId: 'R05', choiceId: 'mother-yes' });
  assert.ok(g.memories.some((m) => m.type === 'secret' && m.hidden));
  assert.equal(g.fault, 1);
});

test('the late convoy is offered on day 3 and escort brings it on day 4', () => {
  const g = game();
  playShift(g, { cardId: 'R11', choiceId: 'repair' });
  while (g.day < 3) playShift(g, {});
  assert.ok(g.offers.includes('S01'));
  playShift(g, { cardId: 'S01', choiceId: 'escort' });
  assert.equal(g.convoyDay, 4);
});

test('rationing breaks the promise made to Deck 31', () => {
  const g = game();
  playShift(g, { cardId: 'R05', choiceId: 'mother-yes' });
  while (g.day < 3) playShift(g, {});
  playShift(g, { cardId: 'S01', choiceId: 'ration' });
  assert.equal(g.memories.find((m) => m.key === 'deck31').status, 'broken');
  assert.ok(g.results.some((r) => r.startsWith('Promise broken')));
});

test('a rest promise that is ignored is broken after day 3', () => {
  const g = game();
  playShift(g, { cardId: 'R05', choiceId: 'fitter-yes' });
  while (g.day < 4) playShift(g, {});
  assert.equal(g.memories.find((m) => m.key === 'rest').status, 'broken');
});

test('a remote order cannot use a choice that needs the captain there', () => {
  const g = game();
  g.offers = ['R11', 'C05'];
  assert.throws(() => playShift(g, { cardId: 'R11', choiceId: 'repair', remote: { cardId: 'C05', choiceId: 'speak' } }), /in person/);
});

test('a bold officer twists a remote order', () => {
  const g = game({ bold: true });
  g.offers = ['R05', 'R11'];
  playShift(g, { cardId: 'R05', choiceId: 'mother-yes', remote: { cardId: 'R11', choiceId: 'repair' } });
  assert.equal(g.fault, 0); // the message was carried out
  assert.ok(g.memories.some((m) => m.text.startsWith('Varrin cut corners')));
});

test('an invalid move changes nothing', () => {
  const g = game();
  const before = structuredClone(g);
  g.offers = ['C05'];
  before.offers = ['C05'];
  assert.throws(() => playShift(g, { cardId: 'C05', choiceId: 'speak', text: '   ' }), /Say something/);
  assert.deepEqual(g, before);
});

test('Quell covers the stores after Hale is arrested', () => {
  const g = game();
  g.haleArrested = true;
  assert.equal(ownerOf(g, 'R06'), 'quell');
});

test('the weapons order stops a hard security chief from killing', () => {
  const g = game({ bold: true, orders: ['weapons'] });
  g.offers = ['C05'];
  playShift(g, {});
  assert.ok(!g.memories.some((m) => m.type === 'death'));
});

test('standing orders are limited to two and change only at the start of a day', () => {
  assert.throws(() => game({ orders: ['flames', 'crews', 'weapons'] }), /at most 2/);
  const g = game({ orders: ['flames'] });
  swapOrders(g, ['crews']);
  assert.throws(() => swapOrders(g, ['flames']), /once/);
});
