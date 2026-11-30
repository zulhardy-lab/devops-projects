// Screen code. It only reads the game state and calls the rules.
// All text goes in through textContent, never innerHTML, because players type some of it.

import { CARDS, OFFICERS, ORDERS, PLACES } from './cards.js';
import {
  LAST_DAY, MAX_ORDERS, SHIFTS, actionsFor, choicesFor, endings, newGame, ownerOf, placeOf,
  playShift, quoteFor, swapOrders, takeCommand, witnesses,
} from './rules.js';

const SVG = 'http://www.w3.org/2000/svg';
const $ = (id) => document.getElementById(id);

const FACES = {
  varrin: { bg: '#4a3519', coat: '#b0752a', skin: '#9c6a4c', hair: '#d9d4cc' },
  hale: { bg: '#23423a', coat: '#3b7a63', skin: '#e0ac88', hair: '#8a8f99' },
  sol: { bg: '#4a2530', coat: '#8e3b3b', skin: '#ce9470', hair: '#2a1d1a' },
  quell: { bg: '#2c2a52', coat: '#5b55a8', skin: '#b97f5e', hair: '#171320' },
};

let game;
let view; // what the panel is showing: { place, entered, ordering, report }

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...children.flat().filter((c) => c != null && c !== false));
  return el;
}

function s(tag, attrs, parent) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  parent?.append(el);
  return el;
}

function portrait(id) {
  const f = FACES[id];
  const svg = s('svg', { viewBox: '0 0 108 124', class: 'portrait', 'aria-hidden': 'true' });
  s('rect', { width: 108, height: 124, fill: f.bg }, svg);
  s('path', { d: 'M12 124 Q16 82 54 80 Q92 82 96 124 Z', fill: f.coat }, svg);
  s('rect', { x: 44, y: 64, width: 20, height: 22, fill: f.skin }, svg);
  s('ellipse', { cx: 54, cy: 46, rx: 25, ry: 29, fill: f.skin }, svg);
  s('path', { d: 'M28 44 Q26 12 56 14 Q84 12 80 46 Q68 26 52 28 Q36 30 28 44 Z', fill: f.hair }, svg);
  for (const cx of [44, 65]) s('circle', { cx, cy: 46, r: 3, fill: '#1b1b22' }, svg);
  s('path', { d: 'M37 37 L50 40 M59 40 L72 37', stroke: f.hair, 'stroke-width': 2.5, fill: 'none' }, svg);
  s('path', { d: 'M44 63 H65', stroke: '#6e3f30', 'stroke-width': 2.5, fill: 'none' }, svg);
  s('path', { d: 'M40 86 L54 104 L68 86', stroke: '#efb547', 'stroke-width': 3, fill: 'none' }, svg);
  return svg;
}

function drawSky() {
  for (let i = 0; i < 60; i += 1) s('circle', { cx: (i * 97) % 256 + 2, cy: (i * 151) % 474 + 3, r: i % 7 ? 0.9 : 1.6 }, $('stars'));
  const blocks = [[100, 110, 6, 1], [84, 174, 10, 2], [74, 240, 11, 3], [106, 286, 5, 1], [88, 380, 8, 1]];
  for (const [x, y, columns, rows] of blocks) {
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < columns; c += 1) {
        s('rect', { x: x + c * 11, y: y + r * 11, width: 5, height: 4, fill: (c * 3 + r * 5) % 4 ? '#ffd98a' : '#4d648c' }, $('windows'));
      }
    }
  }
}

const cardsAt = (place) => game.offers.filter((id) => placeOf(game, id) === place);

