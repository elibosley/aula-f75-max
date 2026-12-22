'use strict';

const actions = {
  empty: {name: 'Empty tile', short: 'Empty', icon: 'plus', group: 'onboard'},
  play: {name: 'Play / pause', short: 'Media', icon: 'play', group: 'media', setting: 'playing', values: ['Paused', 'Playing']},
  mic: {name: 'Mute microphone', short: 'Mic', icon: 'mic', group: 'studio', setting: 'muted', values: ['Live', 'Muted']},
  'open-calendar': {name: 'Open Calendar', short: 'Calendar', icon: 'calendar', group: 'studio', result: 'Calendar opened'},
  'open-calculator': {name: 'Open Calculator', short: 'Calculator', icon: 'calculator', group: 'studio', result: 'Calculator opened'},
  'open-notes': {name: 'Open Notes', short: 'Notes', icon: 'notes', group: 'studio', result: 'Notes opened'},
  notifications: {name: 'Toggle Focus', short: 'Focus', icon: 'moon', group: 'studio', setting: 'focused', values: ['Off', 'On']},
  lighting: {name: 'Toggle keyboard lights', short: 'Lights', icon: 'light', group: 'onboard', setting: 'lighting', values: ['Off', 'On']},
  page: {name: 'Switch action page', short: 'Page', icon: 'grid', group: 'onboard'},
  previous: {name: 'Previous track', short: 'Previous', icon: 'previous', group: 'media', result: 'Previous track requested'},
  next: {name: 'Next track', short: 'Next', icon: 'next', group: 'media', result: 'Next track requested'},
  down: {name: 'Volume down', short: 'Vol down', icon: 'volume-down', group: 'media', volumeChange: -10},
  up: {name: 'Volume up', short: 'Vol up', icon: 'volume-up', group: 'media', volumeChange: 10},
  display: {name: 'Dim screen', short: 'Screen', icon: 'screen', group: 'onboard', setting: 'dim', values: ['Normal', 'Dim']},
  battery: {name: 'Show battery', short: 'Battery', icon: 'battery', group: 'onboard', result: 'Battery: 84% in simulation'},
};

const icons = {
  plus: 'M12 5v14M5 12h14',
  play: 'M5 4l9 8-9 8zM18 5v14M21 5v14',
  mic: 'M9 5a3 3 0 016 0v6a3 3 0 01-6 0zM5 11a7 7 0 0014 0M12 18v3m-3 0h6',
  calendar: 'M4 6h16v14H4zM8 4v4m8-4v4M4 10h16m-11 5h2m3 0h2',
  calculator: 'M6 3h12v18H6zM8 7h8m-8 5h2m4 0h2m-8 4h2m4 0h2',
  notes: 'M6 3h10l3 3v15H6zM9 9h7m-7 4h7m-7 4h5',
  moon: 'M20 16a8 8 0 01-12-10 8 8 0 1012 10z',
  light: 'M12 3v3m0 12v3m9-9h-3M3 12h3m12.4-6.4-2.1 2.1m-8.6 8.6-2.1 2.1m0-12.8 2.1 2.1m8.6 8.6 2.1 2.1M12 9a3 3 0 100 6 3 3 0 000-6z',
  grid: 'M4 4h6v6H4zm10 0h6v6h-6zm0 10h6v6h-6zM4 14h6v6H4z',
  previous: 'M6 5v14m13-14L9 12l10 7z',
  next: 'M18 5v14M5 5l10 7-10 7z',
  'volume-up': 'M4 9h4l4-4v14l-4-4H4zm14 0v6m-3-3h6',
  'volume-down': 'M4 9h4l4-4v14l-4-4H4zm11 3h6',
  screen: 'M3 5h18v12H3zm5 15h8m-4-3v3',
  battery: 'M3 7h16v10H3zm18 3v4M6 10h7v4H6z',
};

const models = {l99: {size: '320 × 480', slots: 12}, s75: {size: '135 × 240', slots: 6}};
const colors = {lavender: 'Lavender', rose: 'Rose', mint: 'Mint', sky: 'Sky', peach: 'Peach'};
const groups = {studio: 'Studio actions · USB', media: 'Media keys', onboard: 'Onboard controls'};
const companionIds = ['starlight', 'anime-guy', 'keyboard-dog', 'little-robot'];
const transports = {usb: 'USB Setup', bluetooth: 'Bluetooth', offline: 'Offline'};
const defaults = [
  ['play', 'mic', 'open-calendar', 'notifications', 'lighting', 'page', 'open-calculator', 'open-notes', 'down', 'up', 'display', 'battery'],
  ['notifications', 'mic', 'display', 'down', 'lighting', 'page', 'open-calendar', 'open-calculator', 'open-notes', 'play', 'up', 'battery'],
];
const storageKey = 'f75-studio-action-deck-simulator-v2';

