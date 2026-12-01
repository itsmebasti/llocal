const KINDS = [['text', 'Text'], ['coding', 'Coding'], ['image', 'Images'], ['vision', 'Vision'], ['embedding', 'Embeddings'], ['autocomplete', 'Autocomplete']];
const HELPER_KINDS = ['vision', 'embedding', 'autocomplete'];
const HELPER_JOBS = { vision: 'describes uploaded pictures', embedding: 'finds the parts of a document that match a question', autocomplete: 'suggests what you might type next' };
const BADGE_EXPLANATIONS = [
  [/^MoE$/, 'Mixture of experts: only a few parts work on each word, so it is fast for its size.'],
  [/active$/, 'How much of the model works on each word.'],
  [/^Dense$/, 'Every part works on every word: slower than a mixture of experts of the same size.'],
  [/^MTP$/, 'Guesses a few words ahead and checks them at once: writes faster, same quality.'],
  [/-bit/, 'Compression: fewer bits, less memory, a little less quality (QAT: trained for it, almost no loss).'],
  [/^Thinking$/, 'Thinks before it answers, up to a limit.'],
  [/^Vision$/, 'Sees pictures.'],
  [/context$/, 'How much of the session it reads at once; 1k is about 750 words.'],
  [/SSD$/, 'Bigger than graphics card and RAM: parts are read from the SSD while it works, so long inputs are slow.'],
];
const touchScreen = matchMedia('(hover: none)');
const phoneLayout = matchMedia('(max-width: 820px)');
const deviceId = localStorage.getItem('llocal-device') ?? newId();
localStorage.setItem('llocal-device', deviceId);
document.cookie = `llocal_device=${deviceId}; Path=/; Max-Age=31536000; SameSite=Lax`;
const windowId = sessionStorage.getItem('llocal-window') ?? newId();
sessionStorage.setItem('llocal-window', windowId);
const nativeFetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => nativeFetch(input, { ...init, headers: { ...(init.headers ?? {}), 'X-Llocal-Window': windowId } });

// Note: crypto.randomUUID only exists on secure origins (https, localhost), not on the phone address in the home network.
function newId() {
  return ([1e7] + -1e3 + -4e3 + -8e3 + -1e11).replace(/[018]/g, (digit) => (digit ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (digit / 4)))).toString(16));
}

let models = [];
let activeId = null;
let defaults = { agents: {} };
const CONTINUE_DELAY = 500;
let typedRest = { text: '', rest: '' };
let continueTimer = null;
let followUps = { session: null, items: [] };
let voice = { hear: false, speak: false };
let recording = null;
let speaking = null;
let answerAloud = false;
let theme = { mode: 'system', accent: null, colors: null };
let chat = [];
let liveAnswers = {};
let othersChatJobs = new Set();
let pictures = [];
let focus = null;
let focusIgnored = false;
let references = [];
let jobs = [];
let consoleVersion = -1;
let consoleKnown = { first: 0, total: 0 };
let history = { chat: [], picture: [] };
let historyIndex = null;

const el = (id) => document.getElementById(id);
const getJson = async (path) => (await fetch(path)).json();
const post = (path, body) => fetch(path, { method: 'POST', body: JSON.stringify(body) });
const postJson = async (path, body) => (await post(path, body)).json();
const modelById = (id) => models.find((model) => model.id === id);
const imageModel = () => models.find((model) => model.kind === 'image');
const chatSummaryById = (id) => chatSummaries.find((summary) => summary.id === id);
const activeModel = () => models.find((model) => model.id === activeId);
const ASSISTANT_CHAT = 'assistant';
const modelName = (id) => id === ASSISTANT_CHAT ? 'llocal assistant' : modelById(id)?.name ?? id;
const assisting = () => chatId === ASSISTANT_CHAT;
const pictureMode = () => !assisting() && activeModel()?.kind === 'image';
const pictureUrl = (name) => `/pictures/${encodeURIComponent(name)}.png?w=${windowId}`;
let pictureIndex = new Map();
const pictureByName = (name) => pictureIndex.get(name);

let renderedModels = '';

let agentJobsSeen = '';

async function refresh() {
  [, , models, defaults] = await Promise.all([syncSession(), syncJobs(), getJson('/api/models'), getJson('/api/defaults')]);
  if(!document.body.classList.contains('remote')) {
    const wanted = await getJson('/api/focus');
    if(wanted.session) await openChatAt(wanted.session, wanted.job);
  }
  const agentJobs = JSON.stringify((serverQueue ?? []).filter((job) => job.kind === 'agent').map((job) => [job.jobId, job.state, ['your turn', 'running a tool', 'the model refused'].includes(job.stage) ? job.stage : '',
    job.stage === 'running a tool' ? Math.floor(Date.now() / 60000) : 0, job.looping ?? false]));
  if(agentJobs !== agentJobsSeen) {
    agentJobsSeen = agentJobs;
    loadTerminals();
  }
  const shown = JSON.stringify([models, activeId, workingModel()]);
  if(shown !== renderedModels) {
    renderedModels = shown;
    renderModels();
    renderQueue();
  }
  renderInput();
}

function workingModel() {
  return (serverQueue ?? []).find((job) => job.state === 'running')?.model ?? null;
}

function renderModels() {
  const served = models.filter((model) => model.persistent ? model.status !== 'downloading' : !['stopped', 'downloading'].includes(model.status));
  const helpers = served.filter((model) => HELPER_KINDS.includes(model.kind));
  drawList('servedModels', [...served.filter((model) => !helpers.includes(model)), ...helpers].map(servedLine).join('') || '<div class="note">No model loaded</div>');
  const kinds = KINDS.filter(([kind]) => !HELPER_KINDS.includes(kind) || models.some((model) => model.kind === kind));
  el('models').innerHTML = kinds.map(([kind, title]) => `<h2>${title}</h2>` + models.filter((model) => model.kind === kind).map(modelCard).join('')).join('');
}

function servedLine(model) {
  const state = model.external ? 'busy from outside' : model.status !== 'ready' ? model.status : workingModel() === model.id ? 'working' : 'idle';
  const where = !model.memory ? '' : model.memory.gpu ? ' · GPU' : ' · CPU';
  const action = model.status === 'stopped'
    ? `<button type="button" class="served-action" data-start-model="${model.id}" title="It starts by itself when llocal first needs it; click to start it now, so programs outside llocal can use it too">starts on first use</button>`
    : `<span class="status ${model.external ? 'external' : model.status}">${state}</span> <button type="button" class="served-action" data-stop-model="${model.id}" title="Unload it; anything it is doing ends">stop</button>`;
  return `<div class="served-model"><button type="button" class="served-name" data-scroll-to="${model.id}" title="Jump to its card">${escapeHtml(model.name)}</button>
    <span>${action}</span>
    <span class="note served-address" title="Its name in a request to the address above, and the port of its own server">${escapeHtml(model.id)} · port ${model.port}${where}</span></div>`;
}

const listsDrawn = {};
const listsWanted = {};
let pressedList = null;

function drawList(id, html) {
  listsWanted[id] = html;
  // Note: replacing a list between pressing and releasing the mouse swallows the click, so a pressed list waits for the release and unchanged HTML is skipped.
  if(id === pressedList || listsDrawn[id] === html) return;
  listsDrawn[id] = html;
  el(id).innerHTML = html;
}

for(const id of ['chats', 'queue', 'servedModels']) el(id).addEventListener('pointerdown', () => { pressedList = id; });
for(const type of ['pointerup', 'pointercancel']) document.addEventListener(type, () => {
  const id = pressedList;
  pressedList = null;
  if(id) setTimeout(() => drawList(id, listsWanted[id]));
});

