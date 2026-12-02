'use strict';

const actions = {
  play: { name: 'Play / pause', short: 'Media', scope: 'Computer', setting: 'playing', values: ['Paused', 'Playing'] },
  mic: { name: 'Mute microphone', short: 'Mic', scope: 'Computer', setting: 'muted', values: ['Live', 'Muted'] },
  'open-calendar': { name: 'Open Calendar', short: 'Calendar', scope: 'Computer', result: 'Calendar opened' },
  'open-calculator': { name: 'Open Calculator', short: 'Calculator', scope: 'Computer', result: 'Calculator opened' },
  'open-notes': { name: 'Open Notes', short: 'Notes', scope: 'Computer', result: 'Notes opened' },
  notifications: { name: 'Toggle Focus', short: 'Focus', scope: 'Computer', setting: 'focused', values: ['Off', 'On'] },
  lighting: { name: 'Toggle keyboard lights', short: 'Lights', scope: 'Onboard', setting: 'lighting', values: ['Off', 'On'] },
  page: { name: 'Switch action page', short: 'Page', scope: 'Onboard' },
  previous: { name: 'Previous track', short: 'Previous', scope: 'Computer', result: 'Previous track requested' },
  next: { name: 'Next track', short: 'Next', scope: 'Computer', result: 'Next track requested' },
  down: { name: 'Volume down', short: 'Vol −', scope: 'Computer', volumeChange: -10 },
  up: { name: 'Volume up', short: 'Vol +', scope: 'Computer', volumeChange: 10 },
  display: { name: 'Dim screen', short: 'Screen', scope: 'Onboard', setting: 'dim', values: ['Normal', 'Dim'] },
  battery: { name: 'Show battery', short: 'Battery', scope: 'Onboard', result: 'Battery: 84% in simulation' },
};

const desk = ['play', 'mic', 'open-calendar', 'notifications', 'lighting', 'page', 'open-calculator', 'open-notes', 'down', 'up', 'display', 'battery'];
const focus = ['notifications', 'mic', 'display', 'down', 'lighting', 'page', 'open-calendar', 'open-calculator', 'open-notes', 'play', 'up', 'battery'];
const models = {
  l99: { size: '320 × 480', slots: 12, touch: true },
  s75: { size: '135 × 240', slots: 6, touch: false },
};
const profiles = { l99: { desk: [...desk], focus: [...focus] }, s75: { desk: desk.slice(0, 6), focus: focus.slice(0, 6) } };

const state = {
  model: 'l99',
  page: 'desk',
  selected: 0,
  connected: true,
  connectionEpoch: 0,
  playing: false,
  muted: false,
  focused: false,
  lighting: true,
  dim: false,
  volume: 60,
  outcomes: new Map(),
};

const byId = (id) => document.getElementById(id);
const list = byId('action-list');
const tiles = byId('tiles');
const panel = byId('panel');
const keyboard = document.querySelector('.device-stage');
const assignment = byId('assignment');
const editorTitle = byId('editor-heading');
const activity = byId('activity');
const connections = byId('host');
const hostMic = byId('host-mic');
const failNext = byId('fail-next');

const rowFor = (index) => profiles[state.model][state.page][index];
const pageLabel = () => state.page === 'desk' ? 'Desk' : 'Focus';
const speak = (message) => { activity.textContent = message; };

function actionState(id) {
  const action = actions[id];
  if (action.scope === 'Computer' && !state.connected) {
    return { key: 'unavailable', desktop: 'Computer disconnected', panel: 'Offline' };
  }
  const outcome = state.outcomes.get(id);
  if (outcome === 'pending') return { key: 'pending', desktop: 'Running…', panel: 'Wait…' };
  if (outcome === 'error') return { key: 'error', desktop: 'Failed · Retry', panel: 'Retry' };
  const key = outcome === 'success' ? 'success' : 'ready';
  if (action.setting) {
    const value = action.values[Number(state[action.setting])];
    return { key, desktop: value, panel: value };
  }
  if (action.volumeChange) {
    const value = state.volume + '%';
    return { key, desktop: value, panel: value };
  }
  if (id === 'page') return { key, desktop: 'Open ' + (state.page === 'desk' ? 'Focus' : 'Desk'), panel: 'Switch' };
  return { key, desktop: key === 'success' ? 'Done' : 'Ready', panel: key === 'success' ? 'Done' : 'Ready' };
}

function changePage(next) {
  state.page = next;
  state.selected = 0;
  render();
}

function selectTile(index) {
  state.selected = index;
  render();
}

function moveTile(offset) {
  const limit = models[state.model].slots;
  selectTile((state.selected + offset + limit) % limit);
}

function apply(id) {
  const action = actions[id];
  if (id === 'page') {
    changePage(state.page === 'desk' ? 'focus' : 'desk');
    speak(pageLabel() + ' page is active.');
    return;
  }
  if (action.setting) state[action.setting] = !state[action.setting];
  if (action.volumeChange) state.volume = Math.min(100, Math.max(0, state.volume + action.volumeChange));
  state.outcomes.set(id, 'success');
  render();
  const feedback = action.result || action.name + ': ' + actionState(id).desktop;
  speak(feedback + '.');
}

function runTile(index) {
  selectTile(index);
  const id = rowFor(index);
  const action = actions[id];
  if (action.scope === 'Onboard') {
    apply(id);
    return;
  }
  if (!state.connected) {
    speak('Reconnect the simulated computer to run ' + action.name + '.');
    return;
  }
  if (state.outcomes.get(id) === 'pending') return;
  const epoch = state.connectionEpoch;
  const shouldFail = failNext.checked;
  failNext.checked = false;
  state.outcomes.set(id, 'pending');
  render();
  speak('Running ' + action.name + '…');
  window.setTimeout(() => {
    if (epoch !== state.connectionEpoch || shouldFail) {
      state.outcomes.set(id, 'error');
      render();
      speak(action.name + ' failed. Check the connection and retry.');
      return;
    }
    apply(id);
  }, 280);
}