function renderStatus() {
  const items = [];
  if (game.phase !== 'setup') {
    const crates = h('span', { class: 'crates', 'aria-hidden': 'true' });
    for (let i = 0; i < Math.ceil(game.food); i += 1) crates.append(h('i', { class: i + 1 > game.food ? 'half' : null }));
    items.push(
      h('strong', {}, game.phase === 'hearing' ? 'The hearing' : `Day ${game.day} of ${LAST_DAY}, ${SHIFTS[game.shift]} watch`),
      h('span', {}, 'Food', crates, `${game.food} days`, game.food <= 4 ? h('span', { class: 'warn' }, ' (shortage)') : null),
    );
    if (game.faultKnown && game.fault > 0 && !game.flooded) items.push(h('span', { class: 'warn' }, `Coolant fault ${game.fault} of 4`));
    for (const o of game.orders) items.push(h('span', { class: 'pill' }, ORDERS[o]?.label ?? o));
  }
  $('status').replaceChildren(...items);
}

function renderShip() {
  for (const place of Object.keys(PLACES)) {
    const el = $(`place-${place}`);
    const waiting = game.phase === 'play' && !view.report && cardsAt(place).length > 0;
    el.classList.toggle('waiting', waiting);
    el.classList.toggle('selected', game.phase === 'play' && view.place === place);
    el.setAttribute('aria-label', `${PLACES[place]}${waiting ? ', someone is waiting' : ''}`);
  }
}

function renderLog() {
  $('logbox').hidden = game.log.length === 0 || game.phase !== 'play';
  const rows = [...game.log].reverse().map((e) => h('li', { class: e.text.startsWith('Promise broken') ? 'bad' : null },
    h('span', {}, `Day ${e.day}, ${SHIFTS[e.shift]}: `), e.text));
  $('log').replaceChildren(...rows);
}

/** A button group for choosing up to two standing orders. */
function orderPicker(selected, onDone, label, extra = []) {
  const chosen = new Set(selected);
  const ids = [...new Set([...Object.keys(ORDERS), ...selected])];
  const note = h('p', { class: 'muted', role: 'status' }, `Choose up to ${MAX_ORDERS}.`);
  const grid = h('div', { class: 'orders' }, ids.map((id) => {
    const button = h('button', {
      type: 'button', 'aria-pressed': String(chosen.has(id)),
      onclick: () => {
        if (chosen.has(id)) chosen.delete(id);
        else if (chosen.size < MAX_ORDERS) chosen.add(id);
        else { note.textContent = `Only ${MAX_ORDERS} orders. Remove one first.`; return; }
        button.setAttribute('aria-pressed', String(chosen.has(id)));
        note.textContent = `${chosen.size} of ${MAX_ORDERS} chosen.`;
      },
    }, ORDERS[id]?.label ?? id);
    return button;
  }));
  return [grid, note, h('div', { class: 'row' }, h('button', { type: 'button', class: 'primary', onclick: () => onDone([...chosen]) }, label), extra)];
}

function setupPanel() {
  return [
    h('h2', {}, 'You command the Ninth Bastion'),
    h('p', {}, 'Five days. Forty-one thousand people. You can only be in one place at a time.'),
    h('p', { class: 'muted' }, 'Your standing orders stay in force, and your officers will interpret them.'),
    ...orderPicker([], (orders) => { takeCommand(game, orders); view = {}; render(); }, 'Take command'),
  ];
}

function reportPanel() {
  return [
    h('h2', {}, 'What happened'),
    ...view.report.map((line) => h('p', { class: line.startsWith('Promise broken') ? 'bad' : line.startsWith('Elsewhere') ? 'muted' : null }, line)),
    h('button', { type: 'button', class: 'primary', onclick: () => { view = {}; render(); } }, game.phase === 'hearing' ? 'Face the hearing' : 'Continue'),
  ];
}

/** Choosing one short order to send to another waiting event. */
function remotePicker(exceptCard) {
  const others = game.offers.filter((id) => id !== exceptCard);
  if (!others.length || game.injured) return null;
  const select = h('select', { id: 'remote' }, h('option', { value: '' }, 'Send no order'),
    others.map((id) => {
      const owner = OFFICERS[ownerOf(game, id)];
      return h('optgroup', { label: `${owner.name}: ${CARDS[id].title}` },
        choicesFor(game, id).filter((c) => !c.presence).map((c) => h('option', { value: `${id}|${c.id}` }, c.label)));
    }));
  return h('div', { class: 'remote' }, h('label', { for: 'remote', class: 'muted' }, 'Send one order elsewhere. Unsent matters are decided without you.'), select);
}