el('servedModels').addEventListener('click', (event) => {
  const line = event.target.closest('[data-scroll-to]');
  const start = event.target.closest('[data-start-model]');
  const stop = event.target.closest('[data-stop-model]');
  if(line) el('models').querySelector(`.model[data-model="${line.dataset.scrollTo}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  else if(start) post('/api/start', { id: start.dataset.startModel }).then(refresh);
  else if(stop) stopModel(stop.dataset.stopModel);
});

function modelCard(model) {
  return `
    <div class="model ${model.id === activeId ? 'active' : ''} ${HELPER_KINDS.includes(model.kind) ? 'helper' : ''}" data-model="${model.id}" onclick="pickModel('${model.id}')">
      <div class="model-head"><span class="model-name">${model.name}</span>${model.external ? '<span class="status external" title="A program outside llocal (a terminal, another app) is using this model; the queue waits for it">busy from outside</span>' : model.status === 'stopped' ? '' : `<span class="status ${model.status}">${model.status}</span>`}</div>
      <div class="model-address note" title="Its name in llama-swap, used as the model in a request, and the port its own server listens on"><code>${escapeHtml(model.id)}</code> · port ${model.port}</div>
      <div class="note">${model.note}</div>
      <div class="badges">${(model.badges ?? []).map((badge) => `<span${badgeTitle(badge)}>${badge}</span>`).join('')}</div>
      ${memoryBars(model.memory)}
      ${model.kind === 'image' ? '' : `<div class="speed" title="Read: input speed, Write: answer speed, measured on your sessions (t/s: tokens per second, a token is about ¾ of a word)">${speedText(model.speed)}</div>`}
      ${model.slowerThanBench ? `<div class="speed looping" title="Another program using the graphics card, or a very long session, can push part of the model into the computer's memory, which is much slower.">Writes ${model.slowerThanBench.write} t/s, its benchmark ${model.slowerThanBench.bench} t/s: part of it may have spilled out of the graphics card</div>` : ''}
      ${model.download ? `<div class="speed">downloading ${escapeHtml(model.download.stage)} <button onclick="event.stopPropagation(); stopJob('${model.download.jobId}')">stop</button></div>`
        : model.status === 'stopped' ? '' : `<div><button onclick="event.stopPropagation(); stopModel('${model.id}')">Stop</button></div>`}
    </div>`;
}

let agents = [];

async function loadAgents() {
  const response = await fetch('/api/agents');
  agents = response.ok ? await response.json() : [];
  renderChatList();
}

async function openAgent(agentId, modelId, folder = null) {
  const remote = document.body.classList.contains('remote');
  if(!folder && remote) folder = prompt('Project folder on the PC', localStorage.getItem('llocal-folder') ?? '');
  if(remote && !folder) return;
  if(folder) localStorage.setItem('llocal-folder', folder);
  const opened = await postJson('/api/terminals', { agent: agentId, model: modelId, folder });
  if(opened.id) await showTerminal(opened.id);
  else renderSession();
  if(opened.error) alert(opened.error);
}

async function startSession(agentId) {
  const model = activeModel()?.kind === 'coding' ? activeModel() : modelById(defaults.agents[agentId]);
  if(model) await openAgent(agentId, model.id);
  else showSessionStart(agentId);
}

async function loadTheme() {
  applyTheme(await getJson('/api/theme'));
}

function applyTheme(chosen) {
  theme = chosen;
  const mode = chosen.mode === 'dark' || (chosen.mode === 'system' && matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
  document.documentElement.dataset.theme = mode;
  localStorage.setItem('llocal-theme', mode);
  const colors = chosen.colors?.[mode];
  for(const [variable, value] of [['--accent', colors?.accent], ['--accent-fg', colors?.accentFg]]) {
    if(value) document.documentElement.style.setProperty(variable, value);
    else document.documentElement.style.removeProperty(variable);
  }
}

matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => applyTheme(theme));

async function setDefault(role, modelId, agentId = null) {
  const result = await postJson('/api/defaults', { role, model: modelId, agent: agentId });
  if(!result.error) defaults = result;
  renderInput();
  return result.error ?? '';
}

function showSessionStart(agentId) {
  closeDrawers();
  leaveTerminal();
  const agent = agents.find((candidate) => candidate.id === agentId);
  const coding = models.filter((model) => model.kind === 'coding');
  const text = models.filter((model) => model.kind === 'text');
  const button = (model) => `<button type="button" data-session-model="${model.id}" ${model.id === defaults.agents[agentId] ? 'class="primary"' : ''}>${escapeHtml(model.name)}</button>`;
  el('sessionStart').innerHTML = `<h2>${escapeHtml(agent.name)} session</h2>
    <p>${coding.length ? 'Which model should it use? The coding models:' : 'There is no coding model yet: add one in Settings (⚙), or use a text model:'}</p>
    <div class="model-buttons">${(coding.length ? coding : text).map(button).join('')}</div>
    ${coding.length && text.length ? `<p class="note">A text model works too:</p><div class="model-buttons">${text.map(button).join('')}</div>` : ''}
    <p class="note">Then pick the project folder.</p>`;
  el('sessionStart').dataset.agent = agentId;
  el('sessionStart').hidden = false;
  renderChatList();
}

el('sessionStart').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-session-model]');
  if(!button) return;
  selectModel(button.dataset.sessionModel);
  el('sessionStart').hidden = true;
  await openAgent(el('sessionStart').dataset.agent, button.dataset.sessionModel);
});

async function openShell() {
  const opened = await postJson('/api/terminals', {});
  await showTerminal(opened.id);
}

let terminal = null;
let openTerminals = [];
let savedSessions = [];

async function showTerminal(id) {
  closeDrawers();
  el('sessionStart').hidden = true;
  if(terminal) {
    terminal.stream.abort();
    terminal.term.dispose();
  }
  el('terminalPanel').hidden = false;
  const term = new Terminal({ fontSize: phoneLayout.matches ? 12 : 14, cursorBlink: true, scrollback: 3000, theme: { background: '#000000' } });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(el('terminalBox'));
  terminal = { id, term, fit, unsent: '', sending: false, stream: new AbortController() };
  const opened = terminal;
  term.onData((text) => {
    if(text.includes('\r') && switchNote?.terminalId === id) hideSwitchNote();
    sendInput(opened, text);
  });
  fitTerminal();
  term.focus();
  await loadTerminals();
  followTerminal(id, term, opened.stream.signal);
}

async function sendInput(target, text) {
  target.unsent += text;
  if(target.sending) return;
  target.sending = true;
  while(target.unsent) {
    const batch = target.unsent;
    target.unsent = '';
    await post(`/api/terminals/${target.id}/input`, { text: batch });
  }
  target.sending = false;
}

async function followTerminal(id, term, signal) {
  let since = 0;
  // Note: a stream left open holds one of the browser's six connections to llocal for good, so leaving the terminal aborts it.
  while(!signal.aborted) {
    const left = (error) => {
      if(!signal.aborted) throw error;
      return null;
    };
    const response = await fetch(`/api/terminals/${id}/stream?since=${since}`, { signal }).catch(left);
    if(!response) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while(!signal.aborted) {
      const { done, value } = await reader.read().catch(left) ?? { done: true };
      if(done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      for(const line of lines) {
        if(!line.startsWith('data: ')) continue;
        const event = JSON.parse(line.slice(6));
        if(event.text) {
          term.write(event.text);
          since = event.seq;
        }
        if(event.ended) {
          term.write('\r\n[the program ended; × closes this terminal]');
          await loadTerminals();
          return;
        }
      }
    }
  }
}

function fitTerminal() {
  if(!terminal || el('terminalPanel').hidden) return;
  terminal.fit.fit();
  post(`/api/terminals/${terminal.id}/resize`, { cols: terminal.term.cols, rows: terminal.term.rows });
}

async function loadTerminals() {
  [openTerminals, savedSessions] = await Promise.all([getJson('/api/terminals'), getJson('/api/agent-sessions')]);
  el('terminalName').textContent = openTerminals.find((entry) => entry.id === terminal?.id)?.name ?? '';
  renderChatList();
  refreshSessionCards();
}

function leaveTerminal() {
  if(switchNote?.terminalId) hideSwitchNote();
  el('terminalPanel').hidden = true;
  el('sessionStart').hidden = true;
  terminal?.stream.abort();
  terminal?.term.dispose();
  terminal = null;
}

async function closeTerminal(id) {
  await post(`/api/terminals/${id}/close`, {});
  if(terminal?.id === id) {
    leaveTerminal();
    renderSession();
  }
  await loadTerminals();
}

el('terminalPanel').addEventListener('click', async (event) => {
  const key = event.target.closest('[data-key]');
  if(key) {
    await post(`/api/terminals/${terminal.id}/input`, { text: JSON.parse(`"${key.dataset.key}"`) });
    terminal.term.focus();
  } else if(event.target.closest('[data-close-terminal]')) await closeTerminal(terminal.id);
});
window.addEventListener('resize', fitTerminal);

function badgeTitle(badge) {
  const explanation = BADGE_EXPLANATIONS.find(([pattern]) => pattern.test(badge))?.[1];
  return explanation ? ` title="${explanation}"` : '';
}

function memoryBars(memory) {
  if(!memory) return '<div class="speed">Memory: start once to measure</div>';
  const about = memory.planned ? '≈ ' : '';
  const fromDisk = memory.planned ? 0 : Math.max(0, memory.files - memory.gpu - memory.ram);
  const how = memory.planned ? 'Planned before its first run, from llama.cpp\'s own estimate with the current settings (≈); measuring replaces it once it runs.'
    : 'The most it used while running, since its settings last changed.';
  const parts = [
    ['GPU', memory.gpu, '#5b8def', `Graphics card memory${memory.gpuTotal ? ` (the card has ${gb(memory.gpuTotal)})` : ''}. ${how}`],
    ['free', memory.gpu && memory.gpuTotal ? Math.max(0, memory.gpuTotal - memory.gpu) : 0, 'transparent', 'Graphics card memory this model leaves free, so the bar of a model on the graphics card is at least as long as the card\'s memory.'],
    ['RAM', memory.ram, '#e0a03a', `RAM the program holds itself${memory.ramTotal ? ` (the PC has ${gb(memory.ramTotal)})` : ''}. ${how} Model parts Windows keeps in its file cache are not counted here.`],
    ['SSD', fromDisk, '#8a8f98', `The part of the model's files (${gb(memory.files)} in all) held neither on the graphics card nor by the program, so it is read from the SSD (or Windows' file cache in free RAM) when the model needs it. Long inputs get slower the bigger this is.`],
  ].filter(([, size]) => size > 0);
  const total = parts.reduce((sum, [, size]) => sum + size, 0);
  return `<div class="memory" title="The whole bar is what the model takes while it runs, split by where it is held">
    <div class="gpu-bar memory-stack">${parts.map(([name, size, color, title]) => `<i style="width:${100 * size / total}%;background:${color}" title="${name}: ${title}"></i>`).join('')}</div>
    <div class="memory-legend">${parts.map(([name, size, color, title]) => `<span title="${title}"><b style="background:${color}"></b>${name} ${about}${gb(size)}</span>`).join('')}</div></div>`;
}

function speedText(speed) {
  return speed ? `Read ${speed.read ? `${speed.read} t/s` : '–'} · Write ${speed.write ? `${speed.write} t/s` : '–'}` : 'Speed: chat once to measure';
}

function selectModel(id) {
  closeDrawers();
  if(id === activeId) return;
  activeId = id;
  historyIndex = null;
  renderSession();
  renderModels();
}

function renderInput() {
  const model = activeModel();
  const blocked = !model && !assisting();
  el('input').disabled = blocked;
  el('send').disabled = blocked;
  el('modelPill').textContent = (assisting() ? modelById(defaults.assistant) : model)?.name ?? 'Pick a model';
  el('clearChat').hidden = !chatId;
  el('pictureOptions').hidden = !pictureMode();
  el('attachButton').hidden = pictureMode() || !activeModel() || assisting();
  el('toolsToggle').hidden = pictureMode() || assisting();
  const output = el('output').value;
  const chosen = selection();
  const selectedStill = chosen.length === 1;
  const combining = pictureMode() && chosen.length > 1;
  const exactStory = output === 'story' && el('promptHelp').value === 'exact';
  const linePerScene = output === 'story' && (exactStory || el('input').value.split('\n').filter((line) => line.trim()).length > 1);
  el('shape').querySelector('[value="keep"]').hidden = !chosen.length;
  if(!chosen.length && el('shape').value === 'keep') el('shape').value = savedShape();
  el('customSize').hidden = el('shape').value !== 'custom';
  el('output').hidden = combining;
  el('clipOptions').hidden = combining || !['mp4', 'gif'].includes(output);
  renderCount(output, combining || linePerScene);
  renderRenderSettings(output, combining, selectedStill);
  el('promptHelp').hidden = combining;
  renderPromptHelp(selectedStill);
  el('input').placeholder = assisting() ? 'Ask the llocal assistant: how llocal works, which model fits, find or start a session, set picture options…'
    : !pictureMode() ? (chosen.length ? `Ask about the selected picture${chosen.length > 1 ? 's' : ''} (the model reads their descriptions)` : 'Type a message (↑ for earlier prompts)')
    : combining ? `Say how to combine pictures 1 to ${chosen.length}, e.g. "the cat from picture 1 on the sofa of picture 2"`
    : exactStory ? `Write one line per scene; each line goes to the image model as written (new line: ${touchScreen.matches ? 'Enter' : 'Shift+Enter'})`
    : output === 'story' && selectedStill ? 'Say how the story goes on from the selected picture; the scenes continue from it (↑ for earlier prompts)'
    : output === 'story' ? `Describe a story in one line, or write one line per scene (new line: ${touchScreen.matches ? 'Enter' : 'Shift+Enter'}); details are added`
    : selectedStill && output === 'png' ? 'Describe a change to the selected picture, e.g. "make it snow" (↑ for earlier prompts)'
    : selectedStill ? 'Describe how the selected picture should move, e.g. "the waves roll in, slow push-in" (↑ for earlier prompts)'
    : ['mp4', 'gif'].includes(output) ? 'Describe a video in your own words, any language (↑ for earlier prompts)'
    : 'Describe a new picture in your own words, any language, or paste a picture with Ctrl+V (↑ for earlier prompts)';
  renderTopbar();
}

function renderTopbar() {
  const model = activeModel();
  const answer = chat.findLast((message) => message.tokens);
  const context = modelById(answer?.model)?.context;
  const compacting = Object.values(liveAnswers).some((live) => live.compacting && live.session === chatId);
  const memory = answer && context ? ` · ${Math.round(answer.tokens / 102.4) / 10}k of ${Math.round(context / 1024)}k used` : '';
  const share = answer && context ? Math.min(100, answer.tokens / context * 100) : null;
  el('topbar').innerHTML = escapeHtml((document.body.classList.contains('private') && !phoneLayout.matches ? 'Private session · nothing is saved · ' : '')
    + (!model ? 'No model picked. Pick one on the left.' : `${model.name}: ${model.status}${memory}`)
    + (compacting ? ' · compacting the session…' : ''))
    + (share === null ? '' : `<span class="memory-bar ${share > 80 ? 'nearly-full' : ''} ${compacting ? 'compacting' : ''}" title="How much of the model's memory this session takes; near the end it is compacted"><span style="width:${share.toFixed(1)}%"></span></span>`);
}

function renderCount(output, combining) {
  const options = output === 'story' ? [[3, '3'], [4, '4'], [6, '6']] : [[1, '1'], [2, '2'], [4, '4']];
  el('count').hidden = combining || !['png', 'story'].includes(output);
  const kind = output === 'story' ? 'story' : 'pictures';
  if(el('count').dataset.kind === kind) return;
  el('count').dataset.kind = kind;
  el('count').innerHTML = options.map(([value, name]) => `<option value="${value}">${name}</option>`).join('');
  const saved = savedPictureOptions().counts?.[kind];
  el('count').value = options.some(([value]) => String(value) === saved) ? saved : output === 'story' ? '4' : '1';
}

const PICTURE_OPTIONS = ['output', 'promptHelp', 'pictureModel', 'seed', 'changeStrength', 'clipSeconds', 'clipFps', 'customWidth', 'customHeight'];
const SAMPLING_FIELDS = ['steps', 'cfg', 'sampler'];
// Note: the same defaults as ADJUSTABLE_SAMPLING in app/config.py.
const ADJUSTABLE_SAMPLING = { moss: { steps: '25', cfg: '2.5', sampler: 'er_sde' }, 'qwen-full': { steps: '40', cfg: '1', sampler: 'euler' } };
let adjustedSampling = structuredClone(ADJUSTABLE_SAMPLING);

function savedPictureOptions() {
  try { return JSON.parse(localStorage.getItem('llocal-picture-options') || '{}'); } catch { return {}; }
}

function savedShape() {
  return savedPictureOptions().shape ?? (phoneLayout.matches ? '768x1344' : '1344x768');
}

function savePictureOptions() {
  const saved = savedPictureOptions();
  const options = Object.fromEntries(PICTURE_OPTIONS.map((id) => [id, el(id).value]));
  const shape = el('shape').value === 'keep' ? saved.shape : el('shape').value;
  const counts = { ...saved.counts, [el('count').dataset.kind]: el('count').value };
  try { localStorage.setItem('llocal-picture-options', JSON.stringify({ ...options, sampling: adjustedSampling, fixedSeed: el('fixedSeed').checked, stepCache: el('stepCache').checked, shape, counts })); } catch {}
}

function isAdjustable(model) {
  return model in ADJUSTABLE_SAMPLING;
}

function showSampling(model) {
  if(isAdjustable(model)) for(const id of SAMPLING_FIELDS) el(id).value = adjustedSampling[model][id];
}

function restorePictureOptions() {
  const saved = savedPictureOptions();
  for(const id of PICTURE_OPTIONS) {
    const field = el(id);
    const choices = field.tagName === 'SELECT' ? [...field.options].map((option) => option.value)
      : id === 'pictureModel' ? [...document.querySelectorAll('[name="pictureModelChoice"]')].map((choice) => choice.value) : null;
    const fits = !choices || choices.includes(saved[id]);
    if(saved[id] !== undefined && fits) field.value = saved[id];
  }
  for(const model of Object.keys(ADJUSTABLE_SAMPLING)) adjustedSampling[model] = { ...ADJUSTABLE_SAMPLING[model], ...saved.sampling?.[model] };
  showSampling(el('pictureModel').value);
  el('fixedSeed').checked = saved.fixedSeed === true;
  el('stepCache').checked = saved.stepCache !== false;
  el('shape').value = savedShape();
  delete el('count').dataset.kind;
  renderInput();
}

for(const id of SAMPLING_FIELDS) {
  el(id).addEventListener(id === 'sampler' ? 'change' : 'input', () => {
    if(isAdjustable(el('pictureModel').value)) adjustedSampling[el('pictureModel').value][id] = el(id).value;
  });
}
for(const id of [...PICTURE_OPTIONS, ...SAMPLING_FIELDS, 'shape', 'count', 'fixedSeed', 'stepCache']) el(id).addEventListener('change', savePictureOptions);

const FIXED_SAMPLING = {
  'moss-fast': { steps: 4, cfg: 1, sampler: 'euler', why: 'The 4-step LoRA was distilled for few big steps without guidance; bigger pictures get 6 or 8 steps, as its author advises.' },
  qwen: { steps: 8, cfg: 1, sampler: 'euler', why: 'Qwen-Image Turbo runs its own fixed schedule of 8 steps without guidance.' },
};
const QWEN_FULL_NOTE = 'Qwen-Image in full was published for CFG 1 with euler. On this PC 40 steps looked cleaner than 25 and as good as 50. '
  + 'Above CFG 1 each step takes twice as long; by Comfy-Org\'s guide CFG 2 over-sharpens edges and 5 spoils the picture.';
// Note: the same limits as FAST_STEPS in app/config.py.
const FAST_STEPS = [[1.2, 4], [2.5, 6], [Infinity, 8]];
// Note: measured on this PC (MOSS int8) with the model loaded; a step costs about twice as much with guidance above 1 (two passes per step).
const RENDER_SPEED = { stepSeconds: 0.26, guidedFactor: 2, overheadSeconds: 1.9, cacheFactor: 0.75, qwenStepSeconds: 0.46, qwenOverheadSeconds: 0.8 };

function drawingModel(combining) {
  return combining && !isQwen(el('pictureModel').value) ? 'qwen' : el('pictureModel').value;
}

function isQwen(model) {
  return model.startsWith('qwen');
}

function drawingSampling(model) {
  if(isAdjustable(model)) {
    const { steps, cfg, sampler } = adjustedSampling[model];
    return { steps: Number(steps), cfg: Number(cfg), sampler, cache: model === 'moss' && el('stepCache').checked };
  }
  const [width, height] = pictureSize();
  const steps = model === 'moss-fast' ? FAST_STEPS.find(([limit]) => width * height / 2 ** 20 <= limit)[1] : FIXED_SAMPLING[model].steps;
  return { ...FIXED_SAMPLING[model], steps, cache: false };
}

function renderRenderSettings(output, combining, selectedStill) {
  const model = drawingModel(combining);
  const sampling = drawingSampling(model);
  const changing = output === 'png' && selectedStill && !combining;
  el('renderChip').hidden = !combining && !['png', 'story'].includes(output);
  if(el('renderChip').hidden) closeRenderPanel();
  for(const choice of document.querySelectorAll('[name="pictureModelChoice"]')) {
    choice.checked = choice.value === model;
    choice.disabled = combining && !isQwen(choice.value);
  }
  el('combineNote').hidden = !combining;
  el('storyNote').hidden = output !== 'story' || combining;
  for(const id of ['stepsField', 'cfgField', 'samplerField']) el(id).hidden = !isAdjustable(model);
  el('cacheField').hidden = model !== 'moss';
  el('samplingNote').hidden = model === 'moss';
  if(model !== 'moss') el('samplingNote').innerHTML = isAdjustable(model) ? escapeHtml(QWEN_FULL_NOTE)
    : `Fixed: <b>${sampling.steps} steps · CFG ${sampling.cfg} · ${sampling.sampler}</b>. ${FIXED_SAMPLING[model].why}`;
  el('stepsValue').textContent = el('steps').value;
  el('cfgValue').textContent = Number(el('cfg').value).toFixed(1);
  el('denoiseField').hidden = !changing || isQwen(model);
  el('qwenEditNote').hidden = !changing || !isQwen(model);
  const denoise = Number(el('changeStrength').value);
  el('changeStrengthValue').textContent = denoise.toFixed(2);
  el('denoiseHint').textContent = denoise >= 1 ? 'Redraws from the prompt alone with the picture\'s seed: nothing of the old pixels stays.'
    : denoise >= 0.8 ? 'Covers most of the picture with noise: bigger changes get through, the layout may move.'
    : denoise >= 0.6 ? 'Keeps the layout and colors; small changes get through.'
    : 'Keeps almost everything: only light retouching gets through.';
  el('seedField').hidden = combining;
  el('seed').disabled = !el('fixedSeed').checked;
  el('newSeed').disabled = !el('fixedSeed').checked;
  el('seedHint').textContent = el('fixedSeed').checked ? 'Same seed and settings give the same picture; several pictures count up from it.'
    : changing ? 'A change starts from the picture\'s own seed.' : 'A new random seed for every picture.';
  el('renderEstimate').textContent = `≈ ${renderTime(estimatedSeconds(model, sampling))} per picture`;
  el('renderSummary').textContent = [PICTURE_MODEL_NAMES[model], `${sampling.steps} steps`, isAdjustable(model) && `CFG ${sampling.cfg}`,
    model === 'moss' && sampling.cache && 'cache', changing && !isQwen(model) && `denoise ${denoise.toFixed(2)}`, changing && isQwen(model) && 'edit', el('fixedSeed').checked && !combining && `seed ${el('seed').value}`]
    .filter(Boolean).join(' · ');
}

function estimatedSeconds(model, sampling) {
  const [width, height] = pictureSize();
  const megapixels = (width * height) / (1024 * 1024);
  const guided = sampling.cfg > 1 ? RENDER_SPEED.guidedFactor : 1;
  const seconds = isQwen(model) ? (RENDER_SPEED.qwenOverheadSeconds + sampling.steps * RENDER_SPEED.qwenStepSeconds * guided) * megapixels
    : (RENDER_SPEED.overheadSeconds * megapixels + sampling.steps * RENDER_SPEED.stepSeconds * guided * megapixels ** 1.15)
      * (sampling.cache ? RENDER_SPEED.cacheFactor : 1);
  return Math.max(1, Math.round(seconds));
}

function pictureSize() {
  const chosen = selection();
  const shape = el('shape').value;
  return (shape === 'keep' && chosen.length ? [pictureByName(chosen[0]).width, pictureByName(chosen[0]).height]
    : shape === 'custom' ? [el('customWidth').value, el('customHeight').value] : (shape === 'keep' ? savedShape() : shape).split('x')).map(Number);
}

function openRenderPanel() {
  el('renderPanel').hidden = false;
  el('renderChip').setAttribute('aria-expanded', 'true');
}

function closeRenderPanel() {
  el('renderPanel').hidden = true;
  el('renderChip').setAttribute('aria-expanded', 'false');
}

el('renderChip').addEventListener('click', () => el('renderPanel').hidden ? openRenderPanel() : closeRenderPanel());
el('renderClose').addEventListener('click', closeRenderPanel);
el('renderModels').addEventListener('change', (event) => {
  el('pictureModel').value = event.target.value;
  showSampling(event.target.value);
  el('pictureModel').dispatchEvent(new Event('change'));
});
for(const id of ['steps', 'cfg', 'changeStrength', 'seed']) el(id).addEventListener('input', renderInput);
for(const id of ['sampler', 'fixedSeed', 'stepCache', 'customWidth', 'customHeight', 'count']) el(id).addEventListener('change', renderInput);
el('newSeed').addEventListener('click', () => {
  el('seed').value = String(Math.floor(Math.random() * 2 ** 32));
  savePictureOptions();
  renderInput();
});
el('renderReset').addEventListener('click', () => {
  el('pictureModel').value = 'moss';
  el('changeStrength').value = '0.85';
  adjustedSampling = structuredClone(ADJUSTABLE_SAMPLING);
  showSampling('moss');
  el('fixedSeed').checked = false;
  el('stepCache').checked = true;
  savePictureOptions();
  renderInput();
});
document.addEventListener('pointerdown', (event) => {
  if(!el('renderPanel').hidden && !event.target.closest('#renderPanel, #renderChip')) closeRenderPanel();
});
document.addEventListener('keydown', (event) => {
  if(event.key === 'Escape' && !el('renderPanel').hidden) {
    closeRenderPanel();
    event.stopImmediatePropagation();
  }
}, true);

function renderPromptHelp(fromPicture) {
  el('promptHelp').querySelector('option[value="creative"]').hidden = fromPicture;
  if(fromPicture && el('promptHelp').value === 'creative') el('promptHelp').value = 'details';
  else if(!fromPicture && el('promptHelp').value === 'details' && savedPictureOptions().promptHelp === 'creative') el('promptHelp').value = 'creative';
}

function pickModel(id) {
  const helper = modelById(id);
  if(HELPER_KINDS.includes(helper?.kind)) {
    showSwitchNote(`${helper.name} ${HELPER_JOBS[helper.kind]}; it does not chat. Settings (⚙) → Default models sets which model does that job.`, {});
    return;
  }
  const agentSession = terminal && openTerminals.find((entry) => entry.id === terminal.id && entry.model);
  if(agentSession) {
    switchAgentModel(agentSession, id);
    return;
  }
  if(assisting() && modelById(id)?.kind !== 'image') {
    pickAssistantModel(id);
    return;
  }
  const previous = activeId;
  selectModel(id);
  const answeredByAnother = !assisting() && chat.some((message) => message.model && message.model !== id);
  if(previous && previous !== id && answeredByAnother) showSwitchNote(`Your next prompt goes to ${modelName(id)}.`, { previous });
  else hideSwitchNote();
  if(activeModel().status !== 'stopped') return;
  post('/api/start', { id });
  setTimeout(refresh, 500);
}

async function pickAssistantModel(id) {
  const refused = await setDefault('assistant', id);
  if(refused) {
    showSwitchNote(refused, { previous: defaults.assistant });
    return;
  }
  hideSwitchNote();
  selectModel(id);
  if(activeModel().status !== 'stopped') return;
  post('/api/start', { id });
  setTimeout(refresh, 500);
}

async function switchAgentModel(agentSession, id) {
  if(modelById(id)?.kind === 'image') return;
  const result = await postJson(`/api/terminals/${agentSession.id}/model`, { model: id });
  if(result.error) {
    selectModel(agentSession.model);
    showSwitchNote(result.error, { previous: agentSession.model });
    return;
  }
  agentSession.pending = result.pending;
  selectModel(id);
  if(result.pending) showSwitchNote(`Your next prompt here goes to ${modelName(id)}.`, { previous: agentSession.model, terminalId: agentSession.id });
  else hideSwitchNote();
}

let switchNote = null;

function showSwitchNote(text, note) {
  switchNote = note;
  el('switchText').textContent = text;
  el('switchNote').hidden = false;
}

function hideSwitchNote() {
  switchNote = null;
  el('switchNote').hidden = true;
}

el('switchDismiss').addEventListener('click', async () => {
  const note = switchNote;
  hideSwitchNote();
  if(note?.terminalId) await postJson(`/api/terminals/${note.terminalId}/model`, { model: null });
  if(note?.previous) selectModel(note.previous);
});

async function stopModel(id) {
  if(activeId === id) {
    activeId = null;
    renderSession();
    renderModels();
  }
  await post('/api/stop', { id });
  refresh();
}

let settingsData = null;
const KIND_NAMES = Object.fromEntries(KINDS);

async function openSettings() {
  el('settings').hidden = false;
  await reloadSettingsData();
  renderSettingsPanel();
}

async function updateEverything() {
  el('settings').hidden = true;
  const note = addMessage('model', 'Updating everything llocal runs on: llama.cpp, llama-swap, the tool servers, ComfyUI, Strata and Kinetograph. Every model stops meanwhile; the queue shows each step, and the result comes here.');
  const outcome = await postJson('/api/updates/everything', {});
  note.insertAdjacentHTML('beforeend', outcome.error ? `<div class="done">The update stopped: ${escapeHtml(outcome.error)}</div>` : updateOutcomeHtml(outcome));
  scrollChatToEnd();
}

const LEFT_FOR_YOU = { after: 'a coding agent cannot replace itself while it runs: run this in "+ Terminal" while no agent session is open',
  code: "llocal's own package: a coding agent session on llocal's folder changes the pin in requirements.txt and runs the tests" };

function updateOutcomeHtml({ updated, failed, left }) {
  const done = updated.length ? `<div class="done">✓ Updated: ${updated.map(escapeHtml).join(', ')}</div>` : '';
  const problems = Object.entries(failed).map(([name, reason]) => `<div class="done">✗ ${escapeHtml(name)}: ${escapeHtml(reason)}</div>`).join('');
  const nothing = updated.length || problems ? '' : '<div class="done">Everything llocal updates was up to date.</div>';
  const yours = left.length ? `<div class="prepared"><b>Left for you:</b>${left.map((row) => `<div>${escapeHtml(row.name)} ${escapeHtml(row.current)} → ${escapeHtml(row.newest)}: ${LEFT_FOR_YOU[row.how]}<pre>${escapeHtml(row.command)}</pre></div>`).join('')}</div>` : '';
  return done + problems + nothing + yours + '<div class="panel-actions"><button type="button" data-look-further title="An assistant session on the largest model that suits agents looks for what the list cannot see, like newer versions of your models">Look further with the assistant</button></div>';
}

el('log').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-look-further]');
  if(!button) return;
  button.disabled = true;
  const opened = await postJson('/api/updates/look-further', {});
  await loadTerminals();
  button.parentElement.outerHTML = opened.id ? sessionCard(opened.id, 'Assistant: look further than the update') : `<div class="done">${escapeHtml(opened.error ?? 'The assistant session did not start.')}</div>`;
});

function sessionCard(id, title, startAttributes = '') {
  const open = openTerminals.find((entry) => entry.id === id);
  const saved = savedSessions.find((entry) => entry.id === id);
  const number = open?.number ?? saved?.number;
  const note = open ? terminalNote(open) : saved ? 'ended, a click continues it' : id ? 'forgotten' : 'a click starts it';
  const target = open || saved ? `data-open-session="${id}"` : id ? '' : startAttributes;
  return `<div class="assistant-chats"><div class="chat-entry session-card" ${target} data-title="${escapeHtml(title)}" title="Go to this session">
    <b>${number ? `<span class="number">#${number}</span> ` : ''}${escapeHtml(saved?.title ?? title)}</b><span class="note">${note}</span></div></div>`;
}

function refreshSessionCards() {
  el('log').querySelectorAll('.session-card[data-open-session]').forEach((card) => {
    card.parentElement.outerHTML = sessionCard(card.dataset.openSession, card.dataset.title);
  });
}

el('log').addEventListener('click', async (event) => {
  const card = event.target.closest('.session-card');
  if(!card || event.target.closest('button')) return;
  if(card.dataset.openSession) await resumeSession(card.dataset.openSession);
  else if(card.dataset.startAgent) await openAgent(card.dataset.startAgent, card.dataset.startModel);
  else if(card.dataset.startAssistant) {
    const opened = await postJson('/api/assistant/session', { request: card.dataset.startAssistant });
    if(opened.id) await showTerminal(opened.id);
  }
});

async function reloadSettingsData() {
  settingsData = { ...(await getJson('/api/assistant')), agents: await getJson('/api/agents'), history: await getJson('/api/config-history') };
}

function renderSettingsPanel(message = '') {
  el('settingsBody').innerHTML = `
    ${message ? `<p class="panel-message">${escapeHtml(message)}</p>` : ''}
    <div class="panel-actions"><button type="button" onclick="openPhone()">Phone link</button>
      <button type="button" id="backUp" title="Commit everything in the project folder with a message a model writes, and push it to the project's online repository">Back up</button>
      <button type="button" onclick="updateEverything()" title="llama.cpp, llama-swap, the tool servers, ComfyUI, Strata and Kinetograph; every model stops while it runs">Update everything</button></div>
    <h3 class="panel-section">Default models</h3>
    <div class="panel-list">
      ${defaultRow('Assistant', 'assistant', null, models.filter((model) => model.kind === 'text' || model.kind === 'coding'), 'A fast model suits it.')}
      ${defaultRow('Sessions', 'chat', null, models.filter((model) => model.kind === 'text' || model.kind === 'coding'), 'Picked at start and after /clear.')}
      ${agents.map((agent) => defaultRow(agent.name, 'agents', agent.id, models.filter((model) => model.kind === 'coding' || model.kind === 'text'), `"+ ${escapeHtml(agent.name)}" starts with it.`)).join('')}
      ${defaultRow('Pictures', 'picture', null, models.filter((model) => model.kind === 'image'), '')}
      ${defaultRow('Describer', 'describer', null, models.filter((model) => model.kind === 'vision'), 'Describes uploaded pictures, so they can be changed in words.')}
      ${defaultRow('Embeddings', 'embedding', null, models.filter((model) => model.kind === 'embedding'), 'Finds the parts of a document a question is about.')}
      ${defaultRow('Autocomplete', 'autocomplete', null, models.filter((model) => model.kind === 'autocomplete'), 'Suggests your next prompts after an answer and the rest of what you type.')}
    </div>
    <h3 class="panel-section">Colors</h3>
    <div class="panel-list">
      <div class="panel-row"><div><b>Light or dark</b></div>
        <select data-theme-mode>${[['system', 'As Windows is set'], ['light', 'Light'], ['dark', 'Dark']].map(([value, label]) =>
          `<option value="${value}" ${theme.mode === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div>
      <div class="panel-row"><div><b>Accent</b> <span class="note">Buttons and highlights; made lighter or darker where needed to stay readable.</span></div>
        <span><input type="color" data-theme-accent value="${theme.accent ?? getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()}">
          ${theme.accent ? '<button type="button" data-theme-default>Default</button>' : ''}</span></div>
    </div>
    <h3 class="panel-section">Config history</h3>
    <div class="panel-list">${settingsData.history.map((version) => `
      <div class="panel-row"><div><b>${escapeHtml(version.message)}</b> <span class="note">${version.date}</span></div>
        <span><button type="button" data-restore-config="${version.commit}">Go back to this</button></span></div>`).join('') || '<p class="note">No change yet.</p>'}</div>
    <h3 class="panel-section">Skills</h3>
    <div class="panel-list">${settingsData.skills.map((skill) => `
      <div class="panel-row">
        <div><b>${escapeHtml(skill.name)}</b> <span class="note">${escapeHtml(skill.description)}</span></div>
      </div>`).join('')}</div>
    <h3 class="panel-section">Models</h3>
    <div class="panel-list">${settingsData.models.map((model) => `
      <div class="panel-row">
        <div><b>${escapeHtml(model.name)}</b> <span class="note">${escapeHtml(model.id)} · ${KIND_NAMES[model.metadata.kind]}</span></div>
        <span>${model.metadata.kind === 'image' ? '' : `<button type="button" data-remove="${model.id}">Remove</button>`}</span>
      </div>`).join('')}</div>
    <h3 class="panel-section">Coding agents</h3>
    <div class="panel-list">${settingsData.agents.map((agent) => `
      <div class="panel-row">
        <div><b>${escapeHtml(agent.name)}</b> <span class="note">${escapeHtml(agent.command)}</span></div>
        <span><button type="button" data-remove-agent="${agent.id}">Remove</button></span>
      </div>`).join('')}</div>
    <h3 class="panel-section">Tool servers (MCP)</h3>
    <div class="panel-list">${settingsData.servers.map((server) => `
      <div class="panel-row">
        <div><b>${escapeHtml(server.name)}</b> <span class="note">${escapeHtml([server.chat ? 'chat' : '', server.agents ? 'coding agents' : ''].filter(Boolean).join(' and ') || 'not used')}</span></div>
      </div>`).join('')}</div>
    <p class="note pc-only"><a href="#" data-swap-page>llama-swap's page</a>: live logs and a test playground.</p>`;
}

function defaultRow(name, role, agentId, choices, note) {
  if(!choices.length) return '';
  const current = agentId ? defaults.agents[agentId] : defaults[role];
  const options = choices.map((model) => `<option value="${model.id}" ${model.id === current ? 'selected' : ''}>${escapeHtml(model.name)}</option>`).join('');
  return `<div class="panel-row"><div><b>${escapeHtml(name)}</b> <span class="note">${note}</span></div>
    <select data-default-role="${role}" ${agentId ? `data-default-agent="${agentId}"` : ''}>${options}</select></div>`;
}

el('settingsBody').addEventListener('change', async (event) => {
  if(event.target.matches('[data-theme-mode], [data-theme-accent]')) {
    await changeTheme(event.target.matches('[data-theme-mode]') ? { mode: event.target.value } : { accent: event.target.value });
    return;
  }
  const select = event.target.closest('select[data-default-role]');
  if(!select) return;
  const refused = await setDefault(select.dataset.defaultRole, select.value, select.dataset.defaultAgent || null);
  renderSettingsPanel(refused);
});

async function changeTheme(change) {
  const chosen = await postJson('/api/theme', change);
  if(!chosen.error) applyTheme(chosen);
  const mode = document.documentElement.dataset.theme;
  renderSettingsPanel(chosen.error ?? (chosen.colors?.[mode].adjusted ? `Made ${mode === 'dark' ? 'lighter' : 'darker'} here so it stays readable.` : ''));
}

el('settingsBody').addEventListener('click', async (event) => {
  if(event.target.hasAttribute('data-theme-default')) {
    await changeTheme({ accent: 'default' });
    return;
  }
  if(event.target.id === 'backUp') {
    event.target.disabled = true;
    event.target.textContent = 'Backing up…';
    const result = await postJson('/api/backup', {});
    renderSettingsPanel(result.error ?? (result.committed ? `Committed "${result.committed}" and pushed.` : 'Nothing new to commit; pushed.'));
    return;
  }
  if(event.target.dataset.restoreConfig) {
    const version = await postJson('/api/config-history/restore', { commit: event.target.dataset.restoreConfig });
    await reloadSettingsData();
    renderSettingsPanel(`Back to ${version.date}: ${version.message}`);
    return;
  }
  const target = event.target.closest('button, a');
  if(!target) return;
  const model = settingsData.models.find((candidate) => candidate.id === target.dataset.remove);
  const agent = settingsData.agents.find((candidate) => candidate.id === target.dataset.removeAgent);
  if(target.dataset.removeAgent && confirm(`Remove "${agent.name}" from llocal? The program itself stays installed.`)) {
    await post('/api/agents/remove', { id: agent.id });
    await reloadSettingsData();
    renderSettingsPanel(`Removed "${agent.name}".`);
    loadAgents();
  } else if(target.dataset.remove && confirm(`Remove "${model.name}" from llocal? Its files stay on disk.`)) {
    const result = await postJson('/api/assistant/remove', { id: model.id });
    await reloadSettingsData();
    renderSettingsPanel(result.error ?? `Removed "${model.name}".`);
    refresh();
  } else if(target.hasAttribute('data-swap-page')) {
    event.preventDefault();
    fetch('/api/open-swap-page', { method: 'POST' });
  }
});

document.addEventListener('keydown', (event) => {
  if(event.key === 'Escape' && !el('settings').hidden) el('settings').hidden = true;
});

async function shutDown() {
  if(!confirm('Stop everything? Every model, tool server, terminal and queued job ends.')) return;
  await fetch('/api/shutdown', { method: 'POST' });
  leaveTerminal();
  await Promise.all([loadTerminals(), refresh()]);
}

const GPU_PARTS = [['model', 'Model', '#5b8def'], ['draft', 'MTP draft', '#9a6bd8'], ['context', 'Context memory', '#3fb8a0'], ['compute', 'Working memory', '#e0a03a']];
const CONTEXT_STEPS = [8192, 16384, 32768, 40960, 49152, 65536, 98304, 131072, 196608, 262144];
const THINKING_STEPS = [[-1, 'Unlimited'], [0, 'Off'], [512, '512 tokens'], [1024, '1024 tokens'], [2048, '2048 tokens'], [4096, '4096 tokens'], [8192, '8192 tokens']];
const KV_STEPS = [['f16', 'Full precision'], ['q8_0', '8-bit'], ['q4_0', '4-bit']];
let modelSettings = null;
let estimateTimer = null;

async function toggleSettings() {
  el('settingsPanel').hidden = !el('settingsPanel').hidden;
  el('settingsToggle').classList.toggle('pressed', !el('settingsPanel').hidden);
  if(!el('settingsPanel').hidden) await loadSettings();
}

async function loadSettings() {
  const model = activeModel();
  if(!model) {
    el('settingsPanel').innerHTML = '<span class="note">Pick a model on the left first.</span>';
    return;
  }
  modelSettings = { id: model.id, ...(await getJson(`/api/settings?id=${encodeURIComponent(model.id)}`)) };
  renderSettings();
}

function renderSettings() {
  const settings = modelSettings;
  const now = settings.gpu ? `Now in use on the graphics card: ${gb(settings.gpu.used)} of ${gb(settings.gpu.total)}.` : 'No NVIDIA graphics card found, so memory use cannot be shown or estimated.';
  if(!settings.available) {
    el('settingsPanel').innerHTML = `${settings.gpu ? `<div class="gpu-bar"><i style="width:${100 * settings.gpu.used / settings.gpu.total}%;background:#5b8def"></i></div>` : ''}
      <span class="note">${now} This model has its own start command; change it in Settings.</span>`;
    return;
  }
  const current = settings.current;
  const contexts = CONTEXT_STEPS.filter((size) => size <= (settings.trainedContext ?? 262144));
  if(current.context && !contexts.includes(current.context)) contexts.push(current.context);
  const contextSteps = contexts.sort((first, second) => first - second).map((size) => [size, `${size / 1024}k tokens`]);
  const changed = Object.keys(settings.overrides).length > 0;
  el('settingsPanel').innerHTML = `
    <div class="settings-fields">
      <label>Context<select data-setting="context">${settingOptions(contextSteps, current.context, settings.defaults.context)}</select></label>
      <label>Thinking<select data-setting="thinking">${settingOptions(THINKING_STEPS, current.thinking, settings.defaults.thinking)}</select></label>
      <label title="8-bit halves the memory, 4-bit quarters it, at a small cost in quality">Context memory<select data-setting="kv">${settingOptions(KV_STEPS, current.kv, settings.defaults.kv)}</select></label>
      ${settings.mtpPossible ? `<label><input type="checkbox" data-setting="mtp" ${current.mtp ? 'checked' : ''}> MTP (writes faster, needs a little memory)</label>` : ''}
    </div>
    ${settings.gpu ? `<div class="gpu-bar" id="gpuBar"></div>
    <div class="gpu-legend" id="gpuLegend"><span>estimating…</span></div>` : ''}
    <div class="settings-actions">
      <button type="button" class="primary" data-settings-apply>Apply (restarts the model)</button>
      <button type="button" data-settings-reset ${changed ? '' : 'disabled'}>Reset to defaults</button>
      <button type="button" data-settings-save ${changed ? '' : 'disabled'}>Save as default</button>
      <span class="note">${changed ? 'Your changes are active, not saved as default. ' : ''}${now}</span>
    </div>`;
  if(settings.gpu) estimateSettings();
}

function settingOptions(steps, selected, fallback) {
  return steps.map(([value, name]) => `<option value="${value}" ${String(value) === String(selected) ? 'selected' : ''}>${name}${String(value) === String(fallback) ? ' (default)' : ''}</option>`).join('');
}

function settingsFromPanel() {
  const values = {};
  for(const field of el('settingsPanel').querySelectorAll('[data-setting]')) {
    const key = field.dataset.setting;
    values[key] = field.type === 'checkbox' ? field.checked : key === 'kv' ? field.value : Number(field.value);
  }
  return values;
}

async function estimateSettings() {
  const result = await postJson('/api/settings/estimate', { id: modelSettings.id, values: settingsFromPanel() });
  if(result.error) {
    el('gpuLegend').innerHTML = `<span class="settings-warning">${escapeHtml(result.error)}</span>`;
    return;
  }
  el('gpuBar').innerHTML = GPU_PARTS.map(([key, , color]) => `<i style="width:${100 * result[key] / result.total}%;background:${color}" title="${gb(result[key])}"></i>`).join('');
  const parts = GPU_PARTS.filter(([key]) => result[key] > 0).map(([key, name, color]) => `<span><b style="background:${color}"></b>${name} ${gb(result[key])}</span>`).join('');
  const room = result.free < 1024
    ? `<span class="settings-warning">Only ${gb(Math.max(0, result.free))} left: too little, llama.cpp would move parts into the slower RAM</span>`
    : `<span>${gb(result.free)} of ${gb(result.total)} left for Windows and other programs</span>`;
  el('gpuLegend').innerHTML = parts + room;
}

function gb(mib) {
  return `${(mib / 1024).toFixed(1)} GB`;
}

el('useTools').checked = localStorage.getItem('llocal-tools') !== 'off';
el('useTools').addEventListener('change', () => localStorage.setItem('llocal-tools', el('useTools').checked ? 'on' : 'off'));

el('settingsPanel').addEventListener('change', () => {
  clearTimeout(estimateTimer);
  estimateTimer = setTimeout(estimateSettings, 250);
});

el('settingsPanel').addEventListener('click', async (event) => {
  const button = event.target.closest('button');
  if(!button) return;
  const id = modelSettings.id;
  if(button.hasAttribute('data-settings-apply')) {
    await post('/api/settings/apply', { id, values: settingsFromPanel() });
  } else if(button.hasAttribute('data-settings-reset')) {
    await post('/api/settings/apply', { id, values: {} });
  } else if(button.hasAttribute('data-settings-save')) {
    const result = await postJson('/api/settings/save', { id });
    if(result.error) {
      el('gpuLegend').innerHTML = `<span class="settings-warning">${escapeHtml(result.error)}</span>`;
      return;
    }
  }
  await loadSettings();
  refresh();
});

async function openPhone() {
  el('settings').hidden = true;
  el('phonePanel').hidden = false;
  renderPhone(await getJson('/api/phone'));
}

function renderPhone(status) {
  el('phoneBody').innerHTML = `
    <p>Open this link once on your phone (same Wi-Fi, port ${status.port}). It contains the access code; the phone remembers it afterwards.</p>
    <div class="phone-link">${escapeHtml(status.url)}</div>
    <p class="note">The connection is encrypted with a certificate llocal makes itself, so the phone's browser warns once that it is not private:
      tap "Advanced" and go on. To end the warning for good, install llocal's certificate on the phone: open
      <span class="phone-link">${escapeHtml(status.certificate)}</span> there, then search the phone's Settings for "CA certificate"
      and install the downloaded file (on Samsung: Security and privacy, Other security settings, Install from device storage).</p>
    <p class="note">Anyone with this link in your network can use llocal like you, except opening coding agents and folders on the PC.
      "New code" makes old links stop working. Windows asks once whether llocal may be reached from the network, and the network should be set to "Private".</p>
    <div class="panel-actions"><button type="button" id="phoneNewCode">New code</button></div>`;
}

el('phoneBody').addEventListener('click', async (event) => {
  if(event.target.id !== 'phoneNewCode') return;
  const status = await postJson('/api/phone/new-code', {});
  if(document.body.classList.contains('remote')) location.href = status.url;
  else renderPhone(status);
});

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-drawer]');
  if(button && !phoneLayout.matches) {
    const collapsed = button.dataset.drawer === 'side' ? 'chats-collapsed' : 'aside-collapsed';
    try { localStorage.setItem(`llocal-${collapsed}`, document.body.classList.toggle(collapsed)); } catch {}
    return;
  }
  if(button) {
    document.body.classList.toggle(`drawer-${button.dataset.drawer}`);
    return;
  }
  if(event.target.classList.contains('panel')) event.target.hidden = true;
  if(event.target.closest('[data-close-drawer]')) {
    closeDrawers();
    return;
  }
  if(!event.target.closest('aside, .gallery')) closeDrawers();
});

