'use strict';

const element = id => document.getElementById(id);
const model = element('action-model');
const page = element('action-page');
const screen = element('action-screen');
const result = element('screen-result');
const host = element('screen-host');
const connection = element('action-connection');
const reconnect = element('action-reconnect');
const slots = element('action-slots');
const wheel = element('wheel-controls');
const tiles = element('action-tiles');
const SCREEN_BRIGHTNESS = 'screen-brightness';
const SWITCH_PAGE = 'switch-page';
const localActions = new Map([[SCREEN_BRIGHTNESS, 'Screen brightness'], [SWITCH_PAGE, 'Switch page']]);
const stateLabels = {
  ready: 'Ready',
  pending: 'Running…',
  success: 'Done',
  error: 'Failed',
  unavailable: 'Unavailable',
};

let actions = new Map(localActions);
let csrf;
let available = false;
let busy = false;
let selected = 0;
let assignments = [];
let brightness = 100;
let buttons = [];

function storageKey() {
  return 'f75-studio-preview-actions-' + model.value + '-' + page.value;
}

function readAssignments() {
  const requested = page.value === 'focus'
    ? ['open-notes', 'open-calendar', SCREEN_BRIGHTNESS, SWITCH_PAGE]
    : ['open-calendar', 'open-calculator', 'open-notes', SCREEN_BRIGHTNESS, SWITCH_PAGE];
  const count = model.value === 'l99' ? 12 : 6;
  const defaults = Array.from({length: count}, (_, index) =>
    actions.has(requested[index]) ? requested[index] : '');
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey()));
    return defaults.map((fallback, index) => saved?.[index] === '' || actions.has(saved?.[index]) ? saved[index] : fallback);
  } catch {
    return defaults;
  }
}

function setTileState(index, state) {
  const button = buttons[index];
  button.dataset.state = state;
  button.querySelector('small').textContent = assignments[index] ? stateLabels[state] : '';
}

function canRun(index) {
  return Boolean(assignments[index] && (available || localActions.has(assignments[index])));
}

function updateControls() {
  const wheelMode = model.value === 's75';
  wheel.hidden = !wheelMode;
  slots.disabled = busy || !actions.size;
  reconnect.disabled = busy;
  model.disabled = busy;
  page.disabled = busy;
  element('wheel-press').disabled = busy || !canRun(selected);
  element('wheel-previous').disabled = busy || !assignments.some(Boolean);
  element('wheel-next').disabled = busy || !assignments.some(Boolean);
  for (const [index, button] of buttons.entries()) {
    button.setAttribute('aria-disabled', String(!canRun(index) || busy || wheelMode));
    button.dataset.selected = String(wheelMode && index === selected);
    button.tabIndex = wheelMode || !assignments[index] ? -1 : 0;
  }
}

function renderDeck() {
  assignments = readAssignments();
  selected = 0;
  screen.dataset.model = model.value;
  element('action-device').hidden = model.value !== 'l99';
  result.textContent = available ? 'Choose an action.' : 'Local preview actions are available.';
  element('screen-page').textContent = page.selectedOptions[0].text;
  element('preview-input').textContent = model.value === 's75'
    ? 'Turn the simulated wheel and press it to run an action. You can also use the arrow keys and Enter.'
    : 'Tap an action to run it in Studio. The keyboard is simulated.';
  tiles.replaceChildren();
  slots.querySelectorAll('.field').forEach(field => field.remove());
  buttons = [];
  for (const [index, actionId] of assignments.entries()) {
    const label = document.createElement('label');
    label.className = 'field';
    const title = document.createElement('span');
    title.textContent = 'Slot ' + (index + 1);
    title.id = 'action-slot-' + (index + 1) + '-label';
    const select = document.createElement('select');
    select.setAttribute('aria-labelledby', title.id);
    select.add(new Option('No action', ''));
    for (const [id, name] of actions) select.add(new Option(name, id));
    select.value = actionId;
    select.addEventListener('change', () => {
      assignments[index] = select.value;
      buttons[index].querySelector('span').textContent = actions.get(select.value) || 'Empty';
      setTileState(index, canRun(index) ? 'ready' : 'unavailable');
      try {
        localStorage.setItem(storageKey(), JSON.stringify(assignments));
        result.textContent = 'Slot ' + (index + 1) + ' assigned in the preview.';
      } catch {
        result.textContent = 'Slot assigned until you leave this page.';
      }
      updateControls();
    });
    label.append(title, select);
    slots.append(label);

    const button = document.createElement('button');
    button.className = 'action-tile';
    button.type = 'button';
    const action = document.createElement('span');
    action.textContent = actions.get(actionId) || 'Empty';
    button.append(action, document.createElement('small'));
    button.addEventListener('click', () => {
      if (model.value === 'l99') runAction(index);
    });
    tiles.append(button);
    buttons.push(button);
    setTileState(index, canRun(index) ? 'ready' : 'unavailable');
  }
  updateControls();
}