function play(move) {
  const value = $('remote')?.value;
  if (value) {
    const [cardId, choiceId] = value.split('|');
    move.remote = { cardId, choiceId };
  }
  try {
    playShift(game, move);
  } catch (error) {
    const box = $('error');
    if (box) box.textContent = error.message;
    return;
  }
  view = game.results.length ? { report: game.results } : {};
  render();
}

function cardView(cardId) {
  const ownerId = ownerOf(game, cardId);
  const owner = OFFICERS[ownerId];
  const input = h('input', { type: 'text', id: 'words', maxlength: 120 });
  const inputBox = h('div', { class: 'choices', hidden: true }, h('label', { for: 'words' }, ''), input, h('div', {}));
  const choose = (choice) => {
    if (!choice.needsText) return play({ cardId, choiceId: choice.id });
    inputBox.hidden = false;
    inputBox.firstChild.textContent = choice.needsText;
    inputBox.lastChild.replaceChildren(h('button', {
      type: 'button', class: 'primary', onclick: () => play({ cardId, choiceId: choice.id, text: input.value }),
    }, 'Say it'));
    input.focus();
  };
  return [
    h('div', { class: 'who' }, portrait(ownerId), h('div', {}, h('h2', {}, owner.name), h('p', { class: 'muted' }, `${owner.role}. ${CARDS[cardId].title}.`))),
    h('p', { class: 'quote' }, `“${quoteFor(game, cardId)}”`),
    h('div', { class: 'choices' }, choicesFor(game, cardId).map((c) => h('button', { type: 'button', onclick: () => choose(c) }, c.label))),
    inputBox,
    remotePicker(cardId),
    h('p', { id: 'error', class: 'bad', role: 'alert' }),
  ];
}

function placeView(place) {
  const here = cardsAt(place);
  if (view.entered && here.includes(view.entered)) return cardView(view.entered);
  const actions = actionsFor(game).filter((a) => a.place === place);
  return [
    h('h2', {}, PLACES[place]),
    here.map((id) => {
      const owner = OFFICERS[ownerOf(game, id)];
      return h('div', { class: 'who' }, portrait(ownerOf(game, id)), h('div', {},
        h('p', {}, `${owner.name}, ${owner.role}, is waiting.`),
        h('button', { type: 'button', class: 'primary', disabled: game.injured, onclick: () => { view.entered = id; render(); } }, 'Go there and listen')));
    }),
    actions.map((a) => h('div', { class: 'choices' }, h('button', { type: 'button', onclick: () => play({ actionId: a.id }) }, `${a.label} (uses this shift)`))),
    !here.length && !actions.length ? h('p', { class: 'muted' }, 'Nobody needs you here right now.') : null,
    actions.length ? remotePicker(null) : null,
    h('p', { id: 'error', class: 'bad', role: 'alert' }),
    h('button', { type: 'button', onclick: () => { view = {}; render(); } }, 'Back'),
  ];
}

function bridgeView() {
  if (view.ordering) {
    return [
      h('h2', {}, 'Change standing orders'),
      ...orderPicker(game.orders, (orders) => { swapOrders(game, orders); view = {}; render(); }, 'Confirm orders',
        h('button', { type: 'button', onclick: () => { view = {}; render(); } }, 'Keep current orders')),
    ];
  }
  if (game.injured) {
    return [h('h2', {}, 'You are injured'), h('p', {}, 'Your officers handle this shift without you.'),
      h('button', { type: 'button', class: 'primary', onclick: () => play({}) }, 'Recover')];
  }
  const waiting = game.offers.map((id) => `${OFFICERS[ownerOf(game, id)].role} in the ${PLACES[placeOf(game, id)]}`);
  return [
    h('h2', {}, 'Where will you go?'),
    h('p', {}, waiting.length ? `Waiting for you: ${waiting.join('; ')}.` : 'Nobody is waiting, but there is work you could do in the Furnace.'),
    h('p', { class: 'muted' }, 'Choose a place on the ship.'),
    remotePicker(null),
    h('div', { class: 'row' },
      h('button', { type: 'button', onclick: () => play({}) }, 'Stay on the bridge'),
      game.shift === 0 && !game.swappedToday ? h('button', { type: 'button', onclick: () => { view = { ordering: true }; render(); } }, 'Change standing orders') : null),
    h('p', { id: 'error', class: 'bad', role: 'alert' }),
  ];
}