el('camera').addEventListener('change', () => {
  addPictures([...el('camera').files]);
  el('camera').value = '';
});

el('upload').addEventListener('change', () => {
  addPictures([...el('upload').files]);
  el('upload').value = '';
});

el('attach').addEventListener('change', () => {
  for(const file of el('attach').files) {
    if(file.type.startsWith('image/')) pastePicture(file, true);
    else addDocument(file).catch((error) => addMessage('model', `Error: ${error.message}`));
  }
  el('attach').value = '';
});

async function addDocument(file) {
  chatId ??= newId();
  const session = chatId;
  const jobId = newId();
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new Error(`could not read ${file.name}`));
    reader.readAsDataURL(file);
  });
  chat.push({ role: 'user', content: file.name, model: activeId, jobId, document: null });
  renderSession();
  setTimeout(syncJobs, 300);
  const result = await postJson('/api/documents/add', { session, jobId, name: file.name, data, model: activeId });
  await loadChats();
  if(session === chatId) await reloadChat();
  if(result.error) throw new Error(result.error);
}

function closeDrawers() {
  document.body.classList.remove('drawer-aside', 'drawer-side');
}

async function renderStatusBar() {
  const values = await getJson('/api/sensors');
  const level = (value, warm, hot) => value >= hot ? 'hot' : value >= warm ? 'warm' : 'cool';
  const reading = (value, warm, hot, unit = '') => `<b class="${level(value, warm, hot)}">${value}${unit}</b>`;
  const parts = [];
  if('gpuPower' in values || 'cpuPower' in values) parts.push(reading((values.gpuPower ?? 0) + (values.cpuPower ?? 0), 90, 180, 'W'));
  const fan = (rpm) => `${reading(rpm, 3000, 4500)}⛭`;
  const group = (name, power, powerWarm, powerHot, temperature, warm, hot, rpm) => `${name} ${[
    power === undefined ? null : reading(power, powerWarm, powerHot, 'W'), reading(temperature, warm, hot, '°'), rpm === undefined ? null : fan(rpm)].filter(Boolean).join('|')}`;
  if(values.gpuLost) parts.push('<b class="hot" title="Windows lost the graphics card after a driver error, or a GPU mode such as Eco turned it off: models on it cannot start. Switch the GPU mode back, or restart the PC.">GPU not reachable</b>');
  if('gpuTemp' in values) parts.push(group('GPU', values.gpuPower, 60, 120, values.gpuTemp, 65, 80, values.gpuFan));
  if('cpuTemp' in values) parts.push(group('CPU', values.cpuPower, 45, 90, values.cpuTemp, 70, 85, values.cpuFan));
  if('diskFree' in values) parts.push(`<b class="${values.diskFree < 10 ? 'hot' : 'warm'}" title="Free space on the drive with the models; a model download needs 10 to 20 GB">disk ${values.diskFree} GB free</b>`);
  el('statusReadings').hidden = !parts.length;
  el('statusReadings').innerHTML = parts.join('    ');
}