async function getJson(path) {
  const response = await fetch(path, {cache: 'no-store'});
  if (!response.ok) throw new Error('Studio did not respond.');
  return response.json();
}

async function checkConnection() {
  reconnect.hidden = true;
  host.textContent = 'Connecting…';
  const device = element('action-device');
  device.textContent = '';
  try {
    const catalog = await getJson('/api/studio/actions');
    actions = new Map([...catalog.actions.map(action => [action.id, action.label]), ...localActions]);
    if (catalog.device?.detection === 'l99_product_name_observed') {
      device.textContent = 'AULA L99 detected. Hardware touch actions are pending.';
    } else if (catalog.device?.detection === 'enumeration_unavailable') {
      device.textContent = 'USB inventory unavailable.';
    } else {
      device.textContent = 'Connect a wired L99 to check USB detection.';
    }
    csrf = catalog.available ? (await getJson('/api/hardware')).csrf : undefined;
    available = Boolean(catalog.available && csrf);
    connection.textContent = available ? 'Host actions are ready on this Mac.'
      : catalog.reason || 'Host actions are unavailable.';
  } catch {
    available = false;
    connection.textContent = 'Studio could not connect. Check the connection and try again.';
  }
  host.textContent = available ? 'Host ready' : 'Host unavailable';
  reconnect.hidden = false;
  renderDeck();
}

async function runAction(index) {
  if (busy || !canRun(index)) return;
  const actionId = assignments[index];
  if (actionId === SWITCH_PAGE) {
    page.value = page.value === 'desk' ? 'focus' : 'desk';
    renderDeck();
    result.textContent = element('screen-page').textContent + ' page.';
    return;
  }
  if (actionId === SCREEN_BRIGHTNESS) {
    brightness = brightness === 50 ? 100 : brightness - 25;
    screen.style.setProperty('--panel-brightness', brightness + '%');
    setTileState(index, 'success');
    result.textContent = 'Preview brightness ' + brightness + '%.';
    return;
  }
  const requestId = crypto.randomUUID();
  busy = true;
  updateControls();
  setTileState(index, 'pending');
  result.textContent = actions.get(actionId) + '…';
  try {
    const response = await fetch('/api/studio/actions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-F75-CSRF': csrf},
      body: JSON.stringify({action_id: actionId, request_id: requestId}),
    });
    const receipt = await response.json();
    if (receipt.request_id !== requestId || receipt.action_id !== actionId
        || !['succeeded', 'failed', 'unavailable'].includes(receipt.state)) {
      throw new Error('Unconfirmed host response');
    }
    setTileState(index, {succeeded: 'success', failed: 'error', unavailable: 'unavailable'}[receipt.state]);
    result.textContent = receipt.message;
  } catch {
    setTileState(index, 'error');
    result.textContent = 'Studio could not confirm the action. Check the app before trying again.';
  } finally {
    busy = false;
    updateControls();
  }
}

function turnWheel(delta) {
  if (busy || !assignments.some(Boolean)) return;
  do {
    selected = (selected + delta + assignments.length) % assignments.length;
  } while (!assignments[selected]);
  updateControls();
  result.textContent = actions.get(assignments[selected]) + ' selected.';
}

model.addEventListener('change', renderDeck);
page.addEventListener('change', renderDeck);
reconnect.addEventListener('click', checkConnection);
element('wheel-previous').addEventListener('click', () => turnWheel(-1));
element('wheel-next').addEventListener('click', () => turnWheel(1));
element('wheel-press').addEventListener('click', () => runAction(selected));
screen.addEventListener('keydown', event => {
  if (model.value !== 's75' || event.target !== screen) return;
  if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
    event.preventDefault();
    turnWheel(event.key === 'ArrowUp' ? -1 : 1);
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    runAction(selected);
  }
});
checkConnection();