function hearingPanel() {
  const answers = {
    'Take the blame': 'The room goes quiet. Some of them believe you.',
    'Defend the choice': 'You give your reasons. The witness does not look away.',
    'Name the officer': 'Your officers hear their names. They will remember it.',
  };
  const testimony = witnesses(game).map((m, i) => {
    const reply = h('p', { class: 'muted', role: 'status' });
    const line = m.status === 'broken' ? `You gave your word: “${m.text}” You broke it.`
      : m.status === 'kept' ? `You gave your word: “${m.text}” You kept it.` : m.text;
    return h('div', { class: 'witness' },
      h('p', { class: 'muted' }, `Witness ${i + 1}: ${m.who ?? 'a member of the crew'}`),
      h('p', { class: 'quote' }, line),
      h('p', { class: 'muted' }, `Cause: ${m.brokenBy ?? m.cause}`),
      h('div', { class: 'row' }, Object.entries(answers).map(([label, text]) => h('button', { type: 'button', onclick: () => { reply.textContent = text; } }, label))),
      reply);
  });
  const officers = Object.entries(OFFICERS).map(([id, o]) => h('li', {}, `${o.name} was ${game.officers[id].bold ? o.bold : o.careful}.`));
  return [
    h('h2', {}, 'The hearing'),
    ...endings(game).map((e) => h('div', { class: 'ending' }, h('strong', {}, e.title), h('p', {}, e.text))),
    ...testimony,
    h('div', { class: 'witness' }, h('h2', {}, 'What you did not know'), h('ul', {}, officers),
      h('ul', {}, game.memories.filter((m) => m.hidden).map((m) => h('li', {}, `Day ${m.day}: ${m.text}`)))),
    h('details', {}, h('summary', {}, 'Full ship log, with causes'),
      h('ul', {}, game.log.map((e) => h('li', {}, `Day ${e.day}, ${SHIFTS[e.shift]}: ${e.text} `, h('span', { class: 'muted' }, e.cause))))),
    h('p', { class: 'muted' }, `Run number ${game.seed}. Add ?seed=${game.seed} to the address to replay it.`),
    h('button', { type: 'button', class: 'primary', onclick: () => start() }, 'Command again'),
  ];
}

function render() {
  renderStatus();
  renderShip();
  renderLog();
  let content;
  if (view.report) content = reportPanel();
  else if (game.phase === 'setup') content = setupPanel();
  else if (game.phase === 'hearing') content = hearingPanel();
  else content = view.place ? placeView(view.place) : bridgeView();
  $('panel').replaceChildren(...content.flat().filter(Boolean));
}

function start(seed = crypto.getRandomValues(new Uint32Array(1))[0]) {
  game = newGame(seed);
  view = {};
  render();
}

function selectPlace(place) {
  if (game.phase !== 'play' || view.report || view.ordering) return;
  // Once you have gone to someone, you stay until you answer.
  if (view.entered) return;
  view = { place };
  render();
}

for (const el of document.querySelectorAll('.place')) {
  el.addEventListener('click', () => selectPlace(el.dataset.place));
  el.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectPlace(el.dataset.place); }
  });
}

function showHelp(open) {
  $('helpbox').hidden = !open;
  $('help').setAttribute('aria-expanded', String(open));
}
$('help').addEventListener('click', () => showHelp($('helpbox').hidden));
$('helpclose').addEventListener('click', () => { showHelp(false); $('help').focus(); });

drawSky();
// Open for a new player; the "How to play" button brings it back at any time.
showHelp(true);
const requested = new URLSearchParams(location.search).get('seed');
start(requested && /^\d+$/.test(requested) ? Number(requested) : undefined);