async function markRemote() {
  const client = await getJson('/api/client');
  document.body.classList.toggle('remote', client.remote);
}

function toggleConsole() {
  el('consolePanel').hidden = !el('consolePanel').hidden;
  el('consoleToggle').classList.toggle('pressed', !el('consolePanel').hidden);
  refreshConsole();
}

async function syncJobs() {
  const serverJobs = await getJson('/api/jobs');
  if(!Array.isArray(serverJobs)) return;
  serverQueue = serverJobs;
  renderQueue();
  for(const [jobId, live] of Object.entries(liveAnswers)) {
    const stage = serverJobs.find((job) => job.jobId === jobId)?.stage;
    if(stage && stage !== live.stage) {
      live.stage = stage;
      showLiveAnswer(live, false);
    }
  }
  const busy = JSON.stringify(serverJobs.map((job) => [job.session, job.state]));
  if(busy !== busySeen) {
    busySeen = busy;
    await loadChats();
  }
  const onServer = new Set(serverJobs.map((job) => job.jobId));
  const othersChatEnded = [...othersChatJobs].some((id) => !onServer.has(id));
  othersChatJobs = new Set(serverJobs.filter((job) => job.kind === 'chat' && !liveAnswers[job.jobId]).map((job) => job.jobId));
  const finished = jobs.filter((job) => job.state === 'running' && !onServer.has(job.id) && Date.now() - job.started > 3000);
  const fresh = jobs.filter((job) => job.state === 'running' && !onServer.has(job.id) && Date.now() - job.started <= 3000);
  const progressBefore = progressSignature();
  const previewsBefore = previewSignature();
  const savedBefore = savedSignature();
  jobs = [...serverJobs.filter((job) => job.kind === 'picture' && !job.private && !stoppedJobs.has(job.jobId)).map(pictureJob), ...fresh];
  if(othersChatEnded || finished.length) {
    await Promise.all([loadPictures(), loadChats()]);
    if(chatId) await reloadChat();
    if(savedFromDrawn(focus)) setFocus(savedFromDrawn(focus));
    return;
  }
  if(savedSignature() !== savedBefore) {
    await loadPictures();
    if(chatId) await reloadChat();
    if(savedFromDrawn(focus)) setFocus(savedFromDrawn(focus));
  }
  else if(previewSignature() !== previewsBefore) {
    renderFocus();
    renderStrip();
  }
  if(progressSignature() !== progressBefore) for(const job of jobs) renderProgress(job);
}

function pictureJob(job) {
  return { ...job, id: job.jobId, state: 'running', stage: job.stage ?? 'waiting in the queue', progress: job.progress ?? 0, started: Date.now(),
    previews: job.previews ? [...Array(job.previews)].map((_, index) => `/api/jobs/${job.jobId}/preview/${index}`) : undefined };
}

function progressSignature() {
  return JSON.stringify(jobs.map((job) => [job.id, job.stage, job.progress]));
}

function savedSignature() {
  return JSON.stringify(jobs.map((job) => [job.id, job.saved ?? 0]));
}

function previewSignature() {
  return JSON.stringify(jobs.map((job) => [job.id, job.previews?.length ?? 0]));
}

async function refreshConsole() {
  if(el('consolePanel').hidden) return;
  const result = await getJson(`/api/console?version=${consoleVersion}&known=${consoleKnown.total}`);
  if(!result.lines) return;
  const node = el('console');
  const atBottom = node.scrollTop + node.clientHeight >= node.scrollHeight - 20;
  consoleVersion = result.version;
  const appending = result.start === consoleKnown.total && consoleKnown.total > consoleKnown.first;
  if(appending) node.append('\n' + result.lines.join('\n'));
  else node.textContent = [...(node.textContent ? node.textContent.split('\n') : []).slice(0, Math.max(0, result.start - consoleKnown.first)), ...result.lines].join('\n');
  consoleKnown = { first: consoleKnown.total ? Math.min(consoleKnown.first, result.start) : result.start, total: result.total };
  if(atBottom) node.scrollTop = node.scrollHeight;
}

let sessionChanging = false;

async function syncSession() {
  if(sessionChanging) return;
  const serverPrivate = (await getJson('/api/session')).private;
  if(serverPrivate === document.body.classList.contains('private')) return;
  showPrivate(serverPrivate);
  await loadHistory();
  await loadPictures();
}

function showPrivate(on) {
  el('endPrivate').hidden = !on;
  el('privateNote').hidden = !on;
  el('openFolder').hidden = on;
  document.body.classList.toggle('private', on);
  renderInput();
}

for(const button of [el('endPrivate'), el('endPrivateDrawer')]) button.addEventListener('click', () => {
  if(confirm('End the private session? Its pictures, prompts, sessions and logs are deleted.')) setPrivate(false);
});

async function setPrivate(on) {
  sessionChanging = true;
  await post('/api/session', { private: on });
  jobs = [];
  chat = [];
  chatId = null;
  focus = null;
  references = [];
  consoleVersion = -1;
  consoleKnown = { first: 0, total: 0 };
  el('console').textContent = '';
  showPrivate(on);
  await loadHistory();
  await loadPictures();
  await loadChats();
  sessionChanging = false;
}

async function loadHistory() {
  history = await getJson('/api/history');
}

function rememberPrompt(mode, text) {
  history[mode] = [...history[mode].filter((entry) => entry !== text), text];
  historyIndex = null;
  post('/api/history', { mode, text });
}

function browseHistory(step) {
  const entries = history[pictureMode() ? 'picture' : 'chat'];
  if(!entries.length) return;
  const next = (historyIndex ?? entries.length) + step;
  historyIndex = Math.min(Math.max(next, 0), entries.length);
  setInput(entries[historyIndex] ?? '');
}

let chatId = null;
let chatSummaries = [];

async function loadChats() {
  chatSummaries = await getJson('/api/chats');
  renderChatList();
}

let seenInMemory = {};

function seenChats() {
  if(document.body.classList.contains('private')) return seenInMemory;
  try { return JSON.parse(localStorage.getItem('llocal-seen') || '{}'); } catch { return {}; }
}

function markSeen(id, updated) {
  const seen = seenChats();
  if(seen[id] === updated) return;
  seen[id] = updated;
  if(document.body.classList.contains('private')) seenInMemory = seen;
  else try { localStorage.setItem('llocal-seen', JSON.stringify(seen)); } catch {}
}

function chatStates(id) {
  const queued = serverQueue ?? [];
  const running = queued.some((job) => job.session === id && job.state === 'running');
  const waiting = queued.filter((job) => job.session === id && job.state === 'waiting').length;
  return (running ? '<span class="chat-state running">answering</span>' : '') + (waiting ? `<span class="chat-state waiting">${waiting} waiting</span>` : '');
}