function readTile(tile) {
  if (!tile || !Object.hasOwn(actions, tile.action)) return {action: 'empty', label: '', icon: '', color: 'lavender'};
  return {
    action: tile.action,
    label: typeof tile.label === 'string' ? tile.label.trim().slice(0, 18) : '',
    icon: Object.hasOwn(icons, tile.icon) ? tile.icon : '',
    color: Object.hasOwn(colors, tile.color) ? tile.color : 'lavender',
  };
}

function readProfiles() {
  let saved;
  try { saved = JSON.parse(localStorage.getItem(storageKey)); } catch {}
  const decks = {};
  for (const [key, model] of Object.entries(models)) {
    const pages = saved?.decks?.[key];
    decks[key] = Array.isArray(pages) && pages.length
      ? pages.slice(0, 8).map((page, index) => ({
        name: (typeof page?.name === 'string' && page.name.trim().slice(0, 18)) || 'Page ' + (index + 1),
        tiles: Array.from({length: model.slots}, (_, slot) => readTile(page?.tiles?.[slot])),
      }))
      : defaults.map((page, index) => ({
        name: index === 0 ? 'Desk' : 'Focus',
        tiles: page.slice(0, model.slots).map((action, slot) => ({action, label: '', color: Object.keys(colors)[slot % 5]})),
      }));
  }
  return {decks, companion: companionIds.includes(saved?.companion) ? saved.companion : 'starlight'};
}

const profiles = readProfiles();
const state = {
  model: 'l99', page: 0, selected: 0, transport: 'usb', mode: 'customize', view: 'deck',
  transportEpoch: 0, outcomes: new Map(), playing: false, muted: false, focused: false,
  lighting: true, dim: false, volume: 60,
};
const $ = id => document.getElementById(id);
const panel = $('panel');
const tiles = $('tiles');
const assignment = $('assignment');
const device = $('device');
const transport = $('host');
const draftLabel = $('tile-label');
const iconPicker = $('tile-icon');
const currentPages = () => profiles.decks[state.model];
const currentPage = () => currentPages()[state.page];
const labelFor = tile => tile.label || actions[tile.action].short;
const editing = () => state.transport === 'usb' && state.mode === 'customize';
const speak = text => { $('activity').textContent = text; };
let draftColor = 'lavender';
let dragging;
let nativeWired;
let checkingUsb = false;
let characterMotion;
let characterImage;
let visitorImage;
let visitorMotion;
let cheerUntil = 0;
let shownFrame = -1;

function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(profiles));
    return true;
  } catch {
    return false;
  }
}

function confirmChange(text) {
  speak(save() ? text : text + ' Browser storage is unavailable for this session.');
}

function supported(action) {
  return action !== actions.empty && (action.group === 'onboard'
    || (action.group === 'media' && state.transport !== 'offline')
    || state.transport === 'usb');
}

function actionState(id) {
  const action = actions[id];
  if (id === 'empty') return ['ready', ''];
  if (!supported(action)) return ['unavailable', state.transport === 'offline' ? 'Offline' : 'USB only'];
  const result = state.outcomes.get(id);
  if (result === 'pending') return ['pending', 'Running…'];
  if (result === 'error') return ['error', 'Retry'];
  const value = action.setting ? action.values[Number(state[action.setting])]
    : action.volumeChange ? state.volume + '%' : result === 'success' ? 'Done' : '';
  return [result || 'ready', value];
}