for (const [id, action] of Object.entries(actions)) assignment.add(new Option(action.name, id));

function createElement(tag, className, parent) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  parent.append(element);
  return element;
}

const rows = [];
for (let index = 0; index < models.l99.slots; index++) {
  const entry = createElement('li', '', list);
  const row = createElement('button', '', entry);
  const order = createElement('span', 'order', row);
  order.textContent = String(index + 1);
  order.setAttribute('aria-hidden', 'true');
  const description = createElement('span', '', row);
  const name = createElement('span', 'action-name', description);
  const kind = createElement('span', 'action-kind', description);
  const result = createElement('span', 'action-state', row);
  row.addEventListener('click', () => selectTile(index));

  const tile = createElement('button', 'tile', tiles);
  const tileName = createElement('span', 'tile-name', tile);
  const tileValue = createElement('span', 'tile-value', tile);
  tile.addEventListener('click', () => {
    if (models[state.model].touch) runTile(index);
    else selectTile(index);
  });
  rows.push({ entry, row, name, kind, result, tile, tileName, tileValue });
}

function render() {
  const model = models[state.model];
  keyboard.dataset.model = state.model;
  byId('device').value = state.model;
  byId('page').value = state.page;
  byId('screen-size').textContent = model.size;
  byId('panel-page').textContent = pageLabel();
  byId('panel-host').textContent = state.connected ? (model.touch ? 'Host ready' : 'USB') : 'Offline';
  byId('panel-footer').textContent = model.touch ? 'Tap to run' : 'Turn · Press';
  byId('input-hint').textContent = model.touch
    ? 'Tap a tile to simulate touchscreen input.'
    : 'Turn to select. Press to run. Touch is unavailable for this model.';
  byId('wheel').hidden = model.touch;
  panel.tabIndex = model.touch ? -1 : 0;
  panel.setAttribute('aria-label', model.touch ? 'Touchscreen simulation' : 'Wheel simulation. Use arrow keys and Enter.');
  assignment.value = rowFor(state.selected);
  editorTitle.textContent = 'Tile ' + (state.selected + 1);
  connections.value = state.connected ? 'connected' : 'disconnected';
  failNext.disabled = !state.connected;
  hostMic.disabled = !state.connected;
  hostMic.textContent = state.muted ? 'Unmute mic on computer' : 'Mute mic on computer';

  for (const [index, row] of rows.entries()) {
    const visible = index < model.slots;
    row.entry.hidden = row.tile.hidden = !visible;
    if (!visible) continue;
    const id = rowFor(index);
    const action = actions[id];
    const outcome = actionState(id);
    const selected = index === state.selected;
    row.row.setAttribute('aria-pressed', String(selected));
    row.name.textContent = action.name;
    row.kind.textContent = action.scope;
    row.result.textContent = outcome.desktop;
    row.result.dataset.state = outcome.key;
    row.tile.dataset.selected = String(selected);
    row.tile.dataset.state = outcome.key;
    row.tile.tabIndex = model.touch ? 0 : -1;
    row.tile.setAttribute('aria-label', action.name + ', ' + outcome.desktop);
    row.tile.setAttribute('aria-disabled', String(outcome.key === 'pending' || outcome.key === 'unavailable'));
    row.tileName.textContent = action.short;
    row.tileValue.textContent = outcome.panel;
  }
}

panel.addEventListener('keydown', (event) => {
  if (models[state.model].touch || event.target !== panel) return;
  const callbacks = {
    ArrowLeft: () => moveTile(-1),
    ArrowRight: () => moveTile(1),
    ArrowUp: () => moveTile(-1),
    ArrowDown: () => moveTile(1),
    Enter: () => runTile(state.selected),
    ' ': () => runTile(state.selected),
  };
  const handle = callbacks[event.key];
  if (!handle) return;
  event.preventDefault();
  handle();
});

for (const link of document.querySelectorAll('.sidebar a')) {
  link.addEventListener('click', () => {
    document.querySelector('.sidebar [aria-current]').removeAttribute('aria-current');
    link.setAttribute('aria-current', 'location');
  });
}
byId('previous').addEventListener('click', () => moveTile(-1));
byId('next').addEventListener('click', () => moveTile(1));
byId('press').addEventListener('click', () => runTile(state.selected));
byId('page').addEventListener('change', (event) => changePage(event.target.value));
byId('device').addEventListener('change', (event) => {
  state.model = event.target.value;
  changePage('desk');
  speak('Previewing ' + event.target.selectedOptions[0].text + '.');
});
connections.addEventListener('change', () => {
  state.connected = connections.value === 'connected';
  state.connectionEpoch++;
  render();
  speak(state.connected ? 'Simulated computer connected.' : 'Simulated computer disconnected. Onboard actions are available.');
});
hostMic.addEventListener('click', () => {
  state.muted = !state.muted;
  state.outcomes.set('mic', 'success');
  render();
  speak('Computer reported the microphone is ' + (state.muted ? 'muted.' : 'live.'));
});
byId('editor').addEventListener('submit', (event) => {
  event.preventDefault();
  const id = assignment.value;
  profiles[state.model][state.page][state.selected] = id;
  render();
  speak(actions[id].name + ' assigned to tile ' + (state.selected + 1) + '.');
});
render();