function renderChatList() {
  const inChats = !terminal && el('sessionStart').hidden;
  const open = inChats ? chatSummaries.find((summary) => summary.id === chatId) : null;
  if(open) markSeen(open.id, open.updated);
  const seen = seenChats();
  const list = `<div class="new-row"><div class="chat-entry new-chat ${chatId || !inChats ? '' : 'selected'}" data-new-chat title="Start a new session"><b>+ Session</b></div>`
    + agents.map((agent) => `<div class="chat-entry new-chat ${el('sessionStart').hidden || el('sessionStart').dataset.agent !== agent.id ? '' : 'selected'}" data-new-session="${agent.id}" title="Open ${escapeHtml(agent.name)} here in a terminal, with a coding model and a project folder"><b>+ ${escapeHtml(agent.name)}</b></div>`).join('')
    + '<div class="chat-entry new-chat" data-new-terminal title="Open a PowerShell on the PC here"><b>+ Terminal</b></div>'
    + '</div>'
    + `<div class="chat-entry pinned ${inChats && assisting() ? 'selected' : ''}" data-chat="${ASSISTANT_CHAT}">
      <b>llocal assistant</b><span class="note">help, model advice, finding sessions</span>${chatStates(ASSISTANT_CHAT)}
      <button type="button" data-delete-chat="${ASSISTANT_CHAT}" title="Clear the assistant's history">×</button>
    </div>`
    + withSubtasksUnderTheirSession(openTerminals).map((entry) => `
    <div class="chat-entry ${entry.id === terminal?.id ? 'selected' : ''} ${entry.asker ? 'subtask' : ''}" data-terminal="${entry.id}">
      <b>${entry.number ? `<span class="number">#${entry.number}</span> ` : ''}${escapeHtml(entry.agent ? entry.title : entry.name)}</b>
      ${entry.agent ? `<span class="note">${sessionPlace(entry)}</span>` : ''}
      <span class="note">${terminalNote(entry)}</span>
      ${entry.agent ? forgetButton(entry.id) : `<button type="button" data-close-terminal="${entry.id}" title="Close this terminal and end its program">×</button>`}
    </div>`).join('')
    + savedSessions.filter((saved) => !document.body.classList.contains('private') && !openTerminals.some((entry) => entry.id === saved.id)).map((saved) => `
    <div class="chat-entry" data-session="${saved.id}" title="Open ${escapeHtml(agentName(saved.agent))} here again and continue this session">
      <b>${saved.number ? `<span class="number">#${saved.number}</span> ` : ''}${escapeHtml(saved.title)}</b>
      <span class="note">${sessionPlace(saved)}</span>
      <span class="note">${saved.updated.replace('T', ' ')}</span>
      ${forgetButton(saved.id)}
    </div>`).join('')
    + chatSummaries.map((summary) => chatCard(summary, seen)).join('');
  drawList('chats', list);
  el('chatListTitle').textContent = document.body.classList.contains('private') ? 'Private sessions' : 'Sessions';
}

function sessionPlace(session) {
  return `${escapeHtml(agentName(session.agent))} · ${escapeHtml(modelName(session.model))} · ${escapeHtml(session.folder.split(/[\\/]/).pop())}`;
}

function forgetButton(id) {
  return `<button type="button" data-forget-session="${id}" title="Remove this session here; its program ends if it runs and keeps its own history">×</button>`;
}

function withSubtasksUnderTheirSession(entries) {
  const asking = entries.filter((entry) => !entry.asker || !entries.some((other) => other.id === entry.asker));
  return asking.flatMap((entry) => [entry, ...entries.filter((other) => other.asker === entry.id)]);
}

function chatCard(summary, seen = seenChats()) {
  const unread = seen[summary.id] && summary.updated > seen[summary.id] && summary.id !== chatId;
  return `
    <div class="chat-entry ${summary.id === chatId && !terminal && el('sessionStart').hidden ? 'selected' : ''}" data-chat="${summary.id}">
      ${pictureByName(summary.cover) ? mediaTag(pictureByName(summary.cover), 'loading="lazy" class="cover"') : ''}
      <b>${summary.number ? `<span class="number">#${summary.number}</span> ` : ''}${escapeHtml(summary.title)}</b>
      <span class="note">${summary.updated.slice(0, 16).replace('T', ' ')} · ${summary.messages} messages${summary.pictures ? ` · ${summary.pictures} pictures` : ''}</span>
      <span class="note">${summary.models.map((id) => escapeHtml(modelName(id))).join(', ')}</span>${chatStates(summary.id)}
      ${unread ? '<span class="unread" title="New since you last opened this session"></span>' : ''}
      <button type="button" data-delete-chat="${summary.id}" title="Delete this session and its pictures">×</button>
    </div>`;
}

async function openChatAt(sessionId, jobId) {
  if(sessionId === ASSISTANT_CHAT || chatSummaryById(sessionId)) await openChat(sessionId);
  else if(sessionId !== chatId) return;
  const prompt = jobId && el('log').querySelector(`[data-job="${jobId}"]`);
  if(!prompt) return;
  prompt.scrollIntoView({ block: 'center', behavior: 'smooth' });
  prompt.classList.add('spotlight');
  setTimeout(() => prompt.classList.remove('spotlight'), 2500);
}

async function openChat(id) {
  closeDrawers();
  leaveTerminal();
  hideSwitchNote();
  chatId = id;
  focus = null;
  references = [];
  await reloadChat();
  if(chatId !== id) return;
  const used = lastUsedModel(chat);
  if(!assisting() && used) selectModel(used);
}

function lastUsedModel(messages) {
  return messages.map((message) => message.job?.model ?? message.model).findLast((id) => modelById(id) && !HELPER_KINDS.includes(modelById(id).kind));
}

async function reloadChat() {
  const id = chatId;
  const messages = id ? (await getJson(`/api/chats/${id}`)).messages : [];
  if(id !== chatId) return;
  chat = messages;
  renderSession();
}

function newChat() {
  closeDrawers();
  leaveTerminal();
  chatId = null;
  chat = [];
  focus = null;
  references = [];
  renderSession();
}

el('chats').addEventListener('click', async (event) => {
  const remove = event.target.closest('[data-delete-chat]');
  if(remove) {
    await clearChat(remove.dataset.deleteChat);
    return;
  }
  const interrupt = event.target.closest('[data-interrupt]');
  if(interrupt) {
    interrupt.disabled = true;
    await post(`/api/terminals/${interrupt.dataset.interrupt}/interrupt`, {});
    return;
  }
  const closing = event.target.closest('[data-close-terminal]');
  if(closing) {
    await closeTerminal(closing.dataset.closeTerminal);
    return;
  }
  const forget = event.target.closest('[data-forget-session]');
  if(forget) {
    const id = forget.dataset.forgetSession;
    if(confirm('Remove this session here? Its program ends if it runs and keeps its own history.')) {
      if(openTerminals.some((entry) => entry.id === id)) await closeTerminal(id);
      await post('/api/agent-sessions/forget', { id });
      await loadTerminals();
    }
    return;
  }
  const session = event.target.closest('[data-new-session]');
  const opened = event.target.closest('[data-terminal]');
  const saved = event.target.closest('[data-session]');
  const entry = event.target.closest('[data-chat]');
  if(event.target.closest('[data-new-chat]')) newChat();
  else if(event.target.closest('[data-new-terminal]')) openShell();
  else if(session) startSession(session.dataset.newSession);
  else if(opened) showTerminal(opened.dataset.terminal);
  else if(saved) resumeSession(saved.dataset.session);
  else if(entry) openChat(entry.dataset.chat);
});

async function resumeSession(id) {
  const opened = await postJson('/api/terminals', { session: id });
  if(opened.id) await showTerminal(opened.id);
}

const agentName = (id) => agents.find((agent) => agent.id === id)?.name ?? id;

async function clearChat(id) {
  const pictures = id === ASSISTANT_CHAT ? 0 : (chatSummaryById(id)?.pictures ?? sessionPictures().length);
  const question = id === ASSISTANT_CHAT ? "Clear the llocal assistant's history?" : pictures ? `Delete this session and its ${pictures} pictures from disk?` : 'Delete this session?';
  if(!confirm(question)) return;
  await post('/api/chats/delete', { id });
  if(id === chatId && id !== ASSISTANT_CHAT) {
    newChat();
    if(defaults.chat) selectModel(defaults.chat);
  }
  await Promise.all([loadPictures(), loadChats()]);
  if(assisting()) await reloadChat();
}

el('clearChat').addEventListener('click', () => clearChat(chatId));

function renderSession() {
  renderChatList();
  renderLog();
  renderPictureState();
}

function renderPictureState() {
  renderFocus();
  renderStrip();
  renderSelection();
  renderInput();
  savePageState();
}

function sessionPictures() {
  return chat.flatMap((message) => message.pictures ?? []).map(pictureByName).filter(Boolean);
}

function galleryItems() {
  const drawn = runningPictureJobs().flatMap((job) => (job.previews ?? []).slice(job.saved ?? 0).map((preview) => ({ key: preview, src: preview, job })));
  return [...sessionPictures().map((picture) => ({ key: picture.name, src: pictureUrl(picture.name), picture })), ...drawn];
}

function runningPictureJobs() {
  return jobs.filter((job) => job.state === 'running' && job.session === chatId);
}

function selection() {
  if(references.length) return references;
  return focus && !focusIgnored && isStill(focus) ? [focus] : [];
}

function renderLog() {
  renderFollowUps();
  el('log').innerHTML = '';
  if(!chat.length) {
    el('log').innerHTML = `<div class="empty">${assisting() ? 'Ask how llocal works, which model fits a task, or ask it to find a session, start one, pick a model or set the picture options. It knows the help text, the models and your chats.'
      : activeModel() ? 'Ask anything, or pick the picture model and describe a picture. Switching the model keeps this session: the next answer comes from the model you pick.' : 'Pick a model on the left and type below; your first prompt loads it.'}</div>`;
    return;
  }
  const newestPrepared = chat.findLast((message) => message.actions?.some((action) => action.name === 'prepared_change'))?.jobId;
  for(const message of chat) {
    if(message.job) addPromptMessage(message);
    else if(message.pictures) addPicturesMessage(message);
    else if(message.error) addMessage('model', `${modelName(message.model)} failed: ${message.error}`, message.model, message.time).classList.add('failed');
    else if(message.role === 'user') addChatPrompt(message);
    else if(message.role === 'summary') addMessage('summary', message.content).insertAdjacentHTML('afterbegin', '<span class="message-model">earlier messages, compacted</span>');
    else {
      const node = addMessage('model', '', message.model, message.time);
      fillAnswer(node, message.thoughts ?? '', message.content, message.tools ?? []);
      node.insertAdjacentHTML('beforeend', actionsHtml(message.actions ?? [], message.jobId === newestPrepared ? message.jobId : null));
      if(voice.speak && message.content) node.insertAdjacentHTML('beforeend', `<button type="button" class="read-aloud" data-read-aloud="${chat.indexOf(message)}" title="Read aloud; click again to stop"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/></svg></button>`);
    }
  }
}

function actionsHtml(actions, preparedJob = null) {
  return actions.map((action) => {
    const values = action.arguments;
    switch(action.name) {
      case 'show_chats': {
        const found = values.chat_ids.map(chatSummaryById).filter(Boolean);
        return found.length ? `<div class="assistant-chats">${found.map(chatCard).join('')}</div>`
          : '<div class="done">No matching session.</div>';
      }
      case 'open_chat': return `<div class="done">✓ Opened ${escapeHtml(chatSummaryById(values.chat_id)?.title ?? 'a session')}</div>`;
      case 'new_chat': return `<div class="done">✓ Started a new chat with ${escapeHtml(modelName(values.model_id))}</div>`;
      case 'pick_model': return `<div class="done">✓ Picked ${escapeHtml(modelName(values.model_id))}</div>`;
      case 'open_panel': return `<div class="done">✓ Opened ${values.panel === 'phone' ? 'Phone link' : 'Settings'}</div>`;
      case 'set_picture_options': return '<div class="done">✓ Set the picture options</div>';
      case 'start_private_session': return '<div class="done">✓ Asked for a private session</div>';
      case 'start_assistant_session': return sessionCard(values.session, `Assistant: ${values.request}`, `data-start-assistant="${escapeHtml(values.request)}"`);
      case 'start_session': return values.error ? `<div class="done">${escapeHtml(values.error)}</div>`
        : agents.some((agent) => agent.id === values.agent_id) && modelById(values.model_id)
          ? sessionCard(values.session, [agentName(values.agent_id), modelName(values.model_id), values.folder?.split(/[\\/]/).pop()].filter(Boolean).join(' · '),
            `data-start-agent="${escapeHtml(values.agent_id)}" data-start-model="${escapeHtml(values.model_id)}"`)
          : `<div class="done">There is no agent ${escapeHtml(values.agent_id)} with a model ${escapeHtml(values.model_id)}.</div>`;
      case 'offer_feature': return `<div class="prepared"><b>llocal cannot do this yet:</b> ${escapeHtml(values.feature)}
        <div class="panel-actions"><button type="button" data-add-feature="${escapeHtml(values.feature)}">Let a coding agent add it</button></div></div>`;
      case 'prepared_change': {
        const outcome = { applied: '✓ Applied', dropped: 'Dropped' }[values.outcome];
        const decision = outcome ? `<div class="done">${outcome}</div>` : preparedJob ? `<div class="panel-actions">
          <button type="button" class="primary" data-prepared-job="${preparedJob}" data-apply="yes">Apply</button>
          <button type="button" data-prepared-job="${preparedJob}" data-apply="no">Drop</button></div>` : '';
        return `<div class="prepared"><b>Prepared, not applied yet:</b> ${values.changes.map(escapeHtml).join('; ')}${decision}</div>`;
      }
      default: return `<div class="done">Unknown action ${escapeHtml(action.name)}</div>`;
    }
  }).join('');
}

function addChatPrompt(message) {
  const prompt = addMessage('user', 'document' in message ? `📄 ${message.content}` : message.content, message.model, message.time);
  prompt.dataset.job = message.jobId ?? '';
  if('document' in message) prompt.classList.add('document');
  prompt.insertAdjacentHTML('afterbegin', thumbs(message.selection ?? []));
  const live = liveAnswers[message.jobId];
  if(!live || chat.some((answer) => answer.role === 'assistant' && answer.jobId === message.jobId)) return;
  live.node = addMessage('model', '', live.model);
  showLiveAnswer(live);
}

function showLiveAnswer(live, stepsChanged = true) {
  if(!live.node?.isConnected) return;
  if(stepsChanged || !live.started || !live.shown) {
    fillAnswer(live.node, live.thoughts, live.started ? live.reply : 'waiting in the queue…', live.steps);
    live.shown = live.started ? { reply: live.reply.length, thoughts: live.thoughts.length } : null;
  } else {
    const thinking = live.node.querySelector('details.thinking');
    thinking.hidden = !live.thoughts;
    thinking.querySelector('pre').append(live.thoughts.slice(live.shown.thoughts));
    live.node.lastElementChild.querySelector('.thinking-now')?.remove();
    live.node.lastElementChild.append(live.reply.slice(live.shown.reply));
    live.shown = { reply: live.reply.length, thoughts: live.thoughts.length };
  }
  live.node.lastElementChild.querySelector('.thinking-now')?.remove();
  const doing = live.thinking ? 'thinking' : live.stage && live.stage !== 'answering' ? live.stage : '';
  if(live.started && doing) live.node.lastElementChild.insertAdjacentHTML('beforeend', `<span class="thinking-now">${escapeHtml(doing)}…</span>`);
  if(!live.scrollPending) {
    live.scrollPending = true;
    requestAnimationFrame(() => { live.scrollPending = false; scrollChatToEnd(); });
  }
}

function addPromptMessage(message) {
  const node = addMessage('user', message.content, message.job.model ?? imageModel()?.id, message.time);
  node.dataset.job = message.job.jobId ?? '';
  const running = jobs.find((job) => job.id === message.job.jobId && job.state === 'running');
  node.insertAdjacentHTML('afterbegin', thumbs(message.job.references ?? (message.job.edit ? [message.job.edit] : [])));
  node.insertAdjacentHTML('beforeend', `<div class="message-tags">${escapeHtml(entryTags(message.job))}</div>`
    + (running ? `<div class="entry-status" data-progress="${running.id}">${entryStatus(running)}</div>` : ''));
}

function addPicturesMessage(message) {
  const node = addMessage('model', '', message.model, message.time);
  const made = message.pictures.filter(pictureByName);
  const first = made.length && pictureByName(made[0]);
  node.insertAdjacentHTML('beforeend', made.length ? thumbs(made) + (first.seconds ? `<div class="message-tags">${madeIn(first)}${made.length > 1 ? ' each' : ''}${first.summary ? ` · ${escapeHtml(first.summary)}` : ''}</div>` : '')
    : '<span class="note">deleted</span>');
}

function madeIn(picture) {
  const drawnBy = PICTURE_MODEL_NAMES[picture.pictureModel];
  const how = drawnBy && [drawnBy, picture.steps && `${picture.steps} steps`, picture.pictureModel === 'moss' && picture.cfg && `CFG ${picture.cfg}`].filter(Boolean).join(' · ');
  return `${picture.request === 'pasted picture' ? 'interpreted' : 'rendered'}${how ? ` by ${how}` : ''} in ${renderTime(picture.seconds)}`;
}

function pictureLabel(picture) {
  return picture.summary ?? picture.request;
}

function thumbs(names) {
  const shown = names.map(pictureByName).filter(Boolean);
  return shown.length ? `<div class="message-pictures">${shown.map((picture) => `<button type="button" class="thumb" data-pick="${encodeURIComponent(picture.name)}" title="${escapeHtml(pictureLabel(picture))}">${mediaTag(picture, 'loading="lazy"')}</button>`).join('')}</div>` : '';
}

function scrollChatToEnd() {
  for(const node of [el('log'), el('chatScroll')]) node.scrollTop = node.scrollHeight;
}

function addMessage(role, text, modelId = null, time = new Date().toISOString()) {
  el('log').querySelector('.empty')?.remove();
  const node = document.createElement('div');
  node.className = `message ${role}`;
  node.innerHTML = role === 'user' ? linkified(text) : formatted(text);
  if(modelId) {
    const label = document.createElement('span');
    label.className = 'message-model';
    label.textContent = [role === 'user' ? `to ${modelName(modelId)}` : modelName(modelId), time && clockTime(time)].filter(Boolean).join(' · ');
    node.prepend(label);
  }
  el('log').appendChild(node);
  scrollChatToEnd();
  return node;
}

function fillAnswer(node, thoughts, reply, steps = []) {
  let thinking = node.querySelector('details.thinking');
  if(!thinking) {
    thinking = document.createElement('details');
    thinking.className = 'thinking';
    thinking.innerHTML = '<summary>thinking</summary><pre></pre>';
    node.append(thinking, document.createElement('div'), document.createElement('div'));
  }
  thinking.hidden = !thoughts;
  thinking.querySelector('pre').textContent = thoughts;
  node.children[node.children.length - 2].className = 'tool-steps';
  node.children[node.children.length - 2].innerHTML = steps.map((step) => `
    <details class="tool-step"><summary>🔧 ${escapeHtml(toolLabel(step))}${step.result === undefined ? ' …' : ''}</summary><pre>${escapeHtml(step.result ?? '')}</pre></details>`).join('');
  node.lastElementChild.innerHTML = formatted(reply);
}

function toolLabel(step) {
  const names = { searxng_web_search: 'searched the web', web_url_read: 'read a page', searxng_search_suggestions: 'asked for search suggestions' };
  const detail = step.arguments.query ?? step.arguments.url ?? JSON.stringify(step.arguments);
  return `${names[step.name] ?? step.name}: ${detail}`;
}

async function compactChat() {
  if(!chatId || !activeId) return;
  const session = chatId;
  setTimeout(syncJobs, 300);
  const response = await post('/api/chats/compact', { session, id: activeId });
  if(!response.ok) throw new Error((await response.json()).error);
  if(session === chatId) await reloadChat();
}

async function sendChat(text) {
  hideSwitchNote();
  followUps = { session: null, items: [] };
  chatId ??= newId();
  const session = chatId;
  const selected = [...selection()];
  const jobId = newId();
  const live = { model: assisting() ? defaults.assistant : activeId, session: chatId, thoughts: '', reply: '', steps: [], started: false, stopped: false, actions: [], node: null, aloud: answerAloud };
  answerAloud = false;
  liveAnswers[jobId] = live;
  chat.push({ role: 'user', content: text, model: assisting() ? ASSISTANT_CHAT : live.model, jobId, ...(selected.length ? { selection: selected } : {}) });
  renderLog();
  savePageState();
  setTimeout(syncJobs, 300);
  try {
    const response = await post('/api/chat', { id: live.model, jobId, session, text, selection: selected, tools: el('useTools').checked });
    if(!response.ok) throw new Error((await response.json()).error);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while(true) {
      const { done, value } = await reader.read();
      if(done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      let stepsChanged = false;
      for(const line of lines) {
        if(!line.startsWith('data: ')) continue;
        const event = JSON.parse(line.slice(6));
        stepsChanged ||= !!(event.tool || event.toolResult || event.error);
        if(event.compacting) live.reply = 'compacting earlier messages…';
        if(event.compacted) live.reply = '';
        if(event.compacting || event.compacted) {
          live.compacting = !!event.compacting;
          renderTopbar();
        }
        live.started ||= !!event.started;
        live.stopped ||= !!event.stopped;
        if(event.error) {
          live.reply = `${modelName(live.model)} failed: ${event.error}`;
          live.failed = true;
        }
        if(event.actions) live.actions = event.actions;
        if(event.stage) live.stage = event.stage;
        if(event.reasoning) {
          live.thoughts += event.reasoning;
          live.thinking = true;
        }
        if(event.content) {
          live.thinking = false;
          live.stage = 'answering';
          live.reply += event.content;
        }
        if(event.tool) live.steps.push({ ...event.tool });
        if(event.toolResult) live.steps.findLast((step) => step.name === event.toolResult.name && step.result === undefined).result = event.toolResult.result;
      }
      showLiveAnswer(live, stepsChanged);
    }
  } finally {
    delete liveAnswers[jobId];
  }
  if(live.stopped && !el('input').value) setInput(text);
  else await loadChats();
  if(live.actions.some((action) => action.arguments.session)) await loadTerminals();
  if(session === chatId) await reloadChat();
  for(const action of live.actions) await runAssistantAction(action);
  if(live.steps.some((step) => step.name === 'set_theme')) loadTheme();
  if(!live.stopped && !live.failed) suggestFollowUps(session, text, live.reply);
  if(live.aloud && !live.stopped && !live.failed) speakText(live.reply);
}

el('log').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-add-feature]');
  if(!button) return;
  button.disabled = true;
  const opened = await postJson('/api/assistant/add-feature', { feature: button.dataset.addFeature });
  if(opened.id) {
    await loadTerminals();
    button.parentElement.outerHTML = sessionCard(opened.id, button.dataset.addFeature);
  }
  else button.parentElement.outerHTML = `<div class="done">${escapeHtml(opened.error ?? 'The coding agent did not start.')}</div>`;
});

el('log').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-prepared-job]');
  if(!button) return;
  const row = button.parentElement;
  row.querySelectorAll('button').forEach((each) => { each.disabled = true; });
  const result = await postJson('/api/assistant/prepared', { jobId: button.dataset.preparedJob, apply: button.dataset.apply === 'yes' });
  if(result.error) {
    row.outerHTML = `<div class="done">${escapeHtml(result.error)}</div>`;
    return;
  }
  await reloadChat();
  refresh();
});

document.addEventListener('paste', (event) => {
  const files = [...event.clipboardData.items].filter((item) => item.type.startsWith('image/')).map((item) => item.getAsFile());
  if(!files.length || !pictureMode()) return;
  event.preventDefault();
  addPictures(files);
});

document.addEventListener('dragover', (event) => {
  if(event.dataTransfer.types.includes('Files') && pictureMode()) event.preventDefault();
});

document.addEventListener('drop', (event) => {
  const files = [...event.dataTransfer.files].filter((file) => file.type.startsWith('image/'));
  if(!files.length || !pictureMode()) return;
  event.preventDefault();
  addPictures(files);
});

function addPictures(files) {
  for(const file of files) pastePicture(file, files.length > 1);
}

async function pastePicture(file, asReference = false) {
  chatId ??= newId();
  const job = { id: newId(), session: chatId, text: 'pasted picture', pasted: true, edit: null, promptHelp: 'details', changeStrength: null,
    state: 'running', stage: 'reading the pasted picture', progress: 0, started: Date.now() };
  jobs = [...jobs, job].slice(-30);
  chat.push({ role: 'user', content: job.text, job: { ...job, jobId: job.id } });
  renderSession();
  const result = await (await fetch('/api/pictures/paste', { method: 'POST', body: JSON.stringify({
    data: await pngAtWorkingSize(file), session: job.session, jobId: job.id }) })).json();
  if(!await finishPictureJob(job, result)) return;
  if(asReference) {
    references = [...references, result.name];
    renderPictureState();
  } else {
    setFocus(result.name);
  }
}

async function condensePath(button) {
  const picture = pictureByName(focus);
  const session = chatId;
  button.disabled = true;
  button.textContent = 'condensing… (after the jobs in the queue)';
  const result = await (await fetch('/api/pictures/summary', { method: 'POST', body: JSON.stringify({
    name: picture.name, jobId: newId(), session }) })).json();
  if(result.error) {
    button.disabled = false;
    button.textContent = `could not condense: ${result.error}`.slice(0, 160);
    return;
  }
  if(chatId === session) await reloadChat();
}

function usePromptBlock(text) {
  selectModel(imageModel().id);
  focusIgnored = true;
  references = [];
  setInput(text);
  renderPictureState();
  if(!touchScreen.matches) el('input').focus();
}

el('log').addEventListener('click', (event) => {
  const button = event.target.closest('[data-use-prompt]');
  if(button) usePromptBlock(button.parentElement.querySelector('code').textContent);
});

function usePrompt(picture) {
  el('promptHelp').value = 'exact';
  setInput(picture.caption);
  renderInput();
  if(!touchScreen.matches) el('input').focus();
}

const stoppedJobs = new Set();

function stopJob(id) {
  post('/api/jobs/stop', { jobId: id });
  stoppedJobs.add(id);
  const job = jobs.find((candidate) => candidate.id === id);
  if(!job) return;
  job.state = 'stopped';
  jobs = jobs.filter((candidate) => candidate !== job);
  chat = chat.filter((message) => message.job?.jobId !== id);
  if(job.pasted || job.session !== chatId) {
    renderSession();
    return;
  }
  references = (job.references ?? []).filter(pictureByName);
  if(job.edit && pictureByName(job.edit)) focus = job.edit;
  focusIgnored = !job.edit;
  el('output').value = job.output;
  showSettings(job);
  setInput(job.text);
  renderSession();
  if(!touchScreen.matches) el('input').focus();
}

async function pngAtWorkingSize(file) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, Math.sqrt((1024 * 1024) / (bitmap.width * bitmap.height)));
  const snap = (pixels) => Math.max(256, Math.round((pixels * scale) / 16) * 16);
  const canvas = document.createElement('canvas');
  canvas.width = snap(bitmap.width);
  canvas.height = snap(bitmap.height);
  canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/png').split(',')[1];
}

async function sendPicture(text) {
  const chosen = [...selection()];
  const shape = el('shape').value;
  const [width, height] = pictureSize();
  const combining = chosen.length > 1;
  const output = combining ? 'png' : el('output').value;
  const edit = chosen.length === 1 ? chosen[0] : null;
  const clip = ['mp4', 'gif'].includes(output) ? { clipSeconds: Number(el('clipSeconds').value), fps: Number(el('clipFps').value) } : {};
  const sceneLines = text.split('\n').filter((line) => line.trim()).length;
  const count = combining ? 1 : output === 'story' && (el('promptHelp').value === 'exact' || sceneLines > 1) ? sceneLines
    : ['png', 'story'].includes(output) ? Number(el('count').value) : 1;
  chatId ??= newId();
  const job = { id: newId(), session: chatId, text, edit, output, count, promptHelp: combining ? 'details' : el('promptHelp').value, references: combining ? chosen : null, ...clip,
    pictureModel: el('pictureModel').value, ...drawingSampling(el('pictureModel').value), seed: el('fixedSeed').checked ? Number(el('seed').value) : null,
    changeStrength: output === 'png' && edit && !isQwen(el('pictureModel').value) ? Number(el('changeStrength').value) : null,
    width: Number(width), height: Number(height),
    state: 'running', stage: 'waiting in the queue', progress: 0, started: Date.now() };
  jobs = [...jobs, job].slice(-30);
  references = [];
  setTimeout(syncJobs, 300);
  chat.push({ role: 'user', content: text, job: { ...job, jobId: job.id } });
  renderSession();
  const result = await (await fetch('/api/picture', { method: 'POST', body: JSON.stringify({
    text, width, height, output, promptHelp: job.promptHelp, pictureModel: job.pictureModel, steps: job.steps, cfg: job.cfg, sampler: job.sampler, cache: job.cache, seed: job.seed,
    edit, changeStrength: job.changeStrength, references: job.references,
    clipSeconds: job.clipSeconds, fps: job.fps, count, session: job.session, jobId: job.id }) })).json();
  if(await finishPictureJob(job, result)) setFocus(focusAfterFinish(result));
}

function focusAfterFinish(result) {
  return savedFromDrawn(focus) ?? (pictureByName(focus) ? focus : result.name);
}

function savedFromDrawn(key) {
  const [, jobId, index] = key?.match(/^\/api\/jobs\/([^/]+)\/preview\/(\d+)$/) ?? [];
  return jobId ? chat.find((message) => message.jobId === jobId && message.pictures)?.pictures[Number(index)] : undefined;
}

async function finishPictureJob(job, result) {
  if(job.state === 'stopped') return false;
  job.state = 'done';
  delete job.previews;
  await Promise.all([loadPictures(), loadChats()]);
  if(job.session !== chatId) return false;
  await reloadChat();
  return !result.error;
}

const PROMPT_HELP_NAMES = { exact: 'your words exactly', details: 'details added', creative: 'details and ideas added' };
const PICTURE_MODEL_NAMES = { moss: 'MOSS', 'moss-fast': 'MOSS fast', qwen: 'Qwen', 'qwen-full': 'Qwen full' };

function entryTags(entry) {
  if(entry.pasted) return 'added picture';
  const kind = { mp4: 'video', gif: 'GIF' }[entry.output];
  const what = entry.output === 'story' ? `story${entry.count ? `, ${entry.count} scenes` : ''}`
    : entry.count > 1 ? `${entry.count} pictures`
    : entry.references?.length ? `from ${entry.references.length} pictures`
    : kind ? (entry.edit ? `${kind} from picture` : kind) : (entry.edit ? (entry.changeStrength ? `change, denoise ${entry.changeStrength}` : 'change') : 'new picture');
  const help = entry.references?.length ? { exact: 'your words exactly', details: 'cleaned up' }[entry.promptHelp] : PROMPT_HELP_NAMES[entry.promptHelp];
  const clip = entry.clipSeconds ? `${entry.clipSeconds} s at ${entry.fps} fps` : null;
  return [what, clip, help, entry.width && `${entry.width}×${entry.height}`].filter(Boolean).join(' · ');
}

function entryStatus(job) {
  return `<span class="bar"><i style="width:${(job.progress * 100).toFixed(0)}%"></i></span><span>${escapeHtml(job.stage)}</span>`
    + `<button type="button" data-stop="${job.id}" title="${job.pasted ? 'Stop reading the pasted picture' : 'Stop and put the prompt back into the input'}">stop</button>`;
}

function renderProgress(job) {
  for(const status of document.querySelectorAll(`[data-progress="${job.id}"]`)) status.innerHTML = entryStatus(job);
  for(const bar of document.querySelectorAll(`[data-bar="${job.id}"]`)) bar.style.width = `${(job.progress * 100).toFixed(0)}%`;
  renderQueue();
}

let serverQueue = null;
let busySeen = '';
let draggedJob = null;

function renderQueue() {
  if(draggedJob) return;
  const entries = serverQueue ?? [];
  const outside = models.find((model) => model.external);
  el('queue').hidden = !entries.length && !outside;
  let place = 0;
  drawList('queue', `<h3>Queue · ${entries.length}</h3>`
    + (outside ? `<div class="queue-row external" title="A terminal or another program outside llocal is using ${escapeHtml(outside.name)}; llocal's jobs wait until it is done"><span class="queue-place">⚡</span><span class="queue-text"><b>${escapeHtml(outside.name)}</b> · busy from outside llocal${entries.length ? ', the queue waits' : ''}</span></div>` : '')
    + entries.map((entry) => {
    const running = entry.state === 'running';
    const stage = entry.stage ?? jobs.find((job) => job.id === entry.jobId)?.stage ?? (entry.kind === 'chat' ? 'answering' : 'running');
    return `
    <div class="queue-row ${running ? 'running' : ''} ${entry.private ? 'private' : ''} ${entry.group ? 'subtask' : ''}" data-queue="${entry.jobId}" data-session="${entry.session ?? ''}" draggable="${!running}" title="${entry.private ? 'A job of another window\'s private session' : 'Open the session at this prompt'}">
      <span class="queue-place">${running ? '▶' : ++place}</span>
      <span class="queue-text" title="${escapeHtml(entry.text)}"><b>${escapeHtml(modelName(entry.model))}</b> · ${escapeHtml(jobKind(entry))}${entry.text ? `: ${escapeHtml(entry.text)}` : ''}</span>
      <span>${!running ? '<button type="button" data-move="-1" title="Earlier">▲</button><button type="button" data-move="1" title="Later">▼</button>' : ''}
        <button type="button" data-stop="${entry.jobId}">stop</button></span>
      ${running ? `<span class="queue-stage">${escapeHtml(stage)}</span>` : ''}
    </div>`;
  }).join(''));
}

async function reorderQueue(waitingIds) {
  serverQueue = await postJson('/api/queue', { order: waitingIds });
  renderQueue();
}

function waitingInQueue() {
  return [...el('queue').querySelectorAll('.queue-row:not(.running)')].map((row) => row.dataset.queue);
}

el('queue').addEventListener('click', (event) => {
  if(event.target.closest('[data-stop]')) {
    stopJob(event.target.closest('[data-stop]').dataset.stop);
    return;
  }
  const move = event.target.closest('[data-move]');
  if(!move) {
    const row = event.target.closest('[data-queue]');
    if(row?.dataset.session) openChatAt(row.dataset.session, row.dataset.queue);
    return;
  }
  const waiting = waitingInQueue();
  const from = waiting.indexOf(move.closest('[data-queue]').dataset.queue);
  const to = from + Number(move.dataset.move);
  if(to < 0 || to >= waiting.length) return;
  [waiting[from], waiting[to]] = [waiting[to], waiting[from]];
  reorderQueue(waiting);
});

el('queue').addEventListener('dragstart', (event) => {
  draggedJob = event.target.closest('[data-queue]')?.dataset.queue ?? null;
});

el('queue').addEventListener('dragover', (event) => {
  const row = event.target.closest('.queue-row:not(.running)');
  if(!draggedJob || !row) return;
  event.preventDefault();
  for(const other of el('queue').querySelectorAll('.drop-target')) other.classList.remove('drop-target');
  row.classList.add('drop-target');
});

el('queue').addEventListener('drop', (event) => {
  const row = event.target.closest('.queue-row:not(.running)');
  if(!draggedJob || !row) return;
  event.preventDefault();
  const dragged = draggedJob;
  draggedJob = null;
  if(row.dataset.queue === dragged) {
    renderQueue();
    return;
  }
  const waiting = waitingInQueue().filter((id) => id !== dragged);
  waiting.splice(waiting.indexOf(row.dataset.queue), 0, dragged);
  reorderQueue(waiting);
});

el('queue').addEventListener('dragend', () => {
  draggedJob = null;
  renderQueue();
});

function jobKind(job) {
  return job.kind === 'agent' ? (job.group ? 'subtask' : 'agent session') : job.kind === 'backup' ? 'back up' : job.kind === 'chat' ? 'message' : job.kind === 'assistant' ? 'llocal assistant' : job.kind === 'load' ? 'load the model' : job.kind === 'download' ? 'download' : job.kind === 'condense' ? 'condense' : job.kind === 'compact' ? 'compact the chat' : job.kind === 'bench' ? 'benchmark' : job.pasted ? 'added picture' : job.references?.length ? 'combine' : { mp4: 'video', gif: 'GIF', story: 'story' }[job.output] ?? (job.edit ? 'change' : 'picture');
}

let pageStateRestored = false;

function savePageState() {
  if(!pageStateRestored) return;
  localStorage.setItem('llocal-state', document.body.classList.contains('private') ? '' : JSON.stringify({ chatId, activeId, focus, focusIgnored, references }));
}

async function restorePageState() {
  const state = JSON.parse(localStorage.getItem('llocal-state') || '{}');
  await Promise.all([loadPictures(), loadChats(), refresh()]);
  const reopening = state.chatId && (state.chatId === ASSISTANT_CHAT || chatSummaries.some((summary) => summary.id === state.chatId));
  const loaded = models.find((model) => model.status !== 'stopped' && ['text', 'coding'].includes(model.kind));
  if(!reopening && loaded) selectModel(loaded.id);
  else if(state.activeId) selectModel(state.activeId);
  if(!activeId && defaults.chat) selectModel(defaults.chat);
  if(state.chatId && (state.chatId === ASSISTANT_CHAT || chatSummaries.some((summary) => summary.id === state.chatId))) {
    chatId = state.chatId;
    await reloadChat();
    focus = pictureByName(state.focus) ? state.focus : null;
    focusIgnored = state.focusIgnored;
    references = state.references.filter(pictureByName);
  }
  pageStateRestored = true;
  renderPictureState();
}

async function loadPictures() {
  pictures = await getJson('/api/pictures');
  pictureIndex = new Map(pictures.map((picture) => [picture.name, picture]));
  if(focus && !pictureByName(focus)) focus = null;
  references = references.filter(pictureByName);
  renderSession();
}

function pathTo(name) {
  const picture = pictureByName(name);
  return picture ? [...pathTo(picture.editedFrom), picture] : [];
}

function renderFocus() {
  const picture = pictureByName(focus);
  const drawn = !picture && galleryItems().find((item) => item.key === focus);
  if(drawn) {
    el('focus').hidden = false;
    el('focus').innerHTML = `<button type="button" class="focus-close" data-close-focus title="Close">×</button>
      <figure><img src="${drawn.src}" alt=""><figcaption>${escapeHtml(drawn.job.text)} · drawn, saved when every picture of this prompt is done</figcaption></figure>`;
    return;
  }
  const drawing = !picture && runningPictureJobs().filter((job) => job.previews && job.id !== closedDrawing).at(-1);
  el('focus').hidden = !picture && !drawing;
  if(drawing) {
    el('focus').innerHTML = `<button type="button" class="focus-close" data-close-focus title="Close">×</button><figure><div class="preview-grid">${drawing.previews.map((preview) => `<img src="${preview}" alt="">`).join('')}</div>
      <figcaption>${escapeHtml(drawing.text)} · ${drawing.previews.length < drawing.count ? `${drawing.previews.length} of ${drawing.count} done` : 'all drawn, saving'}</figcaption></figure>`;
    return;
  }
  if(!picture) {
    el('focus').innerHTML = '';
    return;
  }
  const place = references.indexOf(picture.name);
  el('focus').innerHTML = `<button type="button" class="focus-close" data-close-focus title="Close">×</button>
    <figure>${mediaTag(picture)}<figcaption>
      <div class="focus-actions">
        ${isStill(picture.name) ? `<button type="button" data-ref-focus class="${place >= 0 ? 'pressed' : ''}" title="Use it as a reference picture, together with others">${place >= 0 ? `Ref ${place + 1} ✓` : 'Ref'}</button>` : ''}
        <button type="button" data-prompt title="Put this picture's prompt into the input">Prompt</button>
        ${pathTo(picture.name).length > 1 ? '<button type="button" data-condense title="The text model merges every change that led here into one prompt; it arrives as an answer with Use as prompt">Condense</button>' : ''}
        <button type="button" data-delete-picture>Delete</button>
      </div>
      <div>${picture.width}×${picture.height}${picture.seconds ? ` · ${madeIn(picture)}` : ''}${picture.summary ? ` · ${escapeHtml(picture.summary)}` : ''}</div>
      <details><summary>Your words</summary><pre>${escapeHtml(picture.request)}</pre></details>
      <details><summary>Picture prompt</summary><pre>${escapeHtml(picture.caption)}</pre></details>
      ${picture.writerDeclined ? '<div class="note">The text model returned no usable picture prompt, so it was drawn from your words as they are.</div>' : ''}
    </figcaption></figure>`;
}

function renderStrip() {
  const items = galleryItems();
  const loading = runningPictureJobs().filter((job) => (job.previews?.length ?? 0) < (job.count || 1));
  el('strip').hidden = !items.length && !loading.length;
  el('strip').innerHTML = items.map((item) => item.picture ? stripThumb(item.picture)
    : `<div class="thumb drawn ${item.key === focus ? 'focused' : ''}" data-name="${encodeURIComponent(item.key)}" title="${escapeHtml(item.job.text)}: drawn, saved when all are done"><img src="${item.src}" alt=""></div>`).join('')
    + loading.map((job) => `<div class="thumb pending" data-job="${job.id}" title="${escapeHtml(job.text)}"><div class="placeholder"></div>
      <span class="bar"><i data-bar="${job.id}" style="width:${(job.progress * 100).toFixed(0)}%"></i></span></div>`).join('');
}

function stripThumb(picture) {
  const place = references.indexOf(picture.name);
  const refButton = references.length && isStill(picture.name) ? `<button type="button" class="ref-toggle ${place >= 0 ? 'on' : ''}" data-ref="${encodeURIComponent(picture.name)}"
    title="${place >= 0 ? `Used as picture ${place + 1}; tap to remove` : 'Add as a reference picture'}">${place >= 0 ? place + 1 : 'ref'}</button>` : '';
  return `<div class="thumb ${picture.name === focus ? 'focused' : ''} ${selection().includes(picture.name) ? 'selected' : ''}" data-name="${encodeURIComponent(picture.name)}" title="${escapeHtml(pictureLabel(picture))}">${mediaTag(picture, 'loading="lazy"')}${refButton}</div>`;
}

function renderSelection() {
  const chosen = selection();
  el('selectionBar').hidden = !chosen.length;
  el('selectionBar').innerHTML = chosen.map((name, index) => {
    const picture = pictureByName(name);
    return `<span class="chip" title="${escapeHtml(pictureLabel(picture))}">${mediaTag(picture)}${references.length ? `<b>${index + 1}</b>` : ''}<span>${escapeHtml(pictureLabel(picture))}</span>
      <button type="button" data-unselect="${encodeURIComponent(name)}" title="${references.length ? 'Remove this reference' : 'Leave this picture out of the next message'}">×</button></span>`;
  }).join('');
}

function toggleReference(name) {
  if(!isStill(name)) return;
  references = references.includes(name) ? references.filter((reference) => reference !== name) : [...references, name];
  renderPictureState();
}

function setFocus(name) {
  closeDrawers();
  focus = name;
  focusIgnored = false;
  const picture = pictureByName(name);
  if(isStill(name)) el('shape').value = 'keep';
  renderPictureState();
  el('chatScroll').scrollTop = 0;
  if(picture && !touchScreen.matches) el('input').focus();
}

function renderTime(seconds) {
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, '0')} s`;
}

function showSettings(picture) {
  const preset = `${picture.width}x${picture.height}`;
  const isPreset = [...el('shape').options].some((option) => option.value === preset);
  el('shape').value = isPreset ? preset : 'custom';
  el('customWidth').value = picture.width;
  el('customHeight').value = picture.height;
  el('promptHelp').value = picture.promptHelp;
  el('changeStrength').value = String(picture.changeStrength ?? 0.85);
  if(picture.pictureModel) el('pictureModel').value = picture.pictureModel;
  if(isAdjustable(picture.pictureModel)) {
    SAMPLING_FIELDS.forEach((id) => { if(picture[id]) adjustedSampling[picture.pictureModel][id] = String(picture[id]); });
    showSampling(picture.pictureModel);
  }
  if(picture.pictureModel === 'moss' && typeof picture.cache === 'boolean') el('stepCache').checked = picture.cache;
  if(picture.seed !== undefined) {
    el('fixedSeed').checked = picture.seed !== null;
    if(picture.seed !== null) el('seed').value = String(picture.seed);
  }
  if(picture.clipSeconds) {
    el('clipSeconds').value = picture.clipSeconds;
    el('clipFps').value = String(picture.fps);
  }
}

function isStill(name) {
  return pictureByName(name)?.format === 'png';
}

function mediaTag(picture, attributes = '') {
  return picture.format === 'mp4'
    ? `<video src="${pictureUrl(picture.name)}" muted loop autoplay playsinline ${attributes}></video>`
    : `<img src="${pictureUrl(picture.name)}" alt="" ${attributes}>`;
}

async function deletePicture(name) {
  if(!confirm('Delete this picture from disk?')) return false;
  const items = galleryItems().filter((item) => item.picture);
  const index = items.findIndex((item) => item.key === name);
  const neighbour = items[index + 1] ?? items[index - 1];
  await post('/api/pictures/delete', { names: [name] });
  await loadPictures();
  await loadChats();
  setFocus(neighbour?.key ?? null);
  return neighbour?.key ?? null;
}

async function deleteFullscreenPicture() {
  if(!pictureByName(fullscreenItem)) return;
  const next = await deletePicture(fullscreenItem);
  if(next) showFullscreen(next);
  else if(next === null) closeFullscreen();
}

let fullscreenItem = null;

function showFullscreen(key) {
  const opening = el('fullscreen').hidden;
  const items = galleryItems();
  const item = items.find((candidate) => candidate.key === key);
  fullscreenItem = key;
  const video = item.picture?.format === 'mp4';
  el('fullscreen').querySelector('img').hidden = video;
  el('fullscreen').querySelector('video').hidden = !video;
  el('fullscreen').querySelector(video ? 'video' : 'img').src = item.src;
  zoomTo(1, 0, 0);
  el('fullscreenLabel').textContent = fullscreenLabel(item, items);
  el('fullscreen').hidden = false;
  if(opening && window.pywebview) post('/api/fullscreen', { on: true });
  if(opening && !window.pywebview && !document.fullscreenElement) el('fullscreen').requestFullscreen?.().catch(() => {});
  // Note: an extra history entry lets the phone's back gesture close the full view instead of leaving llocal.
  if(opening && !window.pywebview) window.history.pushState({ fullscreen: true }, '');
}

function fullscreenLabel(item, items) {
  const what = item.picture ? `${pictureLabel(item.picture)}${item.picture.seconds ? ` · ${madeIn(item.picture)}` : ''}`
    : `${item.job.text}: drawn, saved when every picture of this prompt is done`;
  return `${what}${items.length > 1 ? ` · ${items.indexOf(item) + 1} of ${items.length} (← →)` : ''}`;
}

function steppedItem(from, key, items) {
  const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[key];
  return step ? items[items.findIndex((item) => item.key === from) + step] : undefined;
}

window.addEventListener('popstate', () => closeFullscreen(true));

let slideshowTimer = null;
el('slideshowSpeed').value = localStorage.getItem('llocal-slideshow-seconds') ?? '3';
el('slideshowSeconds').textContent = `${el('slideshowSpeed').value} s`;

function playSlideshow(on) {
  clearInterval(slideshowTimer);
  slideshowTimer = on ? setInterval(nextSlide, Number(el('slideshowSpeed').value) * 1000) : null;
  el('slideshowPlay').textContent = on ? '⏸' : '▶';
}

function nextSlide() {
  const items = galleryItems();
  const next = steppedItem(fullscreenItem, 'ArrowRight', items) ?? items[0];
  setFocus(next.key);
  showFullscreen(next.key);
}

el('slideshowPlay').addEventListener('click', () => playSlideshow(!slideshowTimer));
el('slideshowSpeed').addEventListener('input', () => {
  el('slideshowSeconds').textContent = `${el('slideshowSpeed').value} s`;
  localStorage.setItem('llocal-slideshow-seconds', el('slideshowSpeed').value);
  if(slideshowTimer) playSlideshow(true);
});

function closeFullscreen(fromBack = false) {
  if(el('fullscreen').hidden) return;
  playSlideshow(false);
  if(!fromBack && !window.pywebview && window.history.state?.fullscreen) window.history.back();
  el('fullscreen').hidden = true;
  el('fullscreen').querySelector('video').removeAttribute('src');
  if(window.pywebview) post('/api/fullscreen', { on: false });
  if(document.fullscreenElement) document.exitFullscreen();
}

el('fullscreen').querySelector('.fullscreen-close').addEventListener('click', () => closeFullscreen());
document.addEventListener('keydown', (event) => {
  const reload = event.key === 'F5' || (event.ctrlKey && event.key.toLowerCase() === 'r');
  if(!reload) return;
  event.preventDefault();
  location.reload();
});
document.addEventListener('keydown', (event) => {
  if(el('fullscreen').hidden || event.target.matches('input[type="range"]')) return;
  event.preventDefault();
  if(event.key === 'Escape') closeFullscreen();
  if(event.key === 'Delete') deleteFullscreenPicture();
  if(event.key === ' ') playSlideshow(!slideshowTimer);
  stepFullscreen(event.key);
});

document.addEventListener('keydown', (event) => {
  if(event.key !== 'Delete' || !el('fullscreen').hidden || !el('terminalPanel').hidden || !pictureByName(focus)) return;
  if(event.target.matches('select') || (event.target.matches('input, textarea') && event.target.value)) return;
  event.preventDefault();
  deletePicture(focus);
});

document.addEventListener('keydown', (event) => {
  if(!['ArrowLeft', 'ArrowRight'].includes(event.key) || !el('fullscreen').hidden || !el('terminalPanel').hidden || !focus) return;
  const typing = event.target.matches('select') || (event.target.matches('input, textarea') && event.target.value);
  const next = !typing && steppedItem(focus, event.key, galleryItems());
  if(!next) return;
  event.preventDefault();
  setFocus(next.key);
});

function stepFullscreen(key) {
  const next = steppedItem(fullscreenItem, key, galleryItems());
  if(!next) return;
  setFocus(next.key);
  showFullscreen(next.key);
}

let focusSwipeStart = null;

el('focus').addEventListener('touchstart', (event) => {
  const touch = event.touches[0];
  focusSwipeStart = event.touches.length === 1 && event.target.closest('figure') ? { x: touch.clientX, y: touch.clientY } : null;
}, { passive: true });

el('focus').addEventListener('touchend', (event) => {
  if(!focusSwipeStart) return;
  const touch = event.changedTouches[0];
  const dx = touch.clientX - focusSwipeStart.x;
  const dy = touch.clientY - focusSwipeStart.y;
  focusSwipeStart = null;
  if(Math.abs(dx) < 40 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
  const next = steppedItem(focus, dx < 0 ? 'ArrowRight' : 'ArrowLeft', galleryItems());
  if(next) setFocus(next.key);
});

let closedDrawing = null;

el('focus').addEventListener('click', (event) => {
  const picture = pictureByName(focus);
  if(event.target.closest('[data-close-focus]')) closeFocus();
  else if(event.target.closest('[data-ref-focus]')) toggleReference(focus);
  else if(event.target.closest('[data-prompt]')) usePrompt(picture);
  else if(event.target.closest('[data-condense]')) condensePath(event.target.closest('[data-condense]'));
  else if(event.target.closest('[data-delete-picture]')) deletePicture(focus);
  else if(picture && event.pointerType === 'touch' && ['IMG', 'VIDEO'].includes(event.target.tagName)) showFullscreen(focus);
});

function closeFocus() {
  closedDrawing = runningPictureJobs().filter((job) => job.previews).at(-1)?.id ?? closedDrawing;
  setFocus(null);
}

el('focus').addEventListener('dblclick', (event) => {
  if(focus && ['IMG', 'VIDEO'].includes(event.target.tagName)) showFullscreen(focus);
  else if(event.target.closest('.preview-grid img')) showFullscreen(event.target.getAttribute('src'));
});

el('strip').addEventListener('click', (event) => {
  const ref = event.target.closest('[data-ref]');
  if(ref) {
    toggleReference(decodeURIComponent(ref.dataset.ref));
    return;
  }
  if(event.target.closest('.thumb.pending')) {
    closedDrawing = null;
    setFocus(null);
    return;
  }
  const thumb = event.target.closest('.thumb[data-name]');
  if(!thumb) return;
  const name = decodeURIComponent(thumb.dataset.name);
  // Note: focusing redraws the strip, so the browser's dblclick never arrives; a second click on the focused picture opens the full view instead.
  if(name !== focus) setFocus(name);
  else if(event.pointerType === 'touch' || event.detail === 2) showFullscreen(name);
});

el('log').addEventListener('click', async (event) => {
  const link = event.target.closest('a[href]');
  if(link && !document.body.classList.contains('remote')) {
    event.preventDefault();
    post('/api/open-url', { url: link.href });
    return;
  }
  const stop = event.target.closest('[data-stop]');
  const open = event.target.closest('[data-chat]');
  if(stop) {
    stopJob(stop.dataset.stop);
    return;
  }
  if(open) {
    openChat(open.dataset.chat);
    return;
  }
  const pick = event.target.closest('[data-pick]');
  if(pick) setFocus(decodeURIComponent(pick.dataset.pick));
});

el('selectionBar').addEventListener('click', (event) => {
  const button = event.target.closest('[data-unselect]');
  if(!button) return;
  const name = decodeURIComponent(button.dataset.unselect);
  if(references.length) references = references.filter((reference) => reference !== name);
  else focusIgnored = true;
  renderPictureState();
});

let zoom = { scale: 1, x: 0, y: 0 };
let swipeStart = null;
let pinch = null;
let lastTap = 0;

function zoomTo(scale, x, y) {
  const limitedScale = Math.min(6, Math.max(1, scale));
  const maxX = (limitedScale - 1) * innerWidth / 2;
  const maxY = (limitedScale - 1) * innerHeight / 2;
  zoom = { scale: limitedScale, x: Math.min(maxX, Math.max(-maxX, x)), y: Math.min(maxY, Math.max(-maxY, y)) };
  for(const media of el('fullscreen').querySelectorAll('img, video')) media.style.transform = `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
}

function zoomAround(scale, clientX, clientY) {
  const fromCenterX = clientX - innerWidth / 2;
  const fromCenterY = clientY - innerHeight / 2;
  const ratio = Math.min(6, Math.max(1, scale)) / zoom.scale;
  zoomTo(scale, fromCenterX - ratio * (fromCenterX - zoom.x), fromCenterY - ratio * (fromCenterY - zoom.y));
}

el('fullscreen').addEventListener('wheel', (event) => {
  event.preventDefault();
  zoomAround(zoom.scale * (event.deltaY < 0 ? 1.25 : 0.8), event.clientX, event.clientY);
}, { passive: false });

el('fullscreen').addEventListener('touchstart', (event) => {
  if(event.target.closest('.slideshow')) {
    [pinch, swipeStart] = [null, null];
    return;
  }
  const [first, second] = event.touches;
  pinch = second ? { distance: Math.hypot(second.clientX - first.clientX, second.clientY - first.clientY), scale: zoom.scale } : null;
  swipeStart = second ? null : { x: first.clientX, y: first.clientY, zoomX: zoom.x, zoomY: zoom.y };
});

el('fullscreen').addEventListener('touchmove', (event) => {
  const [first, second] = event.touches;
  if(pinch && second) {
    const distance = Math.hypot(second.clientX - first.clientX, second.clientY - first.clientY);
    zoomAround(pinch.scale * distance / pinch.distance, (first.clientX + second.clientX) / 2, (first.clientY + second.clientY) / 2);
  } else if(swipeStart && zoom.scale > 1) {
    zoomTo(zoom.scale, swipeStart.zoomX + first.clientX - swipeStart.x, swipeStart.zoomY + first.clientY - swipeStart.y);
  }
});

el('fullscreen').addEventListener('touchend', (event) => {
  if(!swipeStart || event.touches.length) return;
  const touch = event.changedTouches[0];
  const dx = touch.clientX - swipeStart.x;
  const dy = touch.clientY - swipeStart.y;
  const moved = Math.max(Math.abs(dx), Math.abs(dy)) >= 40;
  swipeStart = null;
  if(!moved && Math.hypot(dx, dy) < 10) {
    const doubleTap = Date.now() - lastTap < 300;
    lastTap = doubleTap ? 0 : Date.now();
    if(doubleTap && zoom.scale > 1) zoomTo(1, 0, 0);
    else if(doubleTap) zoomAround(2.5, touch.clientX, touch.clientY);
  } else if(moved && zoom.scale === 1) {
    stepFullscreen(Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 'ArrowRight' : 'ArrowLeft') : (dy < 0 ? 'ArrowDown' : 'ArrowUp'));
  }
});

el('shape').addEventListener('change', renderInput);
el('promptHelp').addEventListener('change', renderInput);
el('pictureModel').addEventListener('change', renderInput);
el('input').addEventListener('input', () => {
  saveDraft();
  if(el('output').value === 'story') renderInput();
  renderSuggestions();
});

const COMMANDS = [['/compact', 'notes on the session so far'], ['/clear', 'delete this session'], ['/model', 'pick a model: /model <name>'],
                  ['/private', 'start or end the private session'], ['/update', 'update everything llocal runs on'], ['/help', 'what you can type']];

function setInput(text) {
  el('input').value = text;
  renderSuggestions();
}

function renderSuggestions() {
  const text = el('input').value;
  const commands = /^\/\S*$/.test(text) ? COMMANDS.filter(([command]) => command.startsWith(text) && command !== text) : [];
  el('commandMenu').hidden = !commands.length;
  el('commandMenu').innerHTML = commands.map(([command, what]) => `<div class="command" data-command="${command}"><b>${command}</b><span class="note">${what}</span></div>`).join('');
  const rest = completionFromHistory(text) || (typedRest.text === text ? typedRest.rest : '');
  el('ghost').innerHTML = rest ? `${escapeHtml(text)}<span class="suggestion">${escapeHtml(rest)}</span>` : '';
  if(!rest) askForRest(text);
  renderFollowUps();
}

function askForRest(text) {
  clearTimeout(continueTimer);
  const atEnd = el('input').selectionStart === text.length;
  if(!defaults.autocomplete || text.trim().length < 3 || text.startsWith('/') || !atEnd || typedRest.text === text) return;
  continueTimer = setTimeout(async () => {
    const { continuation } = await postJson('/api/autocomplete/continue', { text });
    typedRest = { text, rest: continuation ?? '' };
    if(el('input').value === text) renderSuggestions();
  }, CONTINUE_DELAY);
}

async function loadVoice() {
  voice = await getJson('/api/voice');
  el('talk').hidden = !voice.hear || !navigator.mediaDevices?.getUserMedia;
  if(voice.speak && chat.length) renderLog();
}

el('talk').addEventListener('click', () => (recording ? stopTalking() : startTalking()));

async function startTalking() {
  stopSpeaking();
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const context = new AudioContext();
  const processor = context.createScriptProcessor(4096, 1, 1);
  const chunks = [];
  processor.onaudioprocess = (event) => chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
  context.createMediaStreamSource(stream).connect(processor);
  processor.connect(context.destination);
  recording = { stream, context, processor, chunks };
  el('talk').classList.add('listening');
}

async function stopTalking() {
  const { stream, context, processor, chunks } = recording;
  recording = null;
  processor.disconnect();
  stream.getTracks().forEach((track) => track.stop());
  await context.close();
  el('talk').classList.replace('listening', 'hearing');
  const heard = await postJson('/api/voice/hear', { audio: wavBase64(chunks, context.sampleRate) });
  el('talk').classList.remove('hearing');
  if(!heard.text) {
    showSwitchNote(heard.error ? `Could not hear it: ${heard.error}` : 'Nothing was heard; speak after the button turns red.', {});
    return;
  }
  setInput(heard.text);
  answerAloud = !pictureMode();
  el('form').requestSubmit();
}

function wavBase64(chunks, rate) {
  const samples = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const view = new DataView(new ArrayBuffer(44 + samples * 2));
  const write = (offset, text) => [...text].forEach((character, index) => view.setUint8(offset + index, character.charCodeAt(0)));
  write(0, 'RIFF');
  view.setUint32(4, 36 + samples * 2, true);
  write(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, 'data');
  view.setUint32(40, samples * 2, true);
  let offset = 44;
  for(const chunk of chunks) {
    for(const sample of chunk) {
      view.setInt16(offset, Math.max(-1, Math.min(1, sample)) * 0x7fff, true);
      offset += 2;
    }
  }
  const bytes = new Uint8Array(view.buffer);
  let binary = '';
  for(let index = 0; index < bytes.length; index += 0x8000) binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
  return btoa(binary);
}

async function speakText(text) {
  stopSpeaking();
  const response = await post('/api/voice/speak', { text });
  if(!response.ok) return;
  speaking = new Audio(URL.createObjectURL(await response.blob()));
  speaking.addEventListener('ended', () => { speaking = null; });
  await speaking.play();
}

function stopSpeaking() {
  speaking?.pause();
  speaking = null;
}

el('log').addEventListener('click', (event) => {
  const button = event.target.closest('[data-read-aloud]');
  if(!button) return;
  if(speaking) stopSpeaking();
  else speakText(chat[Number(button.dataset.readAloud)].content);
});

async function suggestFollowUps(session, prompt, answer) {
  followUps = { session, items: [] };
  if(!defaults.autocomplete || !answer) return;
  const { suggestions } = await postJson('/api/autocomplete/follow-ups', { prompt, answer });
  if(followUps.session === session) followUps.items = suggestions ?? [];
  renderFollowUps();
}

function renderFollowUps() {
  const shown = followUps.session === chatId && !terminal && !el('input').value && followUps.items.length > 0;
  el('followUps').hidden = !shown;
  el('followUps').innerHTML = shown ? followUps.items.map((item) => `<button type="button" class="follow-up">${escapeHtml(item)}</button>`).join('') : '';
}

el('followUps').addEventListener('click', (event) => {
  const chip = event.target.closest('.follow-up');
  if(!chip) return;
  setInput(chip.textContent);
  el('input').focus();
  renderSuggestions();
});

function completionFromHistory(text) {
  const atEnd = el('input').selectionStart === text.length;
  const earlier = text.length >= 3 && atEnd && !text.startsWith('/') ? history[pictureMode() ? 'picture' : 'chat'].findLast((entry) => entry.startsWith(text) && entry !== text) : null;
  return earlier ? earlier.slice(text.length) : '';
}

function acceptSuggestion() {
  const command = el('commandMenu').hidden ? null : el('commandMenu').querySelector('[data-command]')?.dataset.command;
  const rest = el('ghost').querySelector('.suggestion')?.textContent;
  setInput(command ?? el('input').value + (rest ?? ''));
  return Boolean(command || rest);
}

el('commandMenu').addEventListener('mousedown', (event) => {
  const item = event.target.closest('[data-command]');
  if(!item) return;
  event.preventDefault();
  setInput(item.dataset.command);
});
document.addEventListener('visibilitychange', saveDraft);

function saveDraft() {
  localStorage.setItem('llocal-draft', document.body.classList.contains('private') ? '' : el('input').value);
}
el('output').addEventListener('change', () => {
  el('clipSeconds').value = { mp4: 5, gif: 2 }[el('output').value] ?? el('clipSeconds').value;
  renderInput();
});

function runCommand(text) {
  const [command, ...rest] = text.split(/\s+/);
  const words = rest.join(' ');
  if(command === '/compact') compactChat().catch((error) => addMessage('model', `Error: ${error.message}`));
  else if(command === '/clear') chatId ? clearChat(chatId) : addMessage('model', 'Nothing to clear yet.');
  else if(command === '/private') setPrivate(!document.body.classList.contains('private'));
  else if(command === '/update') updateEverything();
  else if(command === '/model') {
    const wanted = words.toLowerCase();
    const model = wanted && (models.find((candidate) => candidate.id.toLowerCase() === wanted) ?? models.find((candidate) => candidate.name.toLowerCase().includes(wanted)));
    if(model) pickModel(model.id);
    else addMessage('model', `No model matches "${words}". Models: ${models.map((candidate) => candidate.name).join(', ')}.`);
  }
  else if(command === '/help') addMessage('model', 'Commands: /compact (notes on the session so far), /clear (delete this session), /model <name> (pick a model), /private (start or end the private session), /update (update everything llocal runs on), /help. Ask the llocal assistant for anything else.');
  else return false;
  return true;
}

function clockTime(time) {
  const moment = new Date(time);
  const clock = moment.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  return moment.toDateString() === new Date().toDateString() ? clock : `${moment.toLocaleDateString([], { day: 'numeric', month: 'short' })} ${clock}`;
}

function formatted(text) {
  const kept = [];
  const keep = (html) => `\uE000${kept.push(html) - 1}\uE001`;
  const inline = (line) => escapeHtml(line)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (match, label, url) => keep(`<a href="${url}" target="_blank" rel="noopener">${label}</a>`))
    .replace(/https?:\/\/[^\s<>"'`\uE000]+/g, (match) => keep(linkified(match.replace(/&amp;/g, '&'))))
    .replace(/\*\*([^*\n]+?)\*\*|__([^_\n]+?)__/g, (match, stars, lines) => `<strong>${stars ?? lines}</strong>`)
    .replace(/(^|[^*\w])\*([^*\s][^*\n]*?)\*(?![*\w])/g, '$1<em>$2</em>')
    .replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
  const cells = (row) => row.trim().replace(/^\||\|$/g, '').split('|').map((cell) => inline(cell.trim()));
  const source = String(text ?? '')
    .replace(/```([^\n]*)\n([\s\S]*?)(?:```|$)/g, (match, language, code) => keep(language.trim() === 'prompt' && imageModel()
      ? `<div class="prompt-block"><pre class="md-code"><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre><button type="button" data-use-prompt title="Put it into the input for a new picture with the picture model">Use as prompt</button></div>`
      : `<pre class="md-code"><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`))
    .replace(/`([^`\n]+)`/g, (match, code) => keep(`<code>${escapeHtml(code)}</code>`));
  const lines = source.split('\n');
  const output = [];
  for(let index = 0; index < lines.length; index++) {
    const line = lines[index];
    if(/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[index + 1] ?? '')) {
      const rows = [line];
      index += 2;
      while(index < lines.length && /^\s*\|.*\|\s*$/.test(lines[index])) rows.push(lines[index++]);
      index--;
      output.push(keep(`<table class="md-table"><tr>${cells(rows[0]).map((cell) => `<th>${cell}</th>`).join('')}</tr>`
        + rows.slice(1).map((row) => `<tr>${cells(row).map((cell) => `<td>${cell}</td>`).join('')}</tr>`).join('') + '</table>'));
      continue;
    }
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    const quote = line.match(/^>\s?(.*)$/);
    const bullet = line.match(/^(\s*)[-*+]\s+(.*)$/);
    if(heading) output.push(`<strong class="md-heading">${inline(heading[1])}</strong>`);
    else if(/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) output.push(keep('<hr>'));
    else if(quote) output.push(`<span class="md-quote">${inline(quote[1])}</span>`);
    else if(bullet) output.push(`${bullet[1]}• ${inline(bullet[2])}`);
    else output.push(inline(line));
  }
  const restore = (html) => html.replace(/\uE000(\d+)\uE001/g, (match, number) => restore(kept[Number(number)]));
  return restore(output.join('\n')).replace(/(<\/pre>|<\/table>|<hr>)\n/g, '$1');
}

function linkified(text) {
  return escapeHtml(text).replace(/https?:\/\/[^\s<>"'`]+/g, (match) => {
    const trailing = match.match(/[.,;:!?)\]]+$/)?.[0] ?? '';
    const url = match.slice(0, match.length - trailing.length);
    return `<a href="${url}" target="_blank" rel="noopener">${url}</a>${trailing}`;
  });
}