function makeIcon(id) {
  const namespace = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(namespace, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.8');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  const path = document.createElementNS(namespace, 'path');
  path.setAttribute('d', icons[id]);
  svg.append(path);
  return svg;
}

const tileViews = Array.from({length: models.l99.slots}, (_, i) => {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'tile';
  const icon = document.createElement('span');
  const name = document.createElement('span');
  name.className = 'tile-name';
  const value = document.createElement('span');
  value.className = 'tile-value';
  button.append(icon, name, value);
  button.addEventListener('click', () => {
    if (editing()) select(i);
    else if (state.model === 'l99') runTile(i);
  });
  button.addEventListener('dragstart', event => {
    if (!editing()) return;
    dragging = i;
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', String(i + 1));
  });
  button.addEventListener('dragover', event => {
    if (!editing() || dragging === undefined || dragging === i) return;
    event.preventDefault();
    button.dataset.drop = 'true';
  });
  button.addEventListener('dragleave', () => { delete button.dataset.drop; });
  button.addEventListener('drop', event => {
    event.preventDefault();
    delete button.dataset.drop;
    if (editing() && dragging !== undefined) moveTile(dragging, i);
    dragging = undefined;
  });
  button.addEventListener('dragend', () => {
    dragging = undefined;
    for (const tile of tileViews) delete tile.button.dataset.drop;
  });
  tiles.append(button);
  return {button, icon, name, value};
});

iconPicker.add(new Option('Default for action', ''));
for (const id of Object.keys(icons))
  iconPicker.add(new Option(id[0].toUpperCase() + id.slice(1).replaceAll('-', ' '), id));

const quickViews = Array.from({length: 3}, () => {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'tile';
  const icon = document.createElement('span');
  const name = document.createElement('span');
  name.className = 'tile-name';
  button.append(icon, name);
  button.addEventListener('click', () => runTile(Number(button.dataset.slot)));
  $('home-quick').append(button);
  return {button, icon, name};
});

const empty = new Option(actions.empty.name, 'empty');
assignment.add(empty);
for (const [group, title] of Object.entries(groups)) {
  const options = document.createElement('optgroup');
  options.label = title;
  for (const [id, action] of Object.entries(actions)) {
    if (action.group === group && id !== 'empty') options.append(new Option(action.name, id));
  }
  assignment.append(options);
}

const swatches = Object.entries(colors).map(([id, label]) => {
  const button = document.createElement('button');
  button.type = 'button';
  button.setAttribute('aria-label', label);
  button.title = label;
  button.style.setProperty('--tile-color', 'var(--tile-' + id + ')');
  button.addEventListener('click', () => { draftColor = id; updatePalette(); });
  $('palette').append(button);
  return {button, id};
});

function updatePalette() {
  for (const {button, id} of swatches) button.setAttribute('aria-pressed', String(id === draftColor));
}

function syncEditor() {
  const tile = currentPage().tiles[state.selected];
  $('editor-heading').textContent = 'Tile ' + (state.selected + 1);
  $('rename-page').value = currentPage().name;
  assignment.value = tile.action;
  draftLabel.value = tile.label;
  iconPicker.value = tile.icon || '';
  draftLabel.placeholder = actions[tile.action].short;
  draftColor = tile.color;
  $('move-earlier').disabled = state.selected === 0;
  $('move-later').disabled = state.selected === currentPage().tiles.length - 1;
  updatePalette();
}

function render() {
  const model = models[state.model];
  document.querySelector('.device-stage').dataset.model = state.model;
  panel.dataset.view = state.view;
  panel.dataset.transport = state.transport;
  panel.dataset.dim = String(state.dim);
  panel.dataset.lighting = String(state.lighting);
  $('screen-size').textContent = model.size;
  $('panel-host').textContent = transports[state.transport];
  $('panel-page').textContent = currentPage().name;
  $('home-summary').hidden = state.view !== 'home';
  const ready = currentPage().tiles.map((tile, slot) => ({tile, slot}))
    .filter(({tile}) => supported(actions[tile.action]));
  $('home-actions').textContent = ready.length + (ready.length === 1 ? ' action ready' : ' actions ready');
  $('home-quick').hidden = state.view !== 'home' || !ready.length;
  if (state.view === 'home') {
    const picks = [
      ...ready.filter(({tile}) => actions[tile.action].group === 'media'),
      ...ready.filter(({tile}) => actions[tile.action].group !== 'media'),
    ];
    for (const [i, view] of quickViews.entries()) {
      const pick = picks[i];
      view.button.hidden = !pick;
      if (!pick) continue;
      const {tile, slot} = pick;
      view.button.disabled = actionState(tile.action)[0] === 'pending';
      view.button.dataset.slot = slot;
      view.button.style.setProperty('--tile-color', 'var(--tile-' + tile.color + ')');
      const icon = tile.icon || actions[tile.action].icon;
      if (view.icon.dataset.id !== icon) {
        view.icon.replaceChildren(makeIcon(icon));
        view.icon.dataset.id = icon;
      }
      view.name.textContent = labelFor(tile);
    }
  }
  tiles.hidden = state.view !== 'deck';
  $('home-tab').setAttribute('aria-pressed', String(state.view === 'home'));
  $('deck-tab').setAttribute('aria-pressed', String(state.view === 'deck'));
  $('wheel').hidden = state.model !== 's75' || state.view !== 'deck';
  const usb = state.transport === 'usb';
  $('mode-switch').hidden = !usb;
  $('settings-heading').textContent = usb ? 'Customize deck'
    : state.transport === 'bluetooth' ? 'Bluetooth actions' : 'Offline actions';
  $('page-settings').hidden = $('editor').hidden = $('add-page').hidden = !usb;
  const availableList = $('available-actions');
  availableList.hidden = usb;
  if (!usb) {
    availableList.replaceChildren(...ready.map(({tile}) => {
      const item = document.createElement('li');
      const name = document.createElement('span');
      const source = document.createElement('span');
      name.textContent = labelFor(tile);
      source.textContent = actions[tile.action].group === 'media' ? 'Media key' : 'Onboard';
      item.append(makeIcon(tile.icon || actions[tile.action].icon), name, source);
      return item;
    }));
  }
  $('customize').disabled = state.transport !== 'usb';
  $('customize').setAttribute('aria-pressed', String(editing()));
  $('try-actions').setAttribute('aria-pressed', String(!editing()));
  $('page-settings').disabled = $('tile-settings').disabled = !editing();
  $('add-page').disabled = !editing() || currentPages().length === 8;
  $('setup-hint').textContent = state.transport === 'usb'
    ? editing() ? 'Pick a tile, then edit it here. Drag tiles to reorder them.' : 'Try the shortcuts. Switch to Customize to edit them.'
    : state.transport === 'bluetooth' ? 'Media keys and onboard controls are available. Choose USB to edit the deck.'
      : 'Your companion and onboard controls are available offline.';
  $('host-mic').disabled = $('fail-next').disabled = state.transport === 'offline';
  $('host-mic').textContent = state.muted ? 'Unmute mic on computer' : 'Mute mic on computer';
  for (const [i, tile] of currentPage().tiles.entries()) {
    const view = tileViews[i];
    const action = actions[tile.action];
    const [status, value] = actionState(tile.action);
    view.button.dataset.state = status;
    view.button.dataset.selected = String(state.selected === i);
    view.button.style.setProperty('--tile-color', 'var(--tile-' + tile.color + ')');
    view.button.draggable = editing();
    view.button.tabIndex = state.model === 's75' && !editing() ? -1 : 0;
    view.button.setAttribute('aria-disabled', String(!editing() && (!supported(action) || status === 'pending')));
    view.button.setAttribute('aria-label', labelFor(tile) + (value ? ', ' + value : ''));
    const icon = tile.icon || action.icon;
    if (view.icon.dataset.id !== icon) {
      view.icon.replaceChildren(makeIcon(icon));
      view.icon.dataset.id = icon;
    }
    view.name.textContent = labelFor(tile);
    view.value.textContent = value;
  }
  for (const [i, view] of tileViews.entries()) view.button.hidden = i >= model.slots;
}

function select(index) {
  state.selected = index;
  syncEditor();
  render();
}

function updatePages() {
  $('page').replaceChildren(...currentPages().map((page, index) => new Option(page.name, index)));
  $('page').value = state.page;
}

function changePage(index) {
  state.page = index;
  updatePages();
  select(0);
}

function moveTile(from, to) {
  const deck = currentPage().tiles;
  if (!editing() || from === to || from < 0 || to < 0 || from >= deck.length || to >= deck.length) return;
  const [tile] = deck.splice(from, 1);
  deck.splice(to, 0, tile);
  select(to);
  confirmChange(labelFor(tile) + ' moved to tile ' + (to + 1) + '.');
}

function setTransport(kind) {
  state.transport = kind;
  transport.value = kind;
  state.transportEpoch++;
  state.outcomes.clear();
  state.mode = kind === 'usb' ? 'customize' : 'try';
  state.view = kind === 'usb' ? 'deck' : 'home';
  updatePages();
  select(0);
  speak(kind === 'usb' ? 'USB setup is ready. Choose a tile to customize.'
    : kind === 'bluetooth' ? 'Bluetooth use. Open Actions for media keys and onboard controls.'
      : 'Offline. Your companion and onboard controls are ready.');
}

function apply(id) {
  const action = actions[id];
  if (id === 'page') {
    changePage((state.page + 1) % currentPages().length);
    speak(currentPage().name + ' page is active.');
    return;
  }
  if (action.setting) state[action.setting] = !state[action.setting];
  if (action.volumeChange) state.volume = Math.min(100, Math.max(0, state.volume + action.volumeChange));
  state.outcomes.set(id, 'success');
  cheerUntil = performance.now() + 700;
  render();
  speak((action.result || action.name + ': ' + actionState(id)[1]) + '.');
}

function runTile(index) {
  const {action: id} = currentPage().tiles[index];
  const action = actions[id];
  if (!supported(action) || state.outcomes.get(id) === 'pending') return;
  select(index);
  if (action.group === 'onboard') return apply(id);
  const epoch = state.transportEpoch;
  const shouldFail = $('fail-next').checked;
  $('fail-next').checked = false;
  state.outcomes.set(id, 'pending');
  render();
  speak('Running ' + action.name + '…');
  setTimeout(() => {
    if (epoch !== state.transportEpoch) return;
    if (!shouldFail) return apply(id);
    state.outcomes.set(id, 'error');
    render();
    speak(action.name + ' failed. Try the action again.');
  }, 280);
}

function showView(view) {
  state.view = view;
  render();
}

function moveWheel(offset) {
  const count = currentPage().tiles.length;
  select((state.selected + offset + count) % count);
}

function pressWheel() {
  if (editing()) {
    assignment.focus();
    speak('Editing tile ' + (state.selected + 1) + '.');
  } else runTile(state.selected);
}

device.addEventListener('change', () => { state.model = device.value; changePage(0); });
transport.addEventListener('change', () => setTransport(transport.value));
$('customize').onclick = () => { state.mode = 'customize'; showView('deck'); };
$('try-actions').onclick = () => { state.mode = 'try'; showView('deck'); };
$('home-tab').onclick = () => showView('home');
$('deck-tab').onclick = () => showView('deck');
$('previous').onclick = () => moveWheel(-1);
$('next').onclick = () => moveWheel(1);
$('press').onclick = pressWheel;
panel.addEventListener('keydown', event => {
  if (event.target !== panel || state.model !== 's75' || state.view !== 'deck') return;
  if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') moveWheel(-1);
  else if (event.key === 'ArrowRight' || event.key === 'ArrowDown') moveWheel(1);
  else if (event.key === 'Enter' || event.key === ' ') pressWheel();
  else return;
  event.preventDefault();
});

$('page').addEventListener('change', event => changePage(Number(event.target.value)));
$('add-page').onclick = () => {
  const pages = currentPages();
  if (!editing() || pages.length === 8) return;
  pages.push({name: 'Page ' + (pages.length + 1),
    tiles: Array.from({length: models[state.model].slots}, () => readTile(null))});
  changePage(pages.length - 1);
  confirmChange(currentPage().name + ' added.');
  $('rename-page').focus();
};
$('rename-page').addEventListener('change', event => {
  const name = event.target.value.trim().slice(0, 18);
  if (!editing() || !name) {
    event.target.value = currentPage().name;
    return;
  }
  currentPage().name = name;
  updatePages();
  render();
  confirmChange('Page renamed to ' + name + '.');
});
$('move-earlier').onclick = () => moveTile(state.selected, state.selected - 1);
$('move-later').onclick = () => moveTile(state.selected, state.selected + 1);
assignment.addEventListener('change', () => { draftLabel.placeholder = actions[assignment.value].short; });
$('editor').addEventListener('submit', event => {
  event.preventDefault();
  if (!editing()) return;
  const tile = readTile({action: assignment.value, label: draftLabel.value, icon: iconPicker.value, color: draftColor});
  currentPage().tiles[state.selected] = tile;
  syncEditor();
  render();
  confirmChange(labelFor(tile) + ' saved to tile ' + (state.selected + 1) + '.');
});
$('host-mic').onclick = () => apply('mic');

const quiet = matchMedia('(prefers-reduced-motion: reduce)');
const characterCanvas = $('companion');
const visitorCanvas = $('visitor');
const assetRoot = new URL('../assets/characters/', location.href);
const image = async url => {
  const resource = new Image();
  resource.src = url;
  await resource.decode();
  return resource;
};
async function loadJson(url) {
  const response = await fetch(url, {cache: 'no-cache'});
  if (!response.ok) throw new Error('Could not load simulator data');
  return response.json();
}

async function useCompanion(entry) {
  profiles.companion = entry.id;
  for (const button of $('character-picker').children)
    button.setAttribute('aria-pressed', String(button.dataset.id === entry.id));
  $('companion-name').textContent = entry.name;
  $('character-description').textContent = entry.description;
  $('pet').setAttribute('aria-label', 'Play with ' + entry.name);
  try {
    const folder = new URL(entry.id + '/', assetRoot);
    const [manifest, sprite] = await Promise.all([
      loadJson(new URL('manifest.json', folder)), image(new URL('firmware-sprites-80.png', folder)),
    ]);
    if (profiles.companion !== entry.id) return;
    characterImage = sprite;
    characterMotion = new CompanionMotion.Motion(manifest, 42, performance.now());
    shownFrame = -1;
    animate();
  } catch {
    if (profiles.companion === entry.id) $('character-description').textContent = 'Could not load ' + entry.name + '.';
  }
}

async function loadCompanions() {
  const catalog = await loadJson(new URL('index.json', assetRoot));
  for (const id of companionIds) {
    const entry = catalog.characters.find(item => item.id === id);
    if (!entry) continue;
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.id = id;
    const avatar = document.createElement('img');
    avatar.alt = '';
    avatar.addEventListener('load', () => { avatar.dataset.ready = 'true'; });
    avatar.src = new URL(id + '/idle.png', assetRoot);
    button.append(avatar, entry.name);
    button.onclick = () => {
      useCompanion(entry);
      confirmChange(entry.name + ' is on your screen.');
    };
    $('character-picker').append(button);
    if (id === profiles.companion) useCompanion(entry);
  }
  try {
    visitorImage = await image(new URL('visiting-cat/sprites-20.png', assetRoot));
    visitorMotion = new CompanionMotion.Visitor(91, performance.now());
  } catch {}
}

function animate() {
  if (!characterMotion || document.hidden) return;
  const now = performance.now();
  const frame = !quiet.matches && now < cheerUntil ? 4 : characterMotion.tick(now, quiet.matches).frame;
  if (frame !== shownFrame) {
    const context = characterCanvas.getContext('2d');
    context.clearRect(0, 0, 80, 80);
    context.drawImage(characterImage, frame % 3 * 80, Math.floor(frame / 3) * 80, 80, 80, 0, 0, 80, 80);
    characterCanvas.dataset.frame = frame;
    shownFrame = frame;
  }
  if (!visitorMotion) return;
  const visit = visitorMotion.tick(now, quiet.matches);
  visitorCanvas.hidden = !visit.visible;
  if (!visit.visible) return;
  const context = visitorCanvas.getContext('2d');
  context.clearRect(0, 0, 20, 20);
  context.drawImage(visitorImage, visit.frame % 4 * 20, Math.floor(visit.frame / 4) * 20, 20, 20, 0, 0, 20, 20);
  visitorCanvas.style.left = (visit.x / 128 * 100) + '%';
  visitorCanvas.style.transform = visit.flip ? 'scaleX(-1)' : '';
}

$('pet').onclick = () => {
  if (!characterMotion) return;
  characterMotion.tap(performance.now());
  animate();
};
setInterval(animate, 90);
function setClock() {
  $('home-clock').textContent = new Date().toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
}
setClock();
setInterval(setClock, 15000);

// Only Studio's loopback page can query its native HID inventory. The public page
// simulates transports and makes no hardware requests.
async function checkUsb() {
  if (document.hidden || checkingUsb) return;
  checkingUsb = true;
  try {
    const catalog = await loadJson('/api/studio/actions');
    const wired = catalog.device?.usb_detected === true;
    if (wired && !nativeWired) {
      state.model = device.value = 'l99';
      state.page = 0;
      setTransport('usb');
    } else if (!wired && nativeWired && state.transport === 'usb') {
      setTransport('offline');
    }
    nativeWired = wired;
    $('connection-status').textContent = wired ? 'Wired L99 detected · USB setup preview' : 'Studio · no wired L99 detected';
    $('connection-status').parentElement.dataset.live = String(wired);
  } catch {
    $('connection-status').textContent = 'Studio USB inventory unavailable';
    $('connection-status').parentElement.dataset.live = 'false';
  } finally {
    checkingUsb = false;
  }
}

changePage(0);
loadCompanions().catch(() => { $('character-description').textContent = 'Could not load the companion gallery.'; });
if (location.protocol === 'http:' && location.hostname === '127.0.0.1') {
  checkUsb();
  setInterval(checkUsb, 2000);
}