function escapeHtml(text) {
  const node = document.createElement('div');
  node.textContent = text ?? '';
  return node.innerHTML;
}

el('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const text = el('input').value.trim();
  if(!text || el('send').disabled) return;
  setInput('');
  saveDraft();
  if(text.startsWith('/') && runCommand(text)) return;
  rememberPrompt(pictureMode() ? 'picture' : 'chat', text);
  if(pictureMode()) {
    sendPicture(text);
    return;
  }
  sendChat(text).catch((error) => addMessage('model', `Error: ${error.message}`));
});

el('input').addEventListener('keydown', (event) => {
  if(!el('fullscreen').hidden) return;
  if(event.key === 'Tab' && !event.shiftKey && acceptSuggestion()) {
    event.preventDefault();
    return;
  }
  if(event.key === 'Escape' && !el('commandMenu').hidden) {
    el('commandMenu').hidden = true;
    return;
  }
  if(event.key === 'Enter' && !event.shiftKey && !touchScreen.matches) { event.preventDefault(); el('form').requestSubmit(); }
  const singleLine = !el('input').value.includes('\n');
  if(event.key === 'ArrowUp' && singleLine) { event.preventDefault(); browseHistory(-1); }
  if(event.key === 'ArrowDown' && singleLine) { event.preventDefault(); browseHistory(1); }
  if(event.key === 'Escape' && pictureMode()) stopNewestVisibleJob();
});

function terminalNote(entry) {
  if(entry.ended) return 'ended';
  if(entry.waiting) return 'waiting for the graphics card';
  const minutes = Math.floor((entry.agentSeconds ?? 0) / 60);
  const agent = { 'your turn': '<b class="your-turn">your turn</b>', answering: 'answering',
    refused: `<b class="looping">the model refused: ${escapeHtml(entry.agentError ?? '')}</b>`,
    tool: entry.agentFeature ? `waiting for llocal: ${escapeHtml(entry.agentFeature)}` : minutes ? `running a tool for ${minutes} min, maybe asking you` : 'running a tool' }[entry.agentState];
  const looping = entry.agentLooping ? '<b class="looping">repeats itself</b>' : '';
  const stuck = (entry.agentState === 'tool' && minutes && !entry.agentFeature) || entry.agentLooping
    ? `<button type="button" class="interrupt" data-interrupt="${entry.id}" title="Stop what the agent is doing now, as Esc in its terminal does; the session stays open. Look at its screen first: if it asks for your permission, Esc answers no">Interrupt</button>` : '';
  return ([entry.holding ? 'holds the graphics card' : '', agent, looping].filter(Boolean).join(' · ') || 'running') + stuck;
}

function stopNewestVisibleJob() {
  const job = jobs.filter((candidate) => candidate.state === 'running' && candidate.session === chatId).at(-1);
  if(job) stopJob(job.id);
}

async function runAssistantAction({ name, arguments: values }) {
  const model = modelById(values.model_id);
  switch(name) {
    case 'open_chat':
      if(chatSummaryById(values.chat_id)) await openChat(values.chat_id);
      break;
    case 'new_chat':
      if(!model) break;
      newChat();
      selectModel(model.id);
      if(values.prompt) setInput(values.prompt);
      break;
    case 'pick_model':
      if(model) pickModel(model.id);
      break;
    case 'open_panel':
      if(values.panel === 'phone') openPhone();
      else openSettings();
      break;

    case 'set_picture_options': {
      selectModel(imageModel().id);
      const output = { picture: 'png', video: 'mp4', gif: 'gif', story: 'story' }[values.output];
      if(output) {
        el('output').value = output;
        el('output').dispatchEvent(new Event('change'));
      }
      if(values.shape) el('shape').value = { square: '1024x1024', landscape: '1344x768', portrait: '768x1344' }[values.shape];
      if(values.prompt_help) el('promptHelp').value = values.prompt_help;
      if(values.picture_model) el('pictureModel').value = values.picture_model;
      renderInput();
      if([...el('count').options].some((option) => option.value === String(values.count))) el('count').value = String(values.count);
      break;
    }
    case 'start_private_session':
      if(confirm('The llocal assistant wants to start a private session: nothing is saved until you end it. Start it?')) await setPrivate(true);
      break;
    case 'update_everything':
      await updateEverything();
      break;
  }
}

const SIZE_VARIABLES = [...document.querySelectorAll('.resizer')].map((handle) => handle.dataset.size);

function setSize(variable, value) {
  document.documentElement.style.setProperty(variable, value);
}

function saveSizes() {
  const sizes = Object.fromEntries(SIZE_VARIABLES.map((variable) => [variable, document.documentElement.style.getPropertyValue(variable)]).filter(([, value]) => value));
  localStorage.setItem('llocal-sizes', JSON.stringify(sizes));
}

for(const [variable, value] of Object.entries(JSON.parse(localStorage.getItem('llocal-sizes') ?? '{}'))) setSize(variable, value);

for(const handle of document.querySelectorAll('.resizer')) {
  const { size, axis } = handle.dataset;
  const [direction, min, max] = [handle.dataset.direction, handle.dataset.min, handle.dataset.max].map(Number);
  handle.addEventListener('pointerdown', (event) => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    const position = (pointerEvent) => axis === 'x' ? pointerEvent.clientX : pointerEvent.clientY;
    const start = position(event);
    const panel = { '--aside-width': document.querySelector('aside'), '--gallery-width': el('chatList'), '--console-height': el('console'),
      '--focus-height': el('focus').querySelector('figure > img, figure > video') }[size];
    const startSize = axis === 'x' ? panel.offsetWidth : panel.offsetHeight;
    const room = axis === 'x' ? document.querySelector('main').offsetWidth - 420 : el('log').offsetHeight - 60;
    const largest = Math.min(max, startSize + Math.max(room, 0));
    const draggingClass = axis === 'x' ? 'dragging-columns' : 'dragging-rows';
    handle.classList.add('dragging');
    document.body.classList.add(draggingClass);
    const move = (moveEvent) => setSize(size, `${Math.min(largest, Math.max(min, startSize + (position(moveEvent) - start) * direction))}px`);
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', () => {
      handle.removeEventListener('pointermove', move);
      handle.classList.remove('dragging');
      document.body.classList.remove(draggingClass);
      saveSizes();
    }, { once: true });
  });
  handle.addEventListener('dblclick', () => {
    document.documentElement.style.removeProperty(size);
    saveSizes();
  });
}

document.body.classList.toggle('chats-collapsed', localStorage.getItem('llocal-chats-collapsed') === 'true');
document.body.classList.toggle('aside-collapsed', localStorage.getItem('llocal-aside-collapsed') === 'true');
el('input').value = localStorage.getItem('llocal-draft') ?? '';
restorePageState();
markRemote();
loadHistory();
loadAgents();
loadTerminals();
loadVoice();
restorePictureOptions();
loadTheme();
renderStatusBar();
setInterval(renderStatusBar, 5000);
setInterval(refresh, 2000);
setInterval(refreshConsole, 1000);
postJson('/api/booted', {});
