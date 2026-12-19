const get = (selector) => document.querySelector(selector);
const kinds = { opening: 'Opening count', invoice: 'Purchase invoice', sale: 'Sales record', return: 'Supplier return', gstr2b: 'GSTR-2B register' };
const reportBody = get('#report-body');
const evidenceBody = get('#evidence-body');
const sourceDialog = get('#source-dialog');
const state = { files: [], overrides: {}, salvage: {}, gstr2b: null, report: null, sku: null, section: 'stock', busy: false, dirty: false, caseId: null, saved: null, caseComments: [] };
let sequence = 0;
let defaultCatalog = '';
let openedSource = null;
let previewUrl = null;
let pendingVerifiedBundle = null;
let savedCasesCache = [];
let storedScansCache = [];
let historyArchiveCache = { summary: null, records: [] };
let llmRouterStatus = null;
let activeView = 'all';
let cameraScanTarget = 'claim';

const PREFS_STORAGE_KEY = 'stockproof_prefs_v1';
const DEFAULT_PREFS = {
  autoSaveScan: true,
  allowLlm: true,
  autoReconcile: false,
  defaultView: 'all',
  tableDensity: 'comfortable',
  showSubbar: true,
};
let prefs = { ...DEFAULT_PREFS };

const VALID_VIEWS = new Set(['all', 'claim', 'vault', 'ledger', 'scans', 'history', 'privacy', 'audit']);

function loadPrefs() {
  try {
    const raw = window.localStorage ? window.localStorage.getItem(PREFS_STORAGE_KEY) : null;
    if (!raw) return { ...DEFAULT_PREFS };
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return { ...DEFAULT_PREFS };
    return {
      autoSaveScan: typeof parsed.autoSaveScan === 'boolean' ? parsed.autoSaveScan : DEFAULT_PREFS.autoSaveScan,
      allowLlm: typeof parsed.allowLlm === 'boolean' ? parsed.allowLlm : DEFAULT_PREFS.allowLlm,
      autoReconcile: typeof parsed.autoReconcile === 'boolean' ? parsed.autoReconcile : DEFAULT_PREFS.autoReconcile,
      defaultView: VALID_VIEWS.has(parsed.defaultView) ? parsed.defaultView : DEFAULT_PREFS.defaultView,
      tableDensity: parsed.tableDensity === 'compact' ? 'compact' : 'comfortable',
      showSubbar: typeof parsed.showSubbar === 'boolean' ? parsed.showSubbar : DEFAULT_PREFS.showSubbar,
    };
  } catch {
    return { ...DEFAULT_PREFS };
  }
}

function savePrefs() {
  try {
    if (window.localStorage) {
      window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs));
    }
  } catch {
    // Ignore storage quota or private mode restrictions.
  }
}

function syncPrefsControls() {
  const inlineAuto = get('#auto-save-scan');
  if (inlineAuto) inlineAuto.checked = prefs.autoSaveScan;
  const optAuto = get('#opt-auto-save');
  if (optAuto) optAuto.checked = prefs.autoSaveScan;
  const optLlm = get('#opt-allow-llm');
  if (optLlm) optLlm.checked = prefs.allowLlm;
  const optRec = get('#opt-auto-reconcile');
  if (optRec) optRec.checked = prefs.autoReconcile;
  const optView = get('#opt-default-view');
  if (optView) optView.value = prefs.defaultView;
  const optDensity = get('#opt-table-density');
  if (optDensity) optDensity.value = prefs.tableDensity;
  const optSubbar = get('#opt-show-subbar');
  if (optSubbar) optSubbar.checked = prefs.showSubbar;
  document.body.classList.toggle('density-compact', prefs.tableDensity === 'compact');
  document.body.classList.toggle('hide-subbar', !prefs.showSubbar);
}

const VIEW_LABELS = {
  all: 'Overview',
  claim: 'Claim pack',
  vault: 'Saved vault',
  ledger: 'Stock ledger',
  scans: 'Scans and AI',
  history: 'History and RAG',
  privacy: 'Privacy and DPDP',
  audit: 'Audit trail',
};

function updateSubbarMeta() {
  const meta = get('#subbar-meta');
  if (!meta) return;
  const title = (get('#case-title')?.value || get('#case-label')?.textContent || 'Draft case').trim();
  const histCount = historyArchiveCache?.summary?.total_documents ?? historyArchiveCache?.records?.length ?? 0;
  const parts = [
    `Case: ${title}`,
    `${state.files.length}/50 files`,
    `${savedCasesCache.length} saved`,
    `${storedScansCache.length} scans`,
    `${histCount} archived`,
  ];
  meta.textContent = parts.join(' | ');
}

function syncMenuSectionCards() {
  for (const card of document.querySelectorAll('#menu-section-grid [data-menu-view]')) {
    const isAct = card.dataset.menuView === activeView;
    card.classList.toggle('is-active', isAct);
    if (isAct) card.setAttribute('aria-current', 'page');
    else card.removeAttribute('aria-current');
  }
}

function setActiveView(viewName, options = {}) {
  const next = VALID_VIEWS.has(viewName) ? viewName : 'all';
  activeView = next;
  document.body.dataset.activeView = next;
  const opProgress = get('#op-progress');
  if (opProgress) opProgress.style.display = (next === 'all' || next === 'claim') ? '' : 'none';
  for (const btn of document.querySelectorAll('.nav-tab[data-view], .m-nav-btn[data-view]')) {
    const isMatch = btn.dataset.view === next;
    btn.classList.toggle('active', isMatch);
    if (isMatch) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  }
  syncMenuSectionCards();
  const crumb = get('#subbar-view-label');
  if (crumb) crumb.textContent = `Section: ${VIEW_LABELS[next] || 'Overview'}`;
  updateSubbarMeta();
  if (next === 'scans') {
    refreshAiAndScans();
  } else if (next === 'history') {
    if (typeof refreshHistoryArchive === 'function') refreshHistoryArchive();
  } else if (next === 'privacy') {
    refreshPrivacyCenter();
  } else if (next === 'vault') {
    refreshCases();
    refreshTrash();
  } else if (next === 'ledger' && typeof window.renderDashboard === 'function') {
    window.renderDashboard();
  } else if (next === 'audit') {
    refreshAuditTrail();
  } else if (next === 'all') {
    refreshHomeDashboard();
  }
  if (options.scrollTarget) {
    get(options.scrollTarget)?.scrollIntoView({ behavior: 'auto', block: 'start' });
  } else if (options.scroll !== false) {
    window.scrollTo(0, 0);
  }
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, fn, className) {
  const node = el('button', text, className);
  node.type = 'button';
  node.addEventListener('click', fn);
  return node;
}

function showNotice(text, error = false) {
  const node = get('#notice');
  node.textContent = text;
  node.classList.toggle('error', error);
  node.hidden = !text;
}

const opProgress = (() => {
  let timerId = null;
  let trickleId = null;
  let startedAt = 0;
  let currentPct = 0;
  let currentSteps = [];

  function reportNative(percent, stage, stateName) {
    try {
      if (window.StockProofAndroid && typeof window.StockProofAndroid.reportProgress === 'function') {
        window.StockProofAndroid.reportProgress(Math.max(0, Math.min(100, Math.round(percent))), String(stage || ''), String(stateName || 'running'));
      }
    } catch {
      // Native bridge unavailable in desktop browser.
    }
  }

  function stopTimers() {
    if (timerId) {
      clearInterval(timerId);
      timerId = null;
    }
    if (trickleId) {
      clearInterval(trickleId);
      trickleId = null;
    }
  }

  function renderSteps() {
    const list = get('#op-steps');
    if (!list) return;
    list.replaceChildren();
    const tags = { wait: '[WAIT]', run: '[RUN]', ok: '[OK]', warn: '[WARN]', fail: '[FAIL]' };
    for (const s of currentSteps) {
      const li = el('li', undefined, `op-step step-${s.status || 'wait'}`);
      li.append(el('span', tags[s.status] || '[WAIT]', 'op-step-tag'), el('span', s.text));
      list.append(li);
    }
  }

  function setBar(percent, stage, stateName) {
    currentPct = Math.max(0, Math.min(100, Math.round(percent)));
    const box = get('#op-progress');
    const fill = get('#op-bar-fill');
    const track = box?.querySelector('.op-bar-track');
    const pctEl = get('#op-percent');
    const stageEl = get('#op-stage');
    const pill = get('#op-state-pill');
    if (box) {
      box.hidden = false;
      box.classList.remove('state-running', 'state-ok', 'state-warn', 'state-error');
      box.classList.add(`state-${stateName}`);
    }
    if (fill) fill.style.width = `${currentPct}%`;
    if (track) track.setAttribute('aria-valuenow', String(currentPct));
    if (pctEl) pctEl.textContent = `${currentPct}%`;
    if (stage !== undefined && stageEl) stageEl.textContent = stage;
    if (pill) {
      const labels = { running: 'Running', ok: 'Done', warn: 'Completed with warnings', error: 'Failed' };
      pill.textContent = labels[stateName] || 'Running';
      pill.className = `pill ${stateName === 'ok' ? 'reconciled' : stateName === 'warn' ? 'provisional' : stateName === 'error' ? 'held' : ''}`;
    }
    reportNative(currentPct, stage || '', stateName);
  }

  function setActions(actions = []) {
    const wrap = get('#op-actions');
    if (!wrap) return;
    wrap.replaceChildren();
    if (!actions.length) {
      wrap.hidden = true;
      return;
    }
    for (const item of actions) {
      wrap.append(button(item.label, item.onClick, item.className || 'secondary'));
    }
    wrap.hidden = false;
  }

  function notify(title, detail = '', level = 'info', durationMs = null) {
    const stack = get('#toast-stack');
    if (!stack) return;
    const toast = el('div', undefined, `toast toast-${level}`);
    toast.setAttribute('role', level === 'error' ? 'alert' : 'status');
    const body = el('div', undefined, 'toast-body');
    body.append(el('strong', title));
    if (detail) body.append(el('span', detail));
    const closeBtn = button('Close', () => toast.remove(), 'toast-close');
    closeBtn.setAttribute('aria-label', 'Dismiss notification');
    toast.append(body, closeBtn);
    stack.append(toast);
    while (stack.children.length > 4) stack.firstElementChild?.remove();
    const timeout = durationMs ?? (level === 'error' ? 12000 : level === 'warn' ? 9000 : 6000);
    if (timeout > 0) setTimeout(() => toast.remove(), timeout);
  }

  function start(title, steps = [], initialStage = 'Starting...') {
    stopTimers();
    startedAt = Date.now();
    currentSteps = steps.map((item) => (typeof item === 'string' ? { id: item, text: item, status: 'wait' } : { status: 'wait', ...item }));
    const titleEl = get('#op-title');
    if (titleEl) titleEl.textContent = title;
    const timerEl = get('#op-timer');
    if (timerEl) timerEl.textContent = '0.0s';
    setActions([]);
    renderSteps();
    setBar(6, initialStage, 'running');
    timerId = setInterval(() => {
      const elapsed = ((Date.now() - startedAt) / 1000).toFixed(1);
      const t = get('#op-timer');
      if (t) t.textContent = `${elapsed}s`;
    }, 250);
  }

  function trickle(maxPct, messages = []) {
    if (trickleId) clearInterval(trickleId);
    let tick = 0;
    trickleId = setInterval(() => {
      tick += 1;
      if (currentPct < maxPct) {
        const remaining = maxPct - currentPct;
        const stepSize = Math.max(1, Math.round(remaining * 0.14));
        currentPct = Math.min(maxPct, currentPct + stepSize);
      }
      const msg = messages.length ? messages[Math.min(messages.length - 1, Math.floor(tick / 6))] : undefined;
      setBar(currentPct, msg, 'running');
    }, 550);
  }

  function stopTrickle() {
    if (trickleId) {
      clearInterval(trickleId);
      trickleId = null;
    }
  }

  function step(id, status, text, percent, stage) {
    const found = currentSteps.find((item) => item.id === id);
    if (found) {
      found.status = status;
      if (text !== undefined) found.text = text;
    } else {
      currentSteps.push({ id, status, text: text || id });
    }
    renderSteps();
    if (percent !== undefined || stage !== undefined) {
      setBar(percent ?? currentPct, stage, 'running');
    }
  }

  function finish(stateName, stage, toastTitle, toastDetail, actions = []) {
    stopTimers();
    const elapsed = ((Date.now() - startedAt) / 1000).toFixed(1);
    const t = get('#op-timer');
    if (t) t.textContent = `${elapsed}s`;
    setBar(stateName === 'error' ? Math.max(currentPct, 15) : 100, stage, stateName);
    setActions(actions);
    if (toastTitle) {
      notify(toastTitle, toastDetail || stage, stateName === 'ok' ? 'ok' : stateName === 'warn' ? 'warn' : 'error');
    }
    if (stateName === 'ok') setTimeout(hide, 4000);
  }

  function hide() {
    stopTimers();
    const box = get('#op-progress');
    if (box) box.hidden = true;
    reportNative(0, 'Ready', 'idle');
  }

  get('#op-dismiss')?.addEventListener('click', hide);

  return { start, trickle, stopTrickle, step, finish, notify, hide };
})();

window.StockProofProgress = opProgress;

function busy(flag) {
  state.busy = flag;
  get('#case-controls').disabled = flag;
  get('#load-demo').disabled = flag;
  get('#new-case').disabled = flag;
  get('#run').textContent = flag ? 'Reading and reconciling...' : 'Reconcile stock';
  updateEvidenceActions();
}

function updateEvidenceActions() {
  const disabled = state.busy || !state.report || state.dirty;
  for (const node of document.querySelectorAll('#ai-explain-report-btn, #download, #export-csv, #export-lines-csv, #print-packet, #save-case, #export-menu-btn, .source-open, .match-action, .review-form button')) {
    node.disabled = disabled;
  }
  if (state.dirty || !state.report) {
    const rb = get('#ai-report-brief');
    if (rb) rb.hidden = true;
  }
  renderSeal();
}

function renderSeal() {
  const line = get('#seal-line');
  const seal = state.saved;
  line.hidden = !seal || state.dirty || !state.report;
  line.textContent = seal ? `Version ${seal.version} sealed ${seal.sealed_at} / seal ${seal.seal.slice(0, 16)}` : '';
}

function requestPayload() {
  return { files: state.files.map(({ name, kind, content }) => ({ name, kind, content })),
    start: get('#start').value, end: get('#end').value, catalog: get('#catalog').value,
    coverage_attested: get('#coverage').checked, overrides: state.overrides, salvage: state.salvage,
    gstr2b: state.gstr2b };
}

function renderGstr2bStatus() {
  const status = get('#gstr2b-status');
  const clearBtn = get('#clear-gstr2b');
  if (!status || !clearBtn) return;
  if (state.gstr2b) {
    status.textContent = `Attached: ${state.gstr2b.name}`;
    clearBtn.hidden = false;
  } else {
    status.textContent = 'No GSTR-2B register attached.';
    clearBtn.hidden = true;
  }
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Could not reach StockProof server. Verify the local server is running and connected.');
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(`Server returned an unreadable response (HTTP ${response.status}).`);
  }
  if (!response.ok) throw new Error(data.error || `The request failed (HTTP ${response.status}). Retry in a moment.`);
  return data;
}

function changed(clearOverrides = true) {
  if (clearOverrides) {
    state.overrides = {};
    state.salvage = {};
  }
  state.saved = null;
  state.dirty = true;
  updateEvidenceActions();
  if (state.report) showNotice('Inputs changed. Reconcile again to refresh the evidence report.');
  for (const form of document.querySelectorAll('.review-form')) form.hidden = true;
}

function readFile(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Could not read the selected document.'));
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.readAsDataURL(blob);
  });
}

function fileKind(name) {
  if (/return|debit note|credit note/i.test(name)) return 'return';
  if (/sale|pos|register/i.test(name)) return 'sale';
  if (/open|snapshot|count/i.test(name)) return 'opening';
  return 'invoice';
}

function renderFiles() {
  const list = get('#files');
  list.replaceChildren();
  get('#file-count').textContent = `${state.files.length} ${state.files.length === 1 ? 'file' : 'files'}`;
  for (const [index, file] of state.files.entries()) {
    const row = el('li', undefined, 'file');
    const name = el('div', undefined, 'file-name');
    const title = file.url ? el('a', file.name) : el('strong', file.name);
    if (file.url) { title.href = file.url; title.download = file.name; }
    name.append(title);
    const status = state.report?.documents[index];
    const flags = { read: 'Read', partial: 'Check lines', held: 'Held', duplicate: 'Duplicate' };
    if (status && !state.dirty) name.append(el('span', flags[status.status], `pill ${status.status}`));
    const controls = el('div', undefined, 'file-controls');
    const select = el('select');
    select.setAttribute('aria-label', `Document type for ${file.name}`);
    for (const [value, label] of Object.entries(kinds)) {
      const option = el('option', label);
      option.value = value;
      option.selected = file.kind === value;
      select.append(option);
    }
    select.addEventListener('change', () => {
      file.kind = select.value;
      file.detectMethod = null;
      file.detectDetail = '';
      changed();
      renderFiles();
    });
    const remove = button('Remove', () => {
      state.files = state.files.filter((entry) => entry.id !== file.id);
      changed();
      renderFiles();
    }, 'text-button');
    remove.setAttribute('aria-label', `Remove ${file.name}`);
    controls.append(select, remove);
    row.append(name, controls);
    if (file.detectMethod === 'content' && file.detectDetail) {
      const dateNote = file.detectedDate ? ` (date ${file.detectedDate})` : '';
      row.append(el('p', `Type detected from content: ${file.detectDetail}${dateNote}`, 'small'));
    } else if (file.detectedDate) {
      row.append(el('p', `Date detected from content: ${file.detectedDate}`, 'small'));
    }
    if (status && !state.dirty && status.einvoice && typeof einvoiceLabel === 'function') {
      const note = el('p', einvoiceLabel(status.einvoice), 'small einvoice-status');
      note.dataset.status = status.einvoice.status;
      row.append(note);
    }
    list.append(row);
  }
  updateSubbarMeta();
}

function dataTable(labels, rows, label) {
  const wrap = el('div', undefined, 'table-scroll');
  wrap.tabIndex = 0;
  wrap.setAttribute('role', 'region');
  wrap.setAttribute('aria-label', label);
  const table = el('table');
  table.setAttribute('aria-label', label);
  const header = table.createTHead().insertRow();
  for (const label of labels) {
    const th = el('th', label);
    th.scope = 'col';
    header.append(th);
  }
  const body = table.createTBody();
  for (const { cells, selected } of rows) {
    const row = body.insertRow();
    if (selected) row.className = 'selected';
    for (const value of cells) row.insertCell().append(value);
  }
  wrap.append(table);
  return wrap;
}

function sourceInfo(source) {
  const parts = [source.file, source.document_id, source.page ? `p. ${source.page}, line ${source.line}` : '', source.method];
  return parts.filter(Boolean).join(' / ');
}

function signed(value) {
  return value > 0 ? `+${value}` : String(value);
}

function stockEquation(item) {
  if (item.balance === null) return `${item.purchases} - ${item.sales} - ${item.returns} = ${item.net}`;
  return `${item.opening} + ${item.purchases} - ${item.sales} - ${item.returns} = ${item.balance}`;
}

function matchDetails(entry) {
  const details = [entry.match];
  if (entry.ai_suggestion && entry.review_note) {
    details.push(`Original AI suggestion: ${entry.ai_suggestion.sku} (${entry.ai_suggestion.similarity.toFixed(2)})`);
  } else if (entry.similarity !== null && entry.match === 'AI catalog match') {
    details.push(`Similarity ${entry.similarity.toFixed(2)}`);
  }
  if (entry.source.confidence != null) details.push(`OCR score ${entry.source.confidence.toFixed(2)}`);
  if (entry.review_note) details.push(`Review reason: ${entry.review_note}`);
  return details.join(' / ');
}

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const anchor = el('a');
  anchor.href = url;
  anchor.download = name;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function showSource(source) {
  if (state.dirty || state.busy || sourceDialog.open) return;
  const index = state.report.documents.findIndex((doc) => doc.hash === source.document_hash && doc.name === source.file);
  const file = state.files[index];
  if (!file) {
    showNotice('This original is unavailable in the current case.');
    return;
  }
  const extension = file.name.toLowerCase().split('.').pop();
  const images = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg' };
  const bytes = Uint8Array.from(atob(file.content), (char) => char.charCodeAt(0));
  openedSource = { name: file.name, blob: new Blob([bytes], { type: images[extension] || 'application/octet-stream' }) };
  get('#source-reference').textContent = sourceInfo(source);
  const content = get('#source-dialog-body');
  content.replaceChildren();
  if (source.text) content.append(el('pre', source.text));
  if (images[extension]) {
    const wrap = el('div', undefined, 'source-preview-wrap');
    const frame = el('div', undefined, 'source-preview-frame');
    const img = el('img');
    img.alt = `Original image from ${file.name}`;
    previewUrl = URL.createObjectURL(openedSource.blob);
    img.src = previewUrl;
    const attachBox = () => {
      if (!Array.isArray(source.bounds) || source.bounds.length !== 4) return;
      const [x1, y1, x2, y2] = source.bounds;
      const dims = Array.isArray(source.image_size) && source.image_size.length === 2
        ? source.image_size
        : [img.naturalWidth, img.naturalHeight];
      const [w, h] = dims;
      if (!w || !h || x2 <= x1 || y2 <= y1) return;
      const box = el('div', undefined, `ocr-highlight-box${source.confidence != null && source.confidence < 0.84 ? ' low' : ''}`);
      box.style.left = `${(x1 / w) * 100}%`;
      box.style.top = `${(y1 / h) * 100}%`;
      box.style.width = `${((x2 - x1) / w) * 100}%`;
      box.style.height = `${((y2 - y1) / h) * 100}%`;
      box.setAttribute('aria-label', `Highlighted OCR line bounds ${x1}, ${y1}, ${x2}, ${y2}`);
      frame.append(box);
    };
    img.addEventListener('load', attachBox);
    img.addEventListener('error', () => wrap.replaceWith(el('p', 'Image preview unavailable. The original file can still be downloaded.')));
    frame.append(img);
    wrap.append(frame);
    content.append(wrap);
    if (Array.isArray(source.bounds) && source.bounds.length === 4) {
      const scorePart = source.confidence != null ? ` / OCR score ${source.confidence.toFixed(2)}` : '';
      const sizePart = Array.isArray(source.image_size) && source.image_size.length === 2
        ? ` on ${source.image_size[0]}x${source.image_size[1]} px` : '';
      content.append(el('p', `Highlighted OCR region: [${source.bounds.join(', ')}]${sizePart}${scorePart}`, 'ocr-highlight-caption'));
    }
  } else if (!source.text) {
    content.append(el('p', 'No source line was extracted. Download the original file to inspect it.'));
  }
  content.append(el('p', `SHA-256: ${source.document_hash}`, 'small'));
  if (source.reader) content.append(el('p', `Reader trace: ${source.reader}`, 'small reader-trace'));
  sourceDialog.showModal();
}

function sourceButton(source) {
  if (!source?.document_hash) return '';
  return button('Inspect source', () => showSource(source), 'text-button source-open');
}

sourceDialog.addEventListener('close', () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  openedSource = null;
  get('#source-dialog-body').replaceChildren();
});

get('#source-download').addEventListener('click', () => {
  if (openedSource) saveBlob(openedSource.blob, openedSource.name);
});

function stockTable(rows) {
  if (!rows.length) return el('p', 'No supported product movements for these dates.', 'empty');
  return dataTable(['Product', 'Opening', 'Purchased', 'Sold', 'Returned', 'Supported balance'], rows.map((sku) => {
    const pick = button(sku.name, () => {
      state.sku = sku.sku;
      renderReport();
      [...reportBody.querySelectorAll('button.stock-choice')].find((candidate) => candidate.dataset.sku === sku.sku)?.focus();
    }, 'stock-choice');
    pick.dataset.sku = sku.sku;
    pick.setAttribute('aria-pressed', state.sku === sku.sku);
    const total = sku.balance === null ? `${sku.net} ${sku.base_unit} net` : `${sku.balance} ${sku.base_unit}${sku.balance === 1 ? '' : 's'}`;
    return { cells: [pick, sku.opening === null ? 'Missing' : String(sku.opening), String(sku.purchases),
      String(sku.sales), String(sku.returns), el('strong', total, 'total')], selected: state.sku === sku.sku };
  }), 'Stock by product');
}

async function applyMatch(id, decision) {
  if (state.busy || state.dirty) return;
  const oldDecision = state.overrides[id];
  if (decision) state.overrides[id] = decision;
  else delete state.overrides[id];
  if (await run(decision?.sku)) {
    get('#report-title').focus();
    showNotice(decision ? 'Match reviewed. The stock report has been recalculated.' : 'Review undone. The stock report has been recalculated.');
  } else if (oldDecision) {
    state.overrides[id] = oldDecision;
  } else {
    delete state.overrides[id];
  }
}

function matchForm(item) {
  const form = el('form', undefined, 'review-form');
  const sku = el('select');
  sku.required = true;
  const empty = el('option', 'Select SKU');
  empty.value = '';
  sku.append(empty);
  const candidates = item.candidates || [];
  const products = [...state.report.catalog].sort((a, b) => Number(candidates.includes(b.sku)) - Number(candidates.includes(a.sku)));
  for (const product of products) {
    const option = el('option', `${product.name} (${product.sku})`);
    option.value = product.sku;
    option.selected = product.sku === item.sku;
    sku.append(option);
  }
  const reason = el('input');
  reason.required = true;
  reason.minLength = 4;
  reason.maxLength = 250;
  reason.placeholder = 'Why does this match?';
  reason.value = state.overrides[item.id]?.note || '';
  const submit = el('button', item.sku ? 'Apply review' : 'Confirm match', 'secondary');
  submit.type = 'submit';
  const skuLabel = el('label', 'Reviewed product');
  const reasonLabel = el('label', 'Review reason');
  skuLabel.append(sku);
  reasonLabel.append(reason);
  form.append(skuLabel, reasonLabel, submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    applyMatch(item.id, { sku: sku.value, note: reason.value.trim() });
  });
  return form;
}

function appendReviewActions(parent, item, allowEdit) {
  const actions = el('div', undefined, 'source-actions');
  if (item.source?.document_hash) actions.append(sourceButton(item.source));
  if (item.review_note) actions.append(button('Undo review', () => applyMatch(item.id, null), 'text-button match-action'));
  if (allowEdit) {
    let form;
    actions.append(button(item.review_note ? 'Edit reviewed match' : 'Review AI match', () => {
      if (!form) {
        form = matchForm(item);
        parent.append(form);
      } else {
        form.hidden = !form.hidden;
      }
      if (!form.hidden) form.querySelector('select').focus();
    }, 'text-button match-action'));
  }
  if (actions.childElementCount) parent.append(actions);
}

function rowSurveyorNotes(rowId) {
  if (!rowId || !state.caseComments.length) return [];
  return state.caseComments.filter((c) => c.row_id === rowId);
}

function reviewCard(item) {
  const card = el('article', undefined, 'review-card');
  card.append(el('h3', item.item || item.sku || item.source?.file || 'Case review'), el('p', item.reason));
  if (item.source) card.append(el('p', sourceInfo(item.source)));
  if (item.source?.text) card.append(el('blockquote', item.source.text));
  if (item.review_note) card.append(el('p', `Review reason: ${item.review_note}`));
  for (const note of rowSurveyorNotes(item.id)) {
    card.append(el('p', `Surveyor ${note.decision} (${note.reviewer}, v${note.version}): ${note.comment || 'No additional note.'}`, 'small'));
  }
  appendReviewActions(card, item, Boolean(item.review_note));
  if (item.resolution === 'confirm_sku' && !state.dirty) {
    const form = matchForm(item);
    const aiHintHost = el('div', undefined, 'small');
    aiHintHost.hidden = true;
    const aiLabel = window.StockProofI18n ? window.StockProofI18n.t('ai_suggest_btn', 'AI suggest SKU') : 'AI suggest SKU';
    const aiBtn = button(aiLabel, async () => {
      if (state.busy || state.dirty || !state.report?.catalog?.length) return;
      aiBtn.disabled = true;
      aiHintHost.hidden = false;
      aiHintHost.textContent = 'Asking AI Copilot to analyze item and catalog...';
      try {
        const lang = window.StockProofI18n ? window.StockProofI18n.getLanguage() : 'en-IN';
        const res = await api('/api/llm/assist', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mode: 'suggest_sku',
            language: lang,
            allow_llm: Boolean(prefs.allowLlm),
            review_item: item,
            catalog_products: state.report.catalog,
          }),
        });
        const sel = form.querySelector('select');
        const reasonInput = form.querySelector('input');
        if (res.recommended_sku && sel) {
          sel.value = res.recommended_sku;
          if (reasonInput && res.reason) reasonInput.value = res.reason;
          aiHintHost.textContent = `AI suggestion (${res.provider}:${res.model}): ${res.product_name} (${res.recommended_sku}) - ${res.reason}`;
          if (window.StockProofVoice) window.StockProofVoice.speak(`${res.product_name}. ${res.reason}`, lang);
        } else {
          aiHintHost.textContent = `AI abstained (${res.provider}:${res.model}): ${res.reason}`;
        }
      } catch (err) {
        aiHintHost.textContent = `AI suggestion unavailable: ${err.message}`;
      } finally {
        aiBtn.disabled = false;
      }
    }, 'text-button match-action');
    aiBtn.dataset.i18n = 'ai_suggest_btn';
    const bar = el('div', undefined, 'source-actions');
    bar.append(aiBtn);
    card.append(bar, aiHintHost, form);
  }
  return card;
}

function stats(report) {
  const summary = el('dl', undefined, 'stats');
  const status = report.status === 'reconciled' ? 'Reconciled' : 'Provisional';
  for (const [label, value] of [['Products', report.stock.length], ['Counted rows', report.counted_rows],
    ['Evidence status', el('span', status, `pill ${report.status}`)]]) {
    const card = el('div', undefined, 'stat');
    const detail = el('dd');
    detail.append(value instanceof Node ? value : String(value));
    card.append(el('dt', label), detail);
    summary.append(card);
  }
  return summary;
}

function renderReadinessChecklist(report) {
  const items = Array.isArray(report.checklist) ? report.checklist : [];
  if (!items.length) return null;
  const blockers = items.filter((item) => item.severity === 'blocker');
  const warnings = items.filter((item) => item.severity === 'warning');
  const isReady = blockers.length === 0;
  const box = el('div', undefined, `readiness-box${isReady ? ' ready' : ''}`);
  box.id = 'readiness-checklist';
  const head = el('div', undefined, 'readiness-head');
  head.append(
    el('strong', isReady
      ? (warnings.length ? `Surveyor readiness: Ready (${warnings.length} coverage check${warnings.length === 1 ? '' : 's'})` : 'Surveyor readiness: Ready')
      : `Surveyor readiness checklist (${blockers.length} action${blockers.length === 1 ? '' : 's'} remaining)`),
    el('span', isReady ? (warnings.length ? 'Check note' : 'Ready') : 'Action needed', `pill ${isReady ? 'reconciled' : 'held'}`)
  );
  box.append(head);
  const ul = el('ul', undefined, 'readiness-list');
  for (const item of items) {
    const li = el('li');
    li.append(document.createTextNode(item.title));
    if (item.detail) li.append(el('span', ` - ${item.detail}`));
    ul.append(li);
  }
  box.append(ul);
  return box;
}

function renderGstr2bSummary(report) {
  const g = report.gstr2b;
  if (!g) return null;
  const box = el('section', undefined, 'readiness-box');
  box.id = 'gstr2b-coverage';
  box.setAttribute('aria-label', 'GSTR-2B purchase coverage check');
  const head = el('div', undefined, 'readiness-head');
  head.append(
    el('strong', `GSTR-2B coverage check (${g.file})`),
    el('span',
      `${g.matched_count} matched / ${g.missing_from_uploads_count} not uploaded / ${g.missing_from_gstr2b_count} not in GSTR-2B`,
      `pill ${g.missing_from_uploads_count > 0 ? 'held' : 'reconciled'}`)
  );
  box.append(head);
  box.append(el('p', `${g.in_period_entries} GSTR-2B invoice(s) in period (${g.outside_period_entries} outside period). ${g.note}`, 'small'));

  if (g.missing_from_uploads.length) {
    box.append(el('p', 'In GSTR-2B for this period, not uploaded in this pack:', 'small'));
    box.append(dataTable(
      ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Invoice value', 'Note'],
      g.missing_from_uploads.map((row) => ({
        cells: [row.invoice_number, row.invoice_date, row.supplier_gstin || '-', row.supplier_name || '-',
          row.invoice_value !== null && row.invoice_value !== undefined ? String(row.invoice_value) : '-', row.reason],
      })),
      'GSTR-2B invoices missing from uploads'
    ));
  }
  if (g.matched.length) {
    box.append(el('p', 'Matched between GSTR-2B and uploaded purchase invoices:', 'small'));
    box.append(dataTable(
      ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Uploaded file'],
      g.matched.map((row) => ({
        cells: [row.invoice_number, row.invoice_date, row.supplier_gstin || '-', row.supplier_name || '-', row.uploaded_file],
      })),
      'Matched GSTR-2B invoices'
    ));
  }
  if (g.missing_from_gstr2b.length) {
    box.append(el('p', 'Uploaded purchase invoices not listed in GSTR-2B:', 'small'));
    box.append(dataTable(
      ['Uploaded file', 'Document ID', 'Issuer', 'Note'],
      g.missing_from_gstr2b.map((row) => ({
        cells: [row.uploaded_file, row.uploaded_document_id, row.uploaded_issuer, row.reason],
      })),
      'Uploaded invoices not in GSTR-2B'
    ));
  }
  return box;
}

function renderReport() {
  const report = state.report;
  if (!report) return;
  get('#report-date').textContent = `${report.start} to ${report.end}, inclusive`;
  const menu = el('div', undefined, 'selectors');
  for (const [tab, label] of [['stock', 'Stock balances'], ['review', `Needs review (${report.review.length})`],
    ['excluded', `Outside period (${report.excluded.length})`]]) {
    const toggle = button(label, () => {
      state.section = tab;
      renderReport();
      reportBody.querySelector(`[data-tab="${tab}"]`)?.focus();
    });
    toggle.dataset.tab = tab;
    toggle.setAttribute('aria-pressed', state.section === tab);
    menu.append(toggle);
  }
  const note = el('p', !report.coverage_attested ? 'Coverage has not been confirmed. Quantities reflect the supplied records.' :
    report.status === 'provisional' ? 'Review the flagged evidence before treating these quantities as complete.' :
    'Each balance is based on the counted sources for this period.', 'report-note');
  const list = el('div', undefined, 'issue-list');
  if (state.section === 'review') {
    list.append(...(report.review.length ? report.review.map(reviewCard) : [el('p', 'No unresolved issues in this report.', 'empty')]));
  } else if (state.section === 'excluded') {
    list.append(...(report.excluded.length ? report.excluded.map((row) => reviewCard({ ...row, reason: `${row.date}. ${row.reason}` })) :
      [el('p', 'No stock rows were outside the date range.', 'empty')]));
  } else {
    list.append(stockTable(report.stock));
  }
  const checklist = renderReadinessChecklist(report);
  const gstr2bBox = renderGstr2bSummary(report);
  reportBody.replaceChildren(...[stats(report), checklist, gstr2bBox, note, menu, list].filter(Boolean));
  renderEvidence();
  updateEvidenceActions();
}

async function applySalvage(skuCode, split) {
  const previous = structuredClone(state.salvage);
  if (split) state.salvage = { ...state.salvage, [skuCode]: split };
  else {
    const next = { ...state.salvage };
    delete next[skuCode];
    state.salvage = next;
  }
  if (!await run(skuCode)) state.salvage = previous;
}

function renderSalvageBox(sku) {
  if (sku.balance === null || sku.balance < 0) return null;
  const current = sku.salvage || null;
  const details = el('details', undefined, 'source');
  details.id = 'salvage-split';
  if (current) details.open = true;
  const summary = el('summary');
  summary.append(
    el('strong', 'Salvage and damage split'),
    el('span', current
      ? `Damaged ${current.damaged} / Salvageable ${current.salvageable} / Undamaged ${current.undamaged}`
      : `Not recorded (${sku.balance} ${sku.base_unit} to split)`)
  );
  details.append(summary);
  details.append(el('p', 'Split the supported closing balance into damaged, salvageable and undamaged quantities for surveyor review. Quantities only; does not determine payout.', 'small'));

  const form = el('form', undefined, 'review-form');
  const numInput = (labelText, value) => {
    const wrap = el('label', labelText);
    const input = el('input');
    input.type = 'number';
    input.min = '0';
    input.max = String(sku.balance);
    input.step = '1';
    input.required = true;
    input.value = String(value);
    wrap.append(input);
    return { wrap, input };
  };
  const dIn = numInput('Damaged', current ? current.damaged : 0);
  const sIn = numInput('Salvageable', current ? current.salvageable : 0);
  const uIn = numInput('Undamaged', current ? current.undamaged : sku.balance);
  const noteWrap = el('label', 'Condition note (optional)');
  const noteIn = el('input');
  noteIn.type = 'text';
  noteIn.maxLength = 200;
  noteIn.placeholder = 'e.g. Water-damaged lower shelf cartons';
  noteIn.value = current ? (current.note || '') : '';
  noteWrap.append(noteIn);

  const actions = el('div', undefined, 'source-actions');
  const submit = el('button', 'Apply split', 'secondary');
  submit.type = 'submit';
  submit.disabled = state.busy || state.dirty;
  actions.append(submit);
  if (current) {
    const clearBtn = button('Clear split', () => applySalvage(sku.sku, null), 'text-button match-action');
    clearBtn.disabled = state.busy || state.dirty;
    actions.append(clearBtn);
  }
  form.append(dIn.wrap, sIn.wrap, uIn.wrap, noteWrap, actions);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const damaged = Number(dIn.input.value);
    const salvageable = Number(sIn.input.value);
    const undamaged = Number(uIn.input.value);
    if (!Number.isInteger(damaged) || !Number.isInteger(salvageable) || !Number.isInteger(undamaged)
        || damaged < 0 || salvageable < 0 || undamaged < 0) {
      showNotice('Enter whole non-negative quantities for damaged, salvageable and undamaged stock.', true);
      return;
    }
    if (damaged + salvageable + undamaged !== sku.balance) {
      showNotice(`Split quantities (${damaged + salvageable + undamaged}) must add up to the supported balance (${sku.balance}).`, true);
      return;
    }
    applySalvage(sku.sku, { damaged, salvageable, undamaged, note: noteIn.value.trim() });
  });
  details.append(form);
  return details;
}

function renderEvidence() {
  const sku = state.report.stock.find((item) => item.sku === state.sku);
  if (!sku) {
    get('#evidence-caption').textContent = 'No supported product selected.';
    evidenceBody.replaceChildren(el('p', 'Resolve the source issues to show evidence.', 'empty'));
    return;
  }
  get('#evidence-caption').textContent = `${sku.name} / ${sku.sku}`;
  const equation = el('div', undefined, 'equation');
  const eqExplainHost = el('div', undefined, 'ai-inline-brief');
  eqExplainHost.id = 'ai-sku-brief';
  eqExplainHost.hidden = true;
  const aiSkuLabel = window.StockProofI18n ? window.StockProofI18n.t('ai_sku_btn', 'AI explain formula') : 'AI explain formula';
  const aiSkuBtn = button(aiSkuLabel, () => requestInlineAiBrief('explain_sku', eqExplainHost, { sku: sku.sku, autoSpeak: true }), 'text-button match-action');
  aiSkuBtn.dataset.i18n = 'ai_sku_btn';
  equation.append(
    el('strong', stockEquation(sku)),
    el('span', sku.balance === null ? `Net movement in ${sku.base_unit}s` : `Opening + purchase - sale - return (${sku.base_unit}s)`),
    aiSkuBtn
  );

  const sources = el('div', undefined, 'source-list');
  for (const [index, entry] of sku.evidence.entries()) {
    const details = el('details', undefined, 'source');
    const heading = el('summary');
    const rowNotes = rowSurveyorNotes(entry.id);
    const hasQuery = rowNotes.some((n) => n.decision === 'queried');
    const noteSuffix = rowNotes.length ? (hasQuery ? ' / Surveyor queried' : ' / Surveyor accepted') : '';
    heading.append(el('strong', `${kinds[entry.kind]} / ${entry.source.document_id}${noteSuffix}`),
      el('span', `${entry.quantity} ${entry.unit} x ${entry.factor} = ${signed(entry.contribution)}`));
    details.append(heading, el('p', sourceInfo(entry.source)), el('blockquote', entry.source.text));
    details.append(el('p', matchDetails(entry)));
    for (const note of rowNotes) {
      details.append(el('p', `Surveyor ${note.decision} (${note.reviewer}, v${note.version}): ${note.comment || 'No additional note.'}`));
    }
    appendReviewActions(details, entry, Boolean(entry.ai_suggestion || entry.review_note));
    details.dataset.index = String(index);
    sources.append(details);
  }
  const salvageBox = renderSalvageBox(sku);
  evidenceBody.replaceChildren(...[equation, eqExplainHost, salvageBox, sources].filter(Boolean));
}

async function run(preferredSku, opts = {}) {
  if (state.busy) return false;
  const managed = Boolean(opts && opts.managed);
  busy(true);
  showNotice('Reading documents and checking stock movements...');
  if (!managed) {
    opProgress.start(
      'Reconciling stock',
      [
        { id: 'extract', text: `Extract & verify ${state.files.length} document(s) (OCR / LLM / QR)` },
        { id: 'reconcile', text: 'Reconcile stock balances & AI catalog matching' },
      ],
      'Reading documents and running OCR / LLM extraction...'
    );
    opProgress.step('extract', 'run', undefined, 25);
    opProgress.trickle(82, [
      'Extracting structured lines from documents...',
      'Matching items to product catalog & checking pack factors...',
      'Checking duplicates, e-invoice QR & GSTR-2B coverage...',
    ]);
  }
  try {
    const data = await api('/api/reconcile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(requestPayload()) });
    state.report = data;
    state.saved = null;
    state.dirty = false;
    if (data.stock.some((item) => item.sku === preferredSku)) state.sku = preferredSku;
    if (!data.stock.some((item) => item.sku === state.sku)) state.sku = data.stock[0]?.sku ?? null;
    renderFiles();
    renderReport();
    showNotice('');
    if (!managed) {
      opProgress.stopTrickle();
      const reviewCount = (data.review || []).length;
      const docHeld = (data.documents || []).filter((d) => d.status === 'held' || d.status === 'partial').length;
      opProgress.step('extract', docHeld ? 'warn' : 'ok', `Processed ${data.documents.length} document(s)${docHeld ? ` (${docHeld} partial/held)` : ''}`, 70);
      opProgress.step(
        'reconcile',
        reviewCount ? 'warn' : 'ok',
        `Matched ${data.stock.length} SKU(s)${reviewCount ? `, ${reviewCount} item(s) need review` : ', no review issues'}`,
        100
      );
      if (reviewCount || docHeld) {
        opProgress.finish(
          'warn',
          `Reconciliation provisional: ${data.stock.length} SKU(s) computed, ${reviewCount} item(s) flagged for review.`,
          'Reconciled with review items',
          `${reviewCount} flagged item(s) need confirmation before treating quantities as final.`
        );
      } else {
        opProgress.finish(
          'ok',
          `Reconciliation complete: ${data.stock.length} SKU(s) supported across ${data.documents.length} document(s).`,
          'Reconciliation complete',
          `${data.stock.length} SKU(s) reconciled with 0 unresolved issues.`
        );
      }
    }
    return true;
  } catch (error) {
    showNotice(error.message, true);
    if (!managed) {
      opProgress.stopTrickle();
      opProgress.step('reconcile', 'fail', `Reconciliation failed: ${error.message}`);
      opProgress.finish(
        'error',
        `Reconciliation failed: ${error.message}`,
        'Reconciliation failed',
        error.message,
        [{ label: 'Retry reconcile', onClick: () => run(preferredSku) }]
      );
    }
    return false;
  } finally {
    busy(false);
  }
}

function useSaved(saved) {
  const { seal, ...report } = saved;
  state.report = report;
  state.saved = seal;
  state.caseId = seal.case_id;
  state.dirty = false;
}

async function saveCase(opts = {}) {
  if (state.busy || !state.report || state.dirty) return { ok: false, error: 'Case is not ready to save.' };
  const managed = Boolean(opts && opts.managed);
  const title = get('#case-title').value.trim();
  if (!title) {
    showNotice('Give the case a title before saving it.', true);
    opProgress.notify('Cannot save case', 'Enter a case title before saving to the SQLite vault.', 'error');
    get('#case-title').focus();
    return { ok: false, error: 'Missing case title.' };
  }
  busy(true);
  showNotice('Recalculating and sealing this version...');
  if (!managed) {
    opProgress.start(
      'Saving sealed version to Vault DB',
      [
        { id: 'seal', text: 'Recompute report & cryptographic SHA-256 seal' },
        { id: 'db', text: 'Commit sealed version and originals to SQLite Vault' },
      ],
      'Sealing report and writing to SQLite Vault...'
    );
    opProgress.step('seal', 'run', undefined, 35);
    opProgress.trickle(85, ['Writing immutable blobs and seal to SQLite Vault...']);
  }
  try {
    const body = JSON.stringify({ ...requestPayload(), title, case_id: state.caseId ?? undefined });
    const data = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    useSaved(data.saved);
    get('#case-label').textContent = title;
    renderFiles();
    renderReport();
    const noticeMsg = data.created
      ? `Version ${state.saved.version} sealed and saved.`
      : `No changes since version ${state.saved.version}. Nothing new was saved.`;
    const opMsg = data.created
      ? `Committed v${state.saved.version} to Vault DB (seal ${state.saved.seal.slice(0, 12)}).`
      : `Vault DB already at v${state.saved.version} (unchanged inputs).`;
    showNotice(noticeMsg);
    if (!managed) {
      opProgress.stopTrickle();
      opProgress.step('seal', 'ok', `Seal ${state.saved.seal.slice(0, 16)} verified`, 75);
      opProgress.step('db', 'ok', opMsg, 100);
      opProgress.finish('ok', opMsg, data.created ? `Saved v${state.saved.version}` : 'Already up to date', opMsg);
    }
    await refreshCases();
    try {
      const opened = await api(`/api/cases/${state.caseId}`);
      state.caseComments = opened.comments || [];
      renderHistory(opened.latest.seal.title, opened.history, opened.audit, opened.shares || [], opened.consents || [], state.caseComments);
    } catch {
      // Keep saved notice visible if history refresh fails.
    }
    return { ok: true, created: Boolean(data.created), version: state.saved.version, seal: state.saved.seal };
  } catch (error) {
    showNotice(`Could not save to Vault DB: ${error.message}`, true);
    if (!managed) {
      opProgress.stopTrickle();
      opProgress.step('db', 'fail', `Could not save to database: ${error.message}`);
      opProgress.finish(
        'error',
        `Could not save to Vault DB: ${error.message}`,
        'Database save failed',
        error.message,
        [{ label: 'Retry save', onClick: () => saveCase() }]
      );
    }
    return { ok: false, error: error.message };
  } finally {
    busy(false);
  }
}

async function createSurveyorShare(caseId, label, expiresHours, consentConfirmed, redactPii) {
  if (state.busy) return;
  try {
    const created = await api(`/api/cases/${caseId}/shares`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: label || null,
        expires_hours: expiresHours,
        consent_confirmed: consentConfirmed,
        redact_pii: redactPii,
      }),
    });
    showNotice(`Surveyor review link created for version ${created.version}: ${created.url}`);
    const opened = await api(`/api/cases/${caseId}`);
    state.caseComments = opened.comments || [];
    renderHistory(opened.latest.seal.title, opened.history, opened.audit, opened.shares || [], opened.consents || [], state.caseComments);
  } catch (error) {
    showNotice(error.message, true);
  }
}

async function revokeSurveyorShare(caseId, token) {
  if (state.busy) return;
  try {
    await api(`/api/cases/${caseId}/shares/${token}`, { method: 'DELETE' });
    showNotice('Surveyor review link revoked.');
    const opened = await api(`/api/cases/${caseId}`);
    state.caseComments = opened.comments || [];
    renderHistory(opened.latest.seal.title, opened.history, opened.audit, opened.shares || [], opened.consents || [], state.caseComments);
  } catch (error) {
    showNotice(error.message, true);
  }
}

async function withdrawCaseConsent(caseId, consentId) {
  if (state.busy) return;
  try {
    const res = await api(`/api/cases/${caseId}/consents/${consentId}`, { method: 'DELETE' });
    showNotice(`Consent withdrawn (${res.revoked_shares} active share link(s) revoked).`);
    const opened = await api(`/api/cases/${caseId}`);
    state.caseComments = opened.comments || [];
    renderHistory(opened.latest.seal.title, opened.history, opened.audit, opened.shares || [], opened.consents || [], state.caseComments);
  } catch (error) {
    showNotice(error.message, true);
  }
}

function describeRowId(rowId) {
  if (rowId === 'report') return 'Overall report';
  const report = state.report;
  if (report) {
    for (const sku of report.stock || []) {
      for (const entry of sku.evidence || []) {
        if (entry.id === rowId) return `${sku.sku} / ${entry.source.document_id} (p.${entry.source.page}, l.${entry.source.line})`;
      }
    }
    for (const issue of report.review || []) {
      if (issue.id === rowId) return `Review: ${issue.item || issue.sku || issue.source?.file || rowId.slice(0, 12)}`;
    }
  }
  return rowId.length > 22 ? `${rowId.slice(0, 12)}...${rowId.slice(-6)}` : rowId;
}

function renderShares(caseId, shares, consents = [], comments = []) {
  const wrap = el('div', undefined, 'shares-box');
  wrap.append(el('h3', 'Surveyor review links and DPDP consent'));
  const form = el('form', undefined, 'share-form');
  const labelField = el('label', 'Recipient label (optional)');
  const labelInput = el('input');
  labelInput.type = 'text';
  labelInput.maxLength = 80;
  labelInput.placeholder = 'e.g. Surveyor Priya Nair';
  labelField.append(labelInput);

  const hoursField = el('label', 'Expires in hours');
  const hoursInput = el('input');
  hoursInput.type = 'number';
  hoursInput.min = '1';
  hoursInput.max = '720';
  hoursInput.value = '72';
  hoursField.append(hoursInput);

  const createBtn = el('button', 'Create surveyor link', 'secondary');
  createBtn.type = 'submit';
  form.append(labelField, hoursField, createBtn);

  const consentCheck = el('input');
  consentCheck.type = 'checkbox';
  consentCheck.checked = true;
  const consentLabel = el('label', undefined, 'checkbox');
  consentLabel.append(consentCheck, document.createTextNode(' Merchant consents to share this sealed version for surveyor review (DPDP notice dpdp-v1).'));

  const redactCheck = el('input');
  redactCheck.type = 'checkbox';
  const redactLabel = el('label', undefined, 'checkbox');
  redactLabel.append(redactCheck, document.createTextNode(' Mask phone, email, UPI, GSTIN, PAN, IFSC and 12-digit ID tokens in displayed excerpts.'));

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const hours = Number.parseInt(hoursInput.value, 10) || 72;
    createSurveyorShare(caseId, labelInput.value.trim(), hours, consentCheck.checked, redactCheck.checked);
  });
  wrap.append(form, consentLabel, redactLabel);

  if (!shares.length) {
    wrap.append(el('p', 'No surveyor links created for this case yet.', 'small'));
  } else {
    const list = el('ul', undefined, 'case-list');
    for (const share of shares) {
      const item = el('li', undefined, 'case');
      const info = el('div');
      const heading = el('strong', share.label ? `${share.label} (v${share.version})` : `Version ${share.version} review link`);
      const piiTag = share.redact_pii ? ' / PII masked' : '';
      const meta = el(
        'p',
        `${share.state}${piiTag} / expires ${share.expires_at} / ${share.accepted_count} accepted, ${share.queried_count} queried`,
        'small'
      );
      info.append(heading, meta);
      const controls = el('div', undefined, 'file-controls');
      if (share.state === 'active') {
        const link = el('a', 'Open review page', 'secondary');
        link.href = share.url;
        link.target = '_blank';
        link.rel = 'noopener';
        link.style.textDecoration = 'none';
        link.style.display = 'inline-flex';
        link.style.alignItems = 'center';
        const copyLink = button('Copy link', async () => {
          const fullUrl = new URL(share.url, window.location.origin).href;
          try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
              await navigator.clipboard.writeText(fullUrl);
              showNotice(`Surveyor review link copied: ${fullUrl}`);
            } else {
              showNotice(`Surveyor review link: ${fullUrl}`);
            }
          } catch {
            showNotice(`Surveyor review link: ${fullUrl}`);
          }
        }, 'text-button');
        copyLink.setAttribute('aria-label', `Copy surveyor link ${share.token.slice(0, 8)}`);
        const revoke = button('Revoke', () => revokeSurveyorShare(caseId, share.token), 'text-button');
        revoke.setAttribute('aria-label', `Revoke surveyor link ${share.token.slice(0, 8)}`);
        controls.append(link, copyLink, revoke);
      } else {
        controls.append(el('span', share.state, 'pill'));
      }
      item.append(info, controls);
      list.append(item);
    }
    wrap.append(list);
  }

  if (consents.length) {
    const cList = el('ul', undefined, 'case-list');
    for (const consent of consents) {
      const li = el('li', undefined, 'case');
      const info = el('div');
      info.append(
        el('strong', `Consent: ${consent.purpose} (${consent.notice_version})`),
        el('p', `${consent.state} / granted ${consent.granted_at}${consent.withdrawn_at ? ` / withdrawn ${consent.withdrawn_at}` : ''}`, 'small')
      );
      const ctrl = el('div', undefined, 'file-controls');
      if (consent.state === 'active') {
        const withdrawBtn = button('Withdraw consent', () => withdrawCaseConsent(caseId, consent.id), 'text-button');
        ctrl.append(withdrawBtn);
      } else {
        ctrl.append(el('span', 'withdrawn', 'pill'));
      }
      li.append(info, ctrl);
      cList.append(li);
    }
    wrap.append(cList);
  }
  if (comments.length) {
    const notesBlock = el('div', undefined, 'shares-box');
    notesBlock.id = 'case-surveyor-notes';
    notesBlock.append(el('h3', `Surveyor review notes (${comments.length})`));
    const noteRows = comments.map((c) => ({
      cells: [
        `v${c.version}`,
        c.reviewer,
        el('span', c.decision === 'accepted' ? 'Accepted' : 'Queried', `pill ${c.decision === 'accepted' ? 'reconciled' : 'held'}`),
        describeRowId(c.row_id),
        c.comment || '-',
      ],
    }));
    notesBlock.append(dataTable(['Version', 'Reviewer', 'Decision', 'Line reference', 'Note'], noteRows, 'Surveyor review notes'));
    wrap.append(notesBlock);
  }
  return wrap;
}

async function downloadSealedVersion(caseId, versionNumber) {
  try {
    const exported = await api(`/api/cases/${caseId}/versions/${versionNumber}`);
    saveBlob(new Blob([JSON.stringify(exported, null, 2)], { type: 'application/json' }),
      `stockproof-${exported.end}-v${versionNumber}.json`);
  } catch (error) {
    showNotice(error.message, true);
  }
}

function renderDiffPanel(diff) {
  const wrap = el('div', undefined, 'shares-box');
  wrap.id = 'version-diff';
  wrap.append(
    el('h3', `Changes from version ${diff.from_version} to version ${diff.to_version}`),
    el('p', `Status: ${diff.status.from} -> ${diff.status.to} / Coverage attested: ${diff.coverage_attested.from ? 'yes' : 'no'} -> ${diff.coverage_attested.to ? 'yes' : 'no'} / Review items: ${diff.review_counts.from} -> ${diff.review_counts.to}`, 'small')
  );
  if (diff.stock_changes.length) {
    const rows = diff.stock_changes.map((c) => {
      const fromBal = c.from && c.from.balance !== null ? String(c.from.balance) : '-';
      const toBal = c.to && c.to.balance !== null ? String(c.to.balance) : '-';
      const delta = c.delta_balance === null ? '-' : (c.delta_balance > 0 ? `+${c.delta_balance}` : String(c.delta_balance));
      return { cells: [`${c.name} (${c.sku})`, fromBal, toBal, delta, c.base_unit] };
    });
    wrap.append(dataTable(['Product', `v${diff.from_version} balance`, `v${diff.to_version} balance`, 'Delta', 'Unit'], rows, 'Version diff'));
  } else {
    wrap.append(el('p', 'No stock balance changes between these versions.', 'small'));
  }
  const ovAdded = Object.keys(diff.overrides.added || {}).length;
  const ovRemoved = Object.keys(diff.overrides.removed || {}).length;
  const fAdded = (diff.files.added || []).length;
  const fRemoved = (diff.files.removed || []).length;
  if (ovAdded || ovRemoved || fAdded || fRemoved) {
    wrap.append(el('p', `Inputs delta: +${fAdded}/-${fRemoved} files, +${ovAdded}/-${ovRemoved} manual SKU decisions.`, 'small'));
  }
  return wrap;
}

function renderHistory(title, history, audit, shares = [], consents = [], comments = []) {
  const box = get('#history');
  box.hidden = false;
  const rows = history.map((entry) => {
    const dl = button('Download JSON', () => downloadSealedVersion(state.caseId, entry.version), 'text-button');
    dl.setAttribute('aria-label', `Download version ${entry.version} JSON`);
    const zipLink = el('a', 'Bundle (.zip)', 'text-button');
    zipLink.href = `/api/cases/${state.caseId}/bundle?version=${entry.version}`;
    zipLink.setAttribute('download', '');
    zipLink.setAttribute('aria-label', `Download version ${entry.version} bundle`);
    const actions = el('div', undefined, 'file-controls');
    actions.append(dl, zipLink);
    return { cells: [`Version ${entry.version}`, entry.sealed_at,
      entry.status === 'reconciled' ? 'Reconciled' : 'Provisional', el('code', entry.seal), actions] };
  });
  const auditDetails = el('details', undefined, 'source');
  auditDetails.id = 'case-audit-trail';
  auditDetails.style.marginTop = '12px';
  const auditSummary = el('summary');
  auditSummary.append(el('strong', `Audit trail (${audit.length} hash-chained entries)`), el('span', 'Content-free event log'));
  auditDetails.append(auditSummary);
  if (audit.length) {
    const auditRows = audit.map((entry) => {
      const detailText = entry.detail && Object.keys(entry.detail).length
        ? Object.entries(entry.detail).map(([k, v]) => `${k}=${v}`).join(', ')
        : '-';
      return {
        cells: [
          `#${entry.seq}`,
          entry.at,
          entry.actor,
          entry.action,
          detailText,
          el('code', entry.entry_hash ? entry.entry_hash.slice(0, 16) : '-'),
        ],
      };
    });
    auditDetails.append(dataTable(['Seq', 'Time (UTC)', 'Actor', 'Action', 'Detail', 'Entry hash'], auditRows, 'Case audit trail'));
    const auditDl = button('Download audit JSON', () => {
      saveBlob(
        new Blob([JSON.stringify({ case_id: state.caseId, title, audit }, null, 2)], { type: 'application/json' }),
        `stockproof-audit-${(state.caseId || 'case').slice(0, 12)}.json`
      );
    }, 'text-button');
    const auditBar = el('div', undefined, 'source-actions');
    auditBar.append(auditDl);
    auditDetails.append(auditBar);
  }
  const nodes = [
    el('h3', `${title} / version history`),
    dataTable(['Version', 'Sealed at (UTC)', 'Evidence status', 'Seal', 'Export'], rows, 'Version history'),
    auditDetails,
  ];
  if (state.caseId && history.length >= 2) {
    const prev = history[history.length - 2].version;
    const latest = history[history.length - 1].version;
    const diffHost = el('div');
    const diffBtn = button(`Compare v${prev} to v${latest}`, async () => {
      try {
        const diff = await api(`/api/cases/${state.caseId}/diff?from=${prev}&to=${latest}`);
        diffHost.replaceChildren(renderDiffPanel(diff));
      } catch (error) {
        showNotice(error.message, true);
      }
    }, 'secondary');
    const diffBar = el('div', undefined, 'source-actions');
    diffBar.append(diffBtn);
    nodes.push(diffBar, diffHost);
  }
  if (state.caseId) nodes.push(renderShares(state.caseId, shares, consents, comments));
  box.replaceChildren(...nodes);
}

async function openCase(id) {
  if (state.busy) return;
  busy(true);
  showNotice('Opening the saved case...');
  try {
    const data = await api(`/api/cases/${id}`);
    const inputs = data.latest.seal.inputs;
    resetReport();
    state.files = data.files.map((file) => ({ ...file, id: ++sequence }));
    state.overrides = inputs.overrides;
    state.salvage = inputs.salvage || {};
    state.gstr2b = data.gstr2b || null;
    state.caseComments = data.comments || [];
    get('#case-title').value = data.latest.seal.title;
    get('#case-label').textContent = data.latest.seal.title;
    get('#start').value = inputs.start;
    get('#end').value = inputs.end;
    get('#coverage').checked = inputs.coverage_attested;
    get('#catalog').value = inputs.catalog;
    useSaved(data.latest);
    state.sku = state.report.stock[0]?.sku ?? null;
    if (activeView !== 'all' && activeView !== 'claim') {
      setActiveView('claim', { scroll: false });
    }
    renderFiles();
    renderGstr2bStatus();
    renderReport();
    renderHistory(data.latest.seal.title, data.history, data.audit, data.shares || [], data.consents || [], state.caseComments);
    showNotice(`Opened version ${state.saved.version} of this case.`);
    get('#report-title').focus();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    busy(false);
  }
}

async function deleteCase(entry) {
  if (state.busy || !window.confirm(`Move "${entry.title}" to trash? It will be recoverable for 30 days.`)) return;
  try {
    await api(`/api/cases/${entry.id}`, { method: 'DELETE' });
    if (state.caseId === entry.id) {
      state.caseId = null;
      state.saved = null;
      renderSeal();
    }
    get('#history').hidden = true;
    showNotice('The case, its versions and its stored documents were deleted.');
    opProgress.finish('ok', 'Case and stored versions deleted from Vault DB.', 'Case deleted', entry.title);
    await refreshCases();
  } catch (error) {
    showNotice(error.message, true);
  }
}

async function refreshVaultHealth() {
  const badge = get('#vault-health');
  if (!badge) return;
  try {
    const health = await api('/api/vault/health');
    badge.textContent = health.ok
      ? `Vault intact (${health.versions_checked}v / ${health.audit_entries} audit)`
      : `Vault check failed (${health.problems.length})`;
    badge.className = `pill ${health.ok ? 'reconciled' : 'held'}`;
  } catch {
    badge.textContent = 'Vault unavailable';
    badge.className = 'pill held';
  }
}

function renderCasesList() {
  const list = get('#cases');
  const filterBar = get('#case-filter-bar');
  const searchInput = get('#case-search');
  if (filterBar) filterBar.hidden = !savedCasesCache.length;
  const query = (searchInput ? searchInput.value : '').trim().toLowerCase();
  list.replaceChildren();
  if (!savedCasesCache.length) {
    list.append(el('li', 'No saved cases yet. Reconcile a case, then choose Save sealed version.', 'empty'));
    return;
  }
  const filtered = query
    ? savedCasesCache.filter((entry) =>
        `${entry.title} ${entry.status} ${entry.start} ${entry.end} ${entry.seal}`.toLowerCase().includes(query)
      )
    : savedCasesCache;
  if (!filtered.length) {
    list.append(el('li', 'No saved cases match that filter.', 'empty'));
    return;
  }
  for (const entry of filtered) {
    const row = el('li', undefined, 'case');
    const text = el('div');
    text.append(el('strong', entry.title), el('p', `${entry.start} to ${entry.end} / ${entry.versions} ${entry.versions === 1 ? 'version' : 'versions'} / ${entry.status === 'reconciled' ? 'Reconciled' : 'Provisional'}`, 'small'),
      el('p', `Latest seal ${entry.seal.slice(0, 16)} / updated ${entry.updated_at}`, 'small'));
    const controls = el('div', undefined, 'file-controls');
    const open = button('Open', () => openCase(entry.id), 'secondary');
    open.setAttribute('aria-label', `Open ${entry.title}`);
    const remove = button('Delete', () => deleteCase(entry), 'text-button');
    remove.setAttribute('aria-label', `Delete ${entry.title}`);
    controls.append(open, remove);
    row.append(text, controls);
    list.append(row);
  }
  updateSubbarMeta();
}

async function refreshCases() {
  const list = get('#cases');
  try {
    const { cases } = await api('/api/cases');
    savedCasesCache = cases;
    get('#case-count').textContent = `${cases.length} ${cases.length === 1 ? 'case' : 'cases'}`;
    refreshVaultHealth();
    renderCasesList();
    updateSubbarMeta();
    if (typeof refreshPrivacyCenter === 'function') refreshPrivacyCenter();
    if (typeof refreshHistoryArchive === 'function') refreshHistoryArchive();
  } catch (error) {
    savedCasesCache = [];
    list.replaceChildren(el('li', error.message, 'empty'));
    updateSubbarMeta();
  }
}

async function verifyFile(file) {
  const result = get('#verify-result');
  const importBtn = get('#import-verified-bundle');
  pendingVerifiedBundle = null;
  if (importBtn) importBtn.hidden = true;
  result.hidden = false;
  result.className = 'verify-result';
  try {
    if (file.name.toLowerCase().endsWith('.zip')) {
      if (file.size > 80 * 1024 * 1024) throw new Error('Evidence bundles are limited to 80 MB.');
      const content = await readFile(file);
      const data = await api('/api/verify-bundle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      });
      result.textContent = `${file.name}: ${data.verdict} Version ${data.version}, ${data.originals_checked} original(s) checked, seal ${data.seal.slice(0, 16)}.`;
      result.classList.add(data.registered ? 'ok' : 'warn');
      if (data.intact && importBtn) {
        pendingVerifiedBundle = { name: file.name, content };
        importBtn.hidden = false;
      }
      return;
    }
    if (file.size > 4 * 1024 * 1024) throw new Error('Evidence files are limited to 4 MB.');
    let parsed;
    try {
      parsed = JSON.parse(await file.text());
    } catch {
      throw new Error('This file is not a StockProof JSON export.');
    }
    const data = await api('/api/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(parsed) });
    result.textContent = `${file.name}: ${data.verdict} Version ${data.version}, seal ${data.seal.slice(0, 16)}.`;
    result.classList.add(data.registered ? 'ok' : 'warn');
  } catch (error) {
    result.textContent = `${file.name}: ${error.message}`;
    result.classList.add('warn');
  }
}

function resetReport() {
  state.report = null;
  state.caseId = null;
  state.saved = null;
  state.caseComments = [];
  state.overrides = {};
  state.salvage = {};
  state.gstr2b = null;
  state.dirty = false;
  state.section = 'stock';
  state.sku = null;
  renderGstr2bStatus();
  updateEvidenceActions();
  get('#report-date').textContent = 'Select a period and reconcile your documents.';
  get('#evidence-caption').textContent = 'Select a product to inspect the calculation.';
  reportBody.replaceChildren(el('p', 'Add source documents or load the sample case.', 'empty'));
  evidenceBody.replaceChildren(el('p', 'Source lines appear here after reconciliation.', 'empty'));
}

async function loadDemo() {
  if (state.busy) return;
  busy(true);
  showNotice('Loading sample documents...');
  try {
    const response = await fetch('/api/demo');
    if (!response.ok) throw new Error('Could not load sample documents.');
    const demo = await response.json();
    const files = await Promise.all(demo.files.map(async (item) => {
      const document = await fetch(item.url);
      if (!document.ok) throw new Error(`Could not load ${item.name}.`);
      return { ...item, content: await readFile(await document.blob()), id: ++sequence };
    }));
    resetReport();
    state.files = files;
    state.sku = 'TEA-250';
    get('#case-label').textContent = 'Synthetic shop flood example';
    get('#case-title').value = 'Synthetic shop flood example';
    get('#start').value = demo.start;
    get('#end').value = demo.end;
    get('#coverage').checked = true;
    defaultCatalog = demo.catalog;
    get('#catalog').value = defaultCatalog;
    renderFiles();
  } catch (error) {
    showNotice(error.message, true);
    return;
  } finally {
    busy(false);
  }
  await run();
}

get('#load-demo').addEventListener('click', loadDemo);
get('#new-case').addEventListener('click', () => {
  resetReport();
  state.files = [];
  get('#reconcile-form').reset();
  syncPrefsControls();
  get('#case-label').textContent = 'New stock reconciliation';
  get('#case-title').value = 'New stock reconciliation';
  get('#history').hidden = true;
  get('#catalog').value = defaultCatalog;
  renderFiles();
  showNotice('');
  get('#add-files').focus();
});

get('#reconcile-form').addEventListener('submit', (event) => {
  event.preventDefault();
  run();
});

async function stageUploadedFiles(fileList) {
  const files = [...(fileList || [])];
  if (!files.length || state.busy) return;
  const total = [...state.files.map((file) => file.content.length * 3 / 4), ...files.map((file) => file.size)]
    .reduce((sum, size) => sum + size, 0);
  if (files.length + state.files.length > 50 || files.some((file) => file.size > 6 * 1024 * 1024) || total > 80 * 1024 * 1024) {
    const msg = 'Use up to 50 files, 6 MB each and 80 MB combined.';
    showNotice(msg, true);
    opProgress.notify('Upload rejected', msg, 'error');
    return;
  }
  busy(true);
  opProgress.start(
    `Adding ${files.length} document(s)`,
    [{ id: 'stage', text: `Detecting type and date for ${files.length} file(s)` }],
    'Reading uploaded documents...'
  );
  opProgress.step('stage', 'run', undefined, 35);
  try {
    const added = await Promise.all(files.map(async (file) => {
      const content = await readFile(file);
      let kind = fileKind(file.name);
      let detectMethod = 'filename';
      let detectDetail = '';
      let detectedDate = '';
      try {
        const detected = await api('/api/detect-kind', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: file.name, content }),
        });
        if (detected && detected.kind) {
          kind = detected.kind;
          detectMethod = detected.method || 'filename';
          detectDetail = detected.detail || '';
        }
        if (detected && detected.document_date) detectedDate = detected.document_date;
      } catch {
        // Keep filename fallback when content detection cannot run.
      }
      return { id: ++sequence, name: file.name, kind, content, detectMethod, detectDetail, detectedDate };
    }));
    state.files.push(...added);
    const startInput = get('#start');
    const endInput = get('#end');
    const detectedDates = state.files.map((item) => item.detectedDate).filter(Boolean).sort();
    const openingDate = state.files.find((item) => item.kind === 'opening' && item.detectedDate)?.detectedDate;
    if (startInput && !startInput.value && (openingDate || detectedDates[0])) {
      startInput.value = openingDate || detectedDates[0];
    }
    if (endInput && !endInput.value && detectedDates.length) {
      const latest = detectedDates[detectedDates.length - 1];
      endInput.value = startInput?.value && latest < startInput.value ? startInput.value : latest;
    }
    changed();
    renderFiles();
    opProgress.step('stage', 'ok', `Added ${added.length} document(s) to case`, 100);
    const canAutoReconcile = prefs.autoReconcile && Boolean(get('#start')?.value) && Boolean(get('#end')?.value);
    if (canAutoReconcile) {
      opProgress.finish('ok', `Added ${added.length} document(s). Auto-reconciling stock...`, 'Documents added', added.map((f) => f.name).join(', '));
    } else {
      opProgress.finish('ok', `Added ${added.length} document(s). Tap Reconcile stock to process.`, 'Documents added', added.map((f) => f.name).join(', '));
    }
  } catch (error) {
    showNotice(error.message, true);
    opProgress.step('stage', 'fail', error.message);
    opProgress.finish('error', `Could not add files: ${error.message}`, 'File upload failed', error.message);
  } finally {
    busy(false);
  }
  if (prefs.autoReconcile && Boolean(get('#start')?.value) && Boolean(get('#end')?.value) && state.files.length && !state.busy) {
    await run();
  }
}

get('#add-files').addEventListener('change', async (event) => {
  const files = [...event.target.files];
  event.target.value = '';
  await stageUploadedFiles(files);
});

async function ingestScannedPhoto(name, base64) {
  if (state.busy) {
    opProgress.notify('Scan busy', 'Wait for the current operation to finish before scanning another invoice.', 'warn');
    return;
  }
  if (!base64 || typeof base64 !== 'string') {
    showNotice('Scanned image data is empty or unreadable.', true);
    opProgress.notify('Scan failed', 'No image data received from camera. Retake the photo.', 'error');
    return;
  }
  if (state.files.length >= 50) {
    const msg = 'This case already has 50 files. Remove a file or tap New case before scanning another invoice.';
    showNotice(msg, true);
    opProgress.start('Case file limit reached', [{ id: 'limit', status: 'fail', text: msg }], msg);
    opProgress.finish('error', msg, 'Case file limit reached (50 files)', msg, [
      { label: 'Start new case & scan this photo', onClick: () => { get('#new-case')?.click(); ingestScannedPhoto(name, base64); } },
    ]);
    return;
  }
  const approxKb = Math.max(1, Math.round((base64.length * 3) / 4 / 1024));
  const autoSave = Boolean(prefs.autoSaveScan);
  const allowLlm = Boolean(prefs.allowLlm);
  const steps = [
    { id: 'photo', text: `Photo received: ${name} (${approxKb} KB)` },
    { id: 'classify', text: 'Pre-classify: checking if image is a valid invoice document' },
    { id: 'extract', text: allowLlm ? 'Vision / Text LLM + two-pass OCR & e-invoice QR extraction' : 'Local two-pass RapidOCR & e-invoice QR extraction (LLM off)' },
    { id: 'scan_db', text: 'Save extracted scan record to SQLite scan_extractions DB' },
    { id: 'reconcile', text: 'Reconcile stock balances & AI catalog matching' },
  ];
  if (autoSave) {
    steps.push({ id: 'vault_db', text: 'Seal version into SQLite Vault DB' });
  }
  opProgress.start(`Scanning ${name}`, steps, 'Checking if the image is a valid invoice...');
  opProgress.step('photo', 'ok', `Photo ready: ${name} (${approxKb} KB)`, 10);
  opProgress.step('classify', 'run', 'Running document pre-classification (OCR pattern match)...', 15);

  try {
    const classifyRes = await api('/api/detect-kind', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, content: base64, allow_ocr: true }),
    });
    const detKind = classifyRes?.kind;
    const detMethod = classifyRes?.method || 'unknown';
    const detDetail = classifyRes?.detail || '';
    if (!detKind || detKind === 'unknown') {
      opProgress.step('classify', 'warn',
        `Image does not appear to be a recognized document type (${detDetail || 'no invoice patterns found'}). Proceeding with best-effort extraction.`, 20);
      opProgress.notify('Not a recognized invoice',
        `"${name}" does not match known invoice patterns. It may be a stock photo or non-invoice document. Processing will continue but results may be limited.`, 'warn');
    } else {
      opProgress.step('classify', 'ok', `Document classified as: ${kinds[detKind] || detKind} (${detMethod}: ${detDetail || 'pattern matched'})`, 20);
    }
  } catch (classifyErr) {
    opProgress.step('classify', 'warn', `Pre-classification skipped: ${classifyErr.message || 'error'}`, 20);
  }

  opProgress.step('extract', 'run', allowLlm ? 'Running Vision/Text LLM (NVIDIA NIM / fallback) + local OCR...' : 'Running local two-pass RapidOCR + ZBar QR...', 22);
  opProgress.trickle(64, allowLlm ? [
    'Running local two-pass OCR & e-invoice QR check...',
    'Querying Vision / Text LLM (NVIDIA NIM / configured fallback)...',
    'Parsing supplier, GSTIN, invoice date & line items...',
    'Still extracting high-resolution scan (large Vision models can take 15-30s)...',
  ] : [
    'Running local two-pass RapidOCR & e-invoice QR check...',
    'Parsing supplier, invoice date & line items locally...',
  ]);
  get('#op-progress')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

  busy(true);
  showNotice(`Scanning "${name}" with ${allowLlm ? 'Vision/Text LLM + two-pass OCR' : 'local two-pass OCR'} and saving to database...`);
  let kind = 'invoice';
  let detectMethod = 'ocr';
  let detectDetail = '';
  let detectedDate = '';
  let scanSummary = '';
  let hadWarn = false;
  let scanDbSaved = false;
  let scanError = '';
  let extractedItems = 0;
  let engineLabel = 'local_ocr';

  try {
    const scanRes = await api('/api/scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, content: base64, allow_llm: allowLlm }),
    });
    opProgress.stopTrickle();
    const scan = scanRes?.scan || null;
    const det = scanRes?.detected || null;
    const extraction = scanRes?.extraction || null;
    if (scan && scan.document_kind) kind = scan.document_kind;
    else if (det && det.kind) kind = det.kind;
    detectMethod = 'content';
    engineLabel = scan ? `${scan.provider}:${scan.model}` : 'local_ocr';
    extractedItems = scan ? Number(scan.item_count || 0) : 0;
    detectedDate = (scan && scan.document_date) || (det && det.document_date) || '';
    const isLocalOcr = Boolean(scan && String(scan.provider || '').startsWith('local_ocr'));
    const consentBlocked = Boolean(scanRes?.llm_consent_blocked);
    const failedProviders = Array.isArray(scanRes?.failed_providers) ? scanRes.failed_providers : [];
    const fallbackUsed = Boolean(scanRes?.fallback_used || scan?.fallback_used || extraction?.fallback_used);
    const metaParts = [];
    if (scan?.document_id) metaParts.push(`Doc ${scan.document_id}`);
    const gstinVal = scan?.issuer_gstin || scan?.supplier_gstin;
    if (gstinVal) metaParts.push(`GSTIN ${gstinVal}`);
    const totalVal = scan?.invoice_total ?? scan?.total_amount;
    if (totalVal !== null && totalVal !== undefined) metaParts.push(`Total INR ${totalVal}`);
    const metaSuffix = metaParts.length ? ` (${metaParts.join(', ')})` : '';

    if (extractedItems === 0) {
      hadWarn = true;
      opProgress.step(
        'extract',
        'warn',
        `Extracted 0 line items via ${engineLabel}${metaSuffix} - check photo sharpness or add manually`,
        68,
        'Extraction completed with 0 line items; reconciling...'
      );
      opProgress.notify(
        'No line items extracted',
        `${name} was read via ${engineLabel}, but 0 line items were found. Retake in brighter light or review manually.`,
        'warn'
      );
    } else if (isLocalOcr && consentBlocked) {
      opProgress.step(
        'extract',
        'ok',
        `DPDP LLM consent withdrawn -> extracted ${extractedItems} item(s) 100% locally via ${engineLabel}${metaSuffix}`,
        68,
        `Extracted ${extractedItems} item(s) locally via RapidOCR (DPDP offline enforcement)`
      );
    } else if (isLocalOcr && allowLlm) {
      hadWarn = true;
      const failPrefix = failedProviders.length ? `LLM providers unavailable (${failedProviders.join(', ')}) -> ` : 'LLM fallback triggered -> ';
      opProgress.step(
        'extract',
        'warn',
        `${failPrefix}extracted ${extractedItems} item(s) via ${engineLabel}${metaSuffix}`,
        68,
        `Extracted ${extractedItems} item(s) via local OCR fallback; saving...`
      );
      opProgress.notify(
        'Extracted via local OCR fallback',
        failedProviders.length
          ? `Configured LLM provider(s) (${failedProviders.join(', ')}) failed; extracted ${extractedItems} item(s) using ${engineLabel}. Queued for LLM re-processing when network returns.`
          : `Primary Vision LLM was unavailable; extracted ${extractedItems} item(s) using ${engineLabel}. Queued for LLM re-processing when network returns.`,
        'warn'
      );
      if (!isOnline || failedProviders.length) {
        queueOfflineScan(name, base64);
      }
    } else if (fallbackUsed) {
      const fromLabel = failedProviders.length ? `${failedProviders.join(', ')} -> ${scan.provider}` : `${scan.provider} fallback model`;
      opProgress.step(
        'extract',
        'ok',
        `Provider failover (${fromLabel}): extracted ${extractedItems} item(s) via ${engineLabel}${metaSuffix}`,
        68,
        `Extracted ${extractedItems} item(s) via fallback provider ${engineLabel}`
      );
      opProgress.notify(
        'Fallback LLM provider succeeded',
        `Automatically routed (${fromLabel}) and extracted ${extractedItems} item(s) via ${engineLabel}.`,
        'info'
      );
    } else {
      opProgress.step(
        'extract',
        'ok',
        `Extracted ${extractedItems} item(s) via ${engineLabel}${metaSuffix}`,
        68,
        `Extracted ${extractedItems} item(s) via ${engineLabel}`
      );
    }
    scanDbSaved = Boolean(scan && scan.id);
    if (scanDbSaved) {
      opProgress.step('scan_db', 'ok', `Saved scan record #${scan.id} in SQLite scan_extractions`, 76);
    } else {
      hadWarn = true;
      opProgress.step('scan_db', 'warn', 'Scan extracted, but no SQLite scan_extractions ID was returned', 76);
    }
    detectDetail = `Extracted via ${engineLabel} (${extractedItems} item(s), saved to DB)`;
    scanSummary = `Saved scan "${name}" to SQLite DB (${engineLabel}, ${extractedItems} item(s))`;
  } catch (err) {
    opProgress.stopTrickle();
    scanError = err?.message || 'Scan extraction or database save failed.';
    hadWarn = true;
    opProgress.step('extract', 'warn', `LLM/scan endpoint failed (${scanError}); trying local OCR fallback...`, 52);
    opProgress.step('scan_db', 'fail', `Could not save to scan_extractions DB: ${scanError}`, 58);
    opProgress.notify('Scan DB save failed - trying local OCR', scanError, 'error');
    try {
      const detected = await api('/api/detect-kind', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, content: base64, allow_ocr: true }),
      });
      if (detected && detected.kind) {
        kind = detected.kind;
        detectMethod = detected.method || 'content';
        detectDetail = detected.detail || 'Detected from camera scan OCR fallback';
      }
      if (detected && detected.document_date) detectedDate = detected.document_date;
      opProgress.step('extract', 'warn', `Fallback OCR detected ${kinds[kind] || kind} (${detectDetail})`, 66);
    } catch (detErr) {
      opProgress.step('extract', 'fail', `Fallback OCR also failed: ${detErr?.message || 'unreadable image'}`, 66);
    }
  } finally {
    busy(false);
  }

  state.files.push({ id: ++sequence, name, kind, content: base64, detectMethod, detectDetail, detectedDate });
  const startInput = get('#start');
  const endInput = get('#end');
  if (detectedDate) {
    if (startInput && !startInput.value) startInput.value = detectedDate;
    if (endInput && (!endInput.value || detectedDate > endInput.value)) endInput.value = detectedDate;
    if (startInput && startInput.value && detectedDate < startInput.value) startInput.value = detectedDate;
  } else {
    const today = new Date().toISOString().slice(0, 10);
    if (startInput && !startInput.value) startInput.value = today;
    if (endInput && !endInput.value) endInput.value = today;
  }
  changed(false);
  renderFiles();

  opProgress.step('reconcile', 'run', 'Reconciling stock balances & checking pack factors / duplicates...', 80, 'Reconciling scanned invoice against case...');
  const ok = await run(undefined, { managed: true });
  if (!ok) {
    const errText = get('#notice')?.textContent || 'Could not reconcile scanned invoice.';
    opProgress.step('reconcile', 'fail', `Reconciliation failed: ${errText}`, 85);
    if (autoSave) opProgress.step('vault_db', 'fail', 'Skipped vault save because reconciliation failed.');
    opProgress.finish(
      'error',
      `Scan added, but reconciliation failed: ${errText}`,
      'Reconciliation failed after scan',
      errText,
      [{ label: 'Retry reconcile', onClick: () => run() }]
    );
    return;
  }

  const reviewCount = (state.report?.review || []).length;
  const skuCount = (state.report?.stock || []).length;
  if (reviewCount > 0) {
    hadWarn = true;
    opProgress.step('reconcile', 'warn', `Reconciled ${skuCount} SKU(s), ${reviewCount} item(s) flagged for review`, 90);
  } else {
    opProgress.step('reconcile', 'ok', `Reconciled ${skuCount} SKU(s) with 0 review issues`, 90);
  }

  if (autoSave) {
    opProgress.step('vault_db', 'run', 'Sealing version and saving to SQLite Vault DB...', 95, 'Saving sealed version to Vault DB...');
    if (!get('#case-title').value.trim()) get('#case-title').value = 'Mobile scanned invoices';
    const saveRes = await saveCase({ managed: true });
    if (!saveRes.ok) {
      opProgress.step('vault_db', 'fail', `Could not save to Vault DB: ${saveRes.error}`);
      opProgress.finish(
        'error',
        `Extracted "${name}", but could not save to Vault DB: ${saveRes.error}`,
        'Could not save to Vault DB',
        saveRes.error,
        [{ label: 'Retry save to DB', onClick: () => saveCase() }]
      );
      return;
    }
    const vText = saveRes.created
      ? `Sealed Version ${saveRes.version} saved in Vault DB (${saveRes.seal.slice(0, 12)})`
      : `Version ${saveRes.version} already up to date in Vault DB`;
    opProgress.step('vault_db', 'ok', vText, 100);
    if (hadWarn || !scanDbSaved) {
      opProgress.finish(
        'warn',
        `Saved "${name}" with warnings (${extractedItems} item(s), ${reviewCount} review item(s)). ${vText}.`,
        'Scan saved with warnings',
        `${engineLabel}: ${extractedItems} item(s), ${reviewCount} review item(s).`
      );
    } else {
      opProgress.finish(
        'ok',
        `All done: extracted ${extractedItems} item(s) via ${engineLabel} and saved ${vText}.`,
        'Scan extracted and saved',
        `${name}: ${extractedItems} item(s) extracted via ${engineLabel} and sealed in DB.`
      );
    }
  } else {
    const finalMsg = scanSummary || `Scanned "${name}" (${kinds[kind] || kind}) with OCR and AI matching.`;
    showNotice(finalMsg);
    if (hadWarn || !scanDbSaved) {
      opProgress.finish(
        'warn',
        `${finalMsg} (${reviewCount} item(s) need review; Vault auto-save is off).`,
        'Scan completed with warnings',
        scanError || `${extractedItems} item(s) extracted, ${reviewCount} review item(s).`,
        [{ label: 'Save to Vault DB', onClick: () => saveCase() }]
      );
    } else {
      opProgress.finish(
        'ok',
        `${finalMsg} Reconciled ${skuCount} SKU(s).`,
        'Scan extracted successfully',
        `${name}: ${extractedItems} item(s) via ${engineLabel}.`
      );
    }
  }
  refreshAiAndScans();
}

function triggerCameraCapture(preferredTarget = null) {
  if (state.busy) return;
  const target = preferredTarget || ((activeView === 'ledger' && window.D && window.D.current) ? 'ledger' : 'claim');
  cameraScanTarget = target;
  if (target === 'claim' && activeView !== 'all' && activeView !== 'claim') {
    setActiveView('claim', { scroll: false });
  }
  if (window.StockProofAndroid && typeof window.StockProofAndroid.openCameraScan === 'function') {
    window.StockProofAndroid.openCameraScan(target);
  } else {
    get('#camera-capture-input')?.click();
  }
}

get('#scan-camera-btn')?.addEventListener('click', () => triggerCameraCapture('claim'));
get('#topbar-scan-btn')?.addEventListener('click', () => triggerCameraCapture());
get('#hero-scan-btn')?.addEventListener('click', () => triggerCameraCapture('claim'));
get('#archive-scan-btn')?.addEventListener('click', () => triggerCameraCapture('claim'));

get('#camera-capture-input')?.addEventListener('change', async (event) => {
  const file = event.target.files?.[0];
  event.target.value = '';
  const target = cameraScanTarget || 'claim';
  cameraScanTarget = 'claim';
  if (!file || state.busy) return;
  if (file.size > 6 * 1024 * 1024) {
    const msg = 'Scanned photo must be no larger than 6 MB.';
    showNotice(msg, true);
    opProgress.notify('Photo too large', msg, 'error');
    return;
  }
  try {
    const b64 = await readFile(file);
    const fileName = file.name || `scan-${Date.now()}.jpg`;
    if (target === 'ledger' && typeof window.__spLedgerReceiveScan === 'function') {
      await window.__spLedgerReceiveScan(fileName, b64);
      refreshAiAndScans();
    } else {
      await ingestScannedPhoto(fileName, b64);
    }
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not read photo', error.message, 'error');
  }
});

get('#batch-scan-btn')?.addEventListener('click', () => {
  if (state.busy) return;
  get('#batch-capture-input')?.click();
});

get('#batch-capture-input')?.addEventListener('change', async (event) => {
  const files = Array.from(event.target.files || []);
  event.target.value = '';
  if (!files.length || state.busy) return;
  const maxFiles = Math.min(files.length, 20);
  const batch = files.slice(0, maxFiles);
  showNotice(`Processing ${batch.length} photos - classifying each before extraction...`);
  let invoiceCount = 0;
  let stockPhotoCount = 0;
  for (const file of batch) {
    if (state.busy) { await new Promise(r => setTimeout(r, 500)); }
    if (file.size > 6 * 1024 * 1024) {
      opProgress.notify('Photo too large', `${file.name} exceeds 6 MB, skipped.`, 'warn');
      continue;
    }
    try {
      const b64 = await readFile(file);
      const fileName = file.name || `batch-${Date.now()}.jpg`;
      const classifyRes = await api('/api/detect-kind', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: fileName, content: b64, allow_ocr: true }),
      });
      const detKind = classifyRes?.kind;
      if (detKind && detKind !== 'unknown') {
        invoiceCount++;
        await ingestScannedPhoto(fileName, b64);
      } else {
        stockPhotoCount++;
        opProgress.notify('Stock photo saved', `${fileName} is not an invoice - saved as stock evidence photo (no LLM processing).`, 'info');
      }
    } catch (err) {
      opProgress.notify('Batch error', `${file.name}: ${err.message}`, 'error');
    }
  }
  showNotice(`Batch complete: ${invoiceCount} invoices processed via LLM, ${stockPhotoCount} stock photos saved as evidence.`);
});

window.__spOnCameraScan = (name, base64, target) => {
  if (target === 'ledger' && typeof window.__spLedgerReceiveScan === 'function') {
    Promise.resolve(window.__spLedgerReceiveScan(name, base64)).finally(() => refreshAiAndScans());
    return;
  }
  if (activeView !== 'all' && activeView !== 'claim') {
    setActiveView('claim', { scroll: false });
  }
  ingestScannedPhoto(name, base64);
};

const dropzone = get('#file-dropzone');
if (dropzone) {
  for (const evName of ['dragenter', 'dragover']) {
    dropzone.addEventListener(evName, (event) => {
      event.preventDefault();
      if (!state.busy) dropzone.classList.add('dragover');
    });
  }
  for (const evName of ['dragleave', 'drop']) {
    dropzone.addEventListener(evName, (event) => {
      event.preventDefault();
      dropzone.classList.remove('dragover');
    });
  }
  dropzone.addEventListener('drop', async (event) => {
    const files = event.dataTransfer ? event.dataTransfer.files : [];
    await stageUploadedFiles(files);
  });
}

for (const field of ['#start', '#end', '#catalog']) get(field).addEventListener('input', () => changed());
get('#coverage').addEventListener('change', () => changed(false));

get('#gstr2b-file')?.addEventListener('change', async (event) => {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || state.busy) return;
  if (file.size > 6 * 1024 * 1024) {
    showNotice('GSTR-2B file must be no larger than 6 MB.', true);
    return;
  }
  try {
    const content = await readFile(file);
    state.gstr2b = { name: file.name, content };
    changed(false);
    renderGstr2bStatus();
    showNotice(`Attached GSTR-2B register "${file.name}". Reconcile stock to run the coverage check.`);
  } catch (error) {
    showNotice(error.message, true);
  }
});

get('#clear-gstr2b')?.addEventListener('click', () => {
  if (state.busy || !state.gstr2b) return;
  state.gstr2b = null;
  changed(false);
  renderGstr2bStatus();
});

get('#download').addEventListener('click', () => {
  if (state.busy || !state.report || state.dirty) return;
  const evidence = state.saved ? { ...state.report, seal: state.saved } : state.report;
  const name = state.saved ? `stockproof-${state.report.end}-v${state.saved.version}.json` : `stockproof-${state.report.end}.json`;
  saveBlob(new Blob([JSON.stringify(evidence, null, 2)], { type: 'application/json' }), name);
});

get('#export-csv').addEventListener('click', () => {
  if (state.busy || !state.report || state.dirty || typeof stockScheduleCsv !== 'function') return;
  const csv = stockScheduleCsv(state.report, get('#case-label').textContent, state.saved);
  const name = state.saved ? `stockproof-${state.report.end}-v${state.saved.version}.csv` : `stockproof-${state.report.end}.csv`;
  saveBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), name);
});

get('#export-lines-csv')?.addEventListener('click', () => {
  if (state.busy || !state.report || state.dirty || typeof evidenceLinesCsv !== 'function') return;
  const csv = evidenceLinesCsv(state.report, get('#case-label').textContent, state.saved);
  const name = state.saved ? `stockproof-lines-${state.report.end}-v${state.saved.version}.csv` : `stockproof-lines-${state.report.end}.csv`;
  saveBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), name);
});

get('#print-packet').addEventListener('click', () => {
  if (state.busy || !state.report || state.dirty) return;
  const html = printablePacket(state.report, get('#case-label').textContent, state.saved, state.caseComments);
  saveBlob(new Blob([html], { type: 'text/html;charset=utf-8' }), `stockproof-packet-${state.report.end}.html`);
});

async function importVerifiedBundle() {
  if (state.busy || !pendingVerifiedBundle) return;
  const bundle = pendingVerifiedBundle;
  busy(true);
  showNotice('Unpacking verified evidence bundle...');
  try {
    const data = await api('/api/import-bundle', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: bundle.content }),
    });
    resetReport();
    state.files = (data.files || []).map((item) => ({ ...item, id: ++sequence }));
    state.overrides = data.overrides || {};
    state.salvage = data.salvage || {};
    state.gstr2b = data.gstr2b || null;
    state.caseComments = data.surveyor_comments || [];
    get('#case-label').textContent = data.title;
    get('#case-title').value = data.title;
    get('#start').value = data.start;
    get('#end').value = data.end;
    get('#coverage').checked = Boolean(data.coverage_attested);
    get('#catalog').value = data.catalog;
    get('#history').hidden = true;
    renderFiles();
    renderGstr2bStatus();
    if (activeView !== 'all' && activeView !== 'claim') {
      setActiveView('claim', { scroll: false });
    }
    busy(false);
    if (await run()) {
      const origin = data.verification.registered
        ? 'registered in this vault'
        : 'seal intact but not registered in this vault, so its origin is unconfirmed';
      showNotice(`Imported bundle "${bundle.name}" (v${data.verification.version}, ${data.verification.originals_checked} original(s), ${origin}).`);
      get('#report-title').focus();
    }
  } catch (error) {
    busy(false);
    showNotice(error.message, true);
  }
}

get('#save-case').addEventListener('click', saveCase);
get('#import-verified-bundle')?.addEventListener('click', importVerifiedBundle);
get('#case-search')?.addEventListener('input', renderCasesList);
get('#import-catalog-btn')?.addEventListener('click', () => {
  if (!state.busy) get('#import-catalog-file')?.click();
});
get('#import-catalog-file')?.addEventListener('change', async (event) => {
  const [file] = event.target.files;
  event.target.value = '';
  if (!file || state.busy) return;
  if (file.size > 256 * 1024) {
    showNotice('Catalog CSV files are limited to 256 KB.', true);
    return;
  }
  try {
    const text = (await file.text()).replace(/^\uFEFF/, '').trim();
    if (!text) {
      showNotice('The selected catalog CSV is empty.', true);
      return;
    }
    get('#catalog').value = text;
    changed();
    showNotice(`Loaded product catalog from ${file.name}.`);
  } catch {
    showNotice('Could not read the selected catalog CSV.', true);
  }
});
get('#export-catalog-btn')?.addEventListener('click', () => {
  const text = (get('#catalog')?.value || '').trim();
  if (!text) {
    showNotice('Add catalog rows before downloading.', true);
    return;
  }
  saveBlob(new Blob([`${text}\n`], { type: 'text/csv;charset=utf-8' }), 'stockproof-catalog.csv');
});
get('#verify-file').addEventListener('change', (event) => {
  const [file] = event.target.files;
  event.target.value = '';
  if (file) verifyFile(file);
});

/* --- Production App Navigation, Scans & AI Center, and Options Dialog --- */

function renderAiStatus(llm) {
  llmRouterStatus = llm || null;
  const pill = get('#ai-engine-pill');
  const badge = get('#ai-router-badge');
  const note = get('#ai-router-note');
  const kv = get('#ai-router-kv');
  const llmEnabled = Boolean(prefs.allowLlm);
  const configured = Boolean(llm && llm.configured);
  if (pill) {
    if (!llmEnabled) {
      pill.textContent = 'AI: Local OCR (LLM paused)';
      pill.className = 'pill pill-btn provisional';
    } else if (configured) {
      const count = Array.isArray(llm.configured_providers) ? llm.configured_providers.length : 1;
      pill.textContent = count > 1 ? `AI: ${llm.provider_name} (+${count - 1})` : `AI: ${llm.provider_name}`;
      pill.className = 'pill pill-btn reconciled';
    } else {
      pill.textContent = 'AI: Local OCR';
      pill.className = 'pill pill-btn';
    }
  }
  if (badge) {
    if (!llmEnabled) {
      badge.textContent = 'Local OCR mode';
      badge.className = 'pill provisional';
    } else if (configured) {
      badge.textContent = llm.mutual_fallback ? 'Mutual fallback active' : 'Vision LLM active';
      badge.className = 'pill reconciled';
    } else {
      badge.textContent = 'Local RapidOCR active';
      badge.className = 'pill';
    }
  }
  if (note) {
    note.textContent = !llmEnabled
      ? 'Vision and Text LLM calls are paused in Options. All camera scans run through deterministic local two-pass RapidOCR + e-invoice QR.'
      : (llm?.note || 'Local two-pass RapidOCR + ZBar QR active.');
  }
  if (kv) {
    kv.replaceChildren();
    const providers = Array.isArray(llm?.configured_providers) && llm.configured_providers.length
      ? llm.configured_providers.join(' -> ') + ' -> local_ocr'
      : 'local_ocr (RapidOCR two-pass + ZBar QR)';
    const entries = [
      ['Primary engine', !llmEnabled ? 'Local RapidOCR + ZBar QR' : (llm?.provider_name || 'Local RapidOCR + ZBar QR')],
      ['Active model', !llmEnabled ? 'RapidOCR-two-pass + ZBar-QR' : (llm?.model || 'RapidOCR-two-pass + ZBar-QR')],
      ['Fallback ring', providers],
      ['Stored scans', `${storedScansCache.length} in SQLite`],
    ];
    for (const [dtText, ddText] of entries) {
      const item = el('div', undefined, 'ai-kv-item');
      item.append(el('dt', dtText), el('dd', ddText));
      kv.append(item);
    }
  }
}

async function inspectArchivedScan(scanId) {
  if (state.busy || sourceDialog.open) return;
  try {
    const { scan } = await api(`/api/scans/${scanId}`);
    if (!scan) throw new Error('Scan record could not be loaded.');
    const extName = (scan.file_name || 'scan.jpg').toLowerCase().split('.').pop();
    const images = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg' };
    const mime = images[extName] || (extName === 'pdf' ? 'application/pdf' : 'application/octet-stream');
    if (scan.content) {
      const bytes = Uint8Array.from(atob(scan.content), (ch) => ch.charCodeAt(0));
      openedSource = { name: scan.file_name || `scan-${scan.id.slice(0, 8)}.jpg`, blob: new Blob([bytes], { type: mime }) };
    } else {
      openedSource = null;
    }
    get('#source-title').textContent = 'Stored scan inspection';
    const refParts = [
      scan.file_name,
      kinds[scan.document_kind] || scan.document_kind,
      scan.document_id ? `Doc ${scan.document_id}` : '',
      scan.document_date || '',
      `${scan.provider}:${scan.model}`,
    ].filter(Boolean);
    get('#source-reference').textContent = refParts.join(' / ');
    const body = get('#source-dialog-body');
    body.replaceChildren();

    if (openedSource && images[extName]) {
      const wrap = el('div', undefined, 'source-preview-wrap');
      const frame = el('div', undefined, 'source-preview-frame');
      const img = el('img');
      img.alt = `Stored scan ${scan.file_name}`;
      previewUrl = URL.createObjectURL(openedSource.blob);
      img.src = previewUrl;
      frame.append(img);
      wrap.append(frame);
      body.append(wrap);
    }

    const ext = scan.extracted || {};
    const summaryPairs = [
      ['Vendor / Issuer', scan.issuer || ext.issuer || '-'],
      ['Supplier GSTIN', scan.issuer_gstin || ext.issuer_gstin || '-'],
      ['Buyer', scan.buyer_name || ext.buyer_name || '-'],
      ['Invoice total', scan.invoice_total !== null && scan.invoice_total !== undefined ? `INR ${scan.invoice_total}` : '-'],
      ['Document ID', scan.document_id || ext.document_id || '-'],
      ['Document date', scan.document_date || ext.document_date || '-'],
    ];
    const kv = el('dl', undefined, 'ai-kv');
    for (const [k, v] of summaryPairs) {
      const cell = el('div', undefined, 'ai-kv-item');
      cell.append(el('dt', k), el('dd', String(v)));
      kv.append(cell);
    }
    body.append(kv);

    const items = Array.isArray(ext.items) ? ext.items : [];
    if (items.length) {
      body.append(el('p', `Extracted line items (${items.length}):`, 'small'));
      body.append(dataTable(
        ['Item', 'Qty', 'Unit', 'Pack factor', 'Unit rate', 'OCR check'],
        items.map((it) => ({
          cells: [
            it.sku ? `${it.item} (${it.sku})` : (it.item || '-'),
            String(it.quantity || '-'),
            it.unit || '-',
            it.units_per_pack ? String(it.units_per_pack) : '-',
            it.unit_cost ? String(it.unit_cost) : '-',
            it.ocr_corroborated === false ? 'Review digits' : 'Corroborated',
          ],
        })),
        'Extracted scan items'
      ));
    } else {
      body.append(el('p', 'No structured line items were extracted for this scan.', 'small'));
    }

    const chain = Array.isArray(ext.fallback_chain) ? ext.fallback_chain : [];
    if (chain.length) {
      const chainText = chain.map((step) => {
        const status = step.ok ? 'OK' : `FAIL (${step.error || 'error'})`;
        const lat = step.latency_ms ? ` ${step.latency_ms}ms` : '';
        return `${step.tier || step.mode}: ${step.provider}:${step.model} -> ${status}${lat}`;
      }).join('\n');
      const traceDetails = el('details', undefined, 'source');
      const sum = el('summary');
      sum.append(el('strong', `Extraction router trace (${chain.length} stage${chain.length === 1 ? '' : 's'})`), el('span', `${scan.provider}:${scan.model}`));
      traceDetails.append(sum, el('pre', chainText));
      body.append(traceDetails);
    }

    if (scan.ocr_text) {
      const ocrDetails = el('details', undefined, 'source');
      const sum = el('summary');
      sum.append(el('strong', 'Local two-pass OCR reference text'), el('span', 'Verbatim lines'));
      ocrDetails.append(sum, el('pre', scan.ocr_text));
      body.append(ocrDetails);
    }

    body.append(el('p', `SHA-256: ${scan.file_hash} / Stored ${scan.created_at}`, 'small'));
    get('#source-download').hidden = !openedSource;
    sourceDialog.showModal();
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not open scan', error.message, 'error');
  }
}

async function stageArchivedScanIntoCase(scanId) {
  if (state.busy) return;
  if (state.files.length >= 50) {
    const msg = 'This case already has 50 files. Remove a file or start a blank case first.';
    showNotice(msg, true);
    opProgress.notify('Case file limit reached', msg, 'error');
    return;
  }
  busy(true);
  try {
    const { scan } = await api(`/api/scans/${scanId}`);
    if (!scan || !scan.content) throw new Error('Stored scan binary is unavailable in this vault.');
    const kind = scan.document_kind || 'invoice';
    const detectedDate = scan.document_date || '';
    const detectDetail = `Restored from scan archive (${scan.provider}:${scan.model}, ${scan.item_count || 0} item(s))`;
    state.files.push({
      id: ++sequence,
      name: scan.file_name || `scan-${scan.id.slice(0, 8)}.jpg`,
      kind,
      content: scan.content,
      detectMethod: 'content',
      detectDetail,
      detectedDate,
    });
    const startInput = get('#start');
    const endInput = get('#end');
    if (detectedDate) {
      if (startInput && !startInput.value) startInput.value = detectedDate;
      if (endInput && (!endInput.value || detectedDate > endInput.value)) endInput.value = detectedDate;
      if (startInput && startInput.value && detectedDate < startInput.value) startInput.value = detectedDate;
    }
    changed(false);
    renderFiles();
    if (activeView === 'scans') {
      setActiveView('claim', { scroll: false });
    }
    showNotice(`Added archived scan "${scan.file_name}" (${kinds[kind] || kind}) to the current case.`);
    opProgress.notify('Added scan to case', `${scan.file_name} staged into Case documents.`, 'ok');
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not stage scan', error.message, 'error');
    busy(false);
    return;
  }
  busy(false);
  if (prefs.autoReconcile && Boolean(get('#start')?.value) && Boolean(get('#end')?.value)) {
    await run();
  }
}

async function deleteArchivedScan(scan) {
  if (state.busy) return;
  const label = scan.document_id ? `${scan.file_name} (${scan.document_id})` : scan.file_name;
  if (!window.confirm(`Delete stored scan "${label}" from the scan archive? Sealed cases that already include this file are not affected.`)) {
    return;
  }
  try {
    await api(`/api/scans/${scan.id}`, { method: 'DELETE' });
    opProgress.finish('ok', `Deleted stored scan ${label}.`, 'Stored scan deleted', `${label} removed from scan archive.`);
    await refreshAiAndScans();
    refreshVaultHealth();
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not delete scan', error.message, 'error');
  }
}

function renderScanArchive() {
  const host = get('#scan-archive-body');
  const countEl = get('#scan-archive-count');
  const searchEl = get('#scan-search');
  if (countEl) {
    countEl.textContent = `${storedScansCache.length} ${storedScansCache.length === 1 ? 'stored scan' : 'stored scans'}`;
  }
  if (!host) return;
  host.replaceChildren();
  if (!storedScansCache.length) {
    host.append(el('p', 'No camera scans stored in this database yet. Use Quick scan or Scan invoice (Camera) to extract and archive an invoice.', 'empty'));
    return;
  }
  const q = (searchEl ? searchEl.value : '').trim().toLowerCase();
  const filtered = q
    ? storedScansCache.filter((s) =>
        `${s.file_name} ${s.issuer} ${s.document_id} ${s.issuer_gstin} ${s.buyer_name} ${s.provider} ${s.model} ${s.document_kind} ${s.document_date}`
          .toLowerCase()
          .includes(q)
      )
    : storedScansCache;
  if (!filtered.length) {
    host.append(el('p', 'No stored scans match that search filter.', 'empty'));
    return;
  }
  const ul = el('ul', undefined, 'scan-list');
  ul.setAttribute('aria-label', 'Stored camera scans');
  for (const scan of filtered) {
    const li = el('li', undefined, 'scan-row');
    const main = el('div', undefined, 'scan-row-main');
    const titleRow = el('div', undefined, 'scan-row-title');
    const heading = scan.issuer ? `${scan.issuer} (${scan.file_name})` : scan.file_name;
    titleRow.append(
      el('strong', heading),
      el('span', kinds[scan.document_kind] || scan.document_kind || 'Invoice', 'pill'),
      el('span', `${scan.provider}:${scan.model}`, `pill ${String(scan.provider || '').startsWith('local_ocr') ? 'provisional' : 'reconciled'}`)
    );
    const metaBits = [
      scan.document_id ? `Doc ${scan.document_id}` : '',
      scan.document_date ? `Date ${scan.document_date}` : '',
      scan.issuer_gstin ? `GSTIN ${scan.issuer_gstin}` : '',
      `${scan.item_count || 0} item(s)`,
      scan.invoice_total !== null && scan.invoice_total !== undefined ? `INR ${scan.invoice_total}` : '',
      scan.created_at ? `Saved ${scan.created_at}` : '',
    ].filter(Boolean);
    main.append(titleRow, el('p', metaBits.join(' | '), 'scan-row-meta'));

    const actions = el('div', undefined, 'file-controls');
    const inspectBtn = button('Inspect', () => inspectArchivedScan(scan.id), 'secondary');
    inspectBtn.setAttribute('aria-label', `Inspect scan ${scan.file_name}`);
    const stageBtn = button('Add to case', () => stageArchivedScanIntoCase(scan.id), 'secondary');
    stageBtn.setAttribute('aria-label', `Add scan ${scan.file_name} to case`);
    const delBtn = button('Delete', () => deleteArchivedScan(scan), 'text-button');
    delBtn.setAttribute('aria-label', `Delete scan ${scan.file_name}`);
    actions.append(inspectBtn, stageBtn, delBtn);
    li.append(main, actions);
    ul.append(li);
  }
  host.append(ul);
}

let scansRefreshInFlight = null;

async function refreshAiAndScans(options = {}) {
  if (scansRefreshInFlight && !options.manual) {
    return scansRefreshInFlight;
  }
  const runFetch = (async () => {
    try {
      const data = await api('/api/scans');
      storedScansCache = Array.isArray(data.scans) ? data.scans : [];
      renderAiStatus(data.llm);
      renderScanArchive();
      updateSubbarMeta();
      if (typeof refreshHistoryArchive === 'function') refreshHistoryArchive();
      if (options.manual) {
        opProgress.notify('Scan archive refreshed', `${storedScansCache.length} stored scan(s) loaded from SQLite.`, 'ok');
      }
    } catch (error) {
      if (options.manual) {
        opProgress.notify('Could not load scan archive', error.message, 'error');
      }
    } finally {
      if (scansRefreshInFlight === runFetch) scansRefreshInFlight = null;
    }
  })();
  scansRefreshInFlight = runFetch;
  return runFetch;
}

async function probeAiProviders() {
  const optDlg = get('#options-dialog');
  if (optDlg && optDlg.open) optDlg.close();
  if (activeView !== 'all' && activeView !== 'scans') {
    setActiveView('scans', { scrollTarget: '#ai-scans' });
  }
  const host = get('#ai-probe-results');
  opProgress.start(
    'Probing configured AI providers',
    [{ id: 'probe', text: 'Querying live model catalogs and ranking Vision/Text models' }],
    'Pinging configured API keys and discovering models...'
  );
  opProgress.step('probe', 'run', undefined, 40);
  try {
    const res = await api('/api/llm/probe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    const providers = Array.isArray(res.providers) ? res.providers : [];
    if (host) {
      host.hidden = false;
      host.replaceChildren();
      if (!providers.length) {
        host.append(el('p', 'No external LLM API keys configured in .env. Local two-pass RapidOCR + e-invoice QR is active and ready.', 'small'));
      } else {
        host.append(el('p', `Live provider probe: ${res.healthy_count}/${res.configured_count} provider(s) healthy.`, 'small'));
        host.append(dataTable(
          ['Provider', 'Status', 'Models', 'Top Vision model', 'Top Text model', 'Latency'],
          providers.map((p) => ({
            cells: [
              `${p.name} (${p.provider})`,
              el('span', p.ok ? 'Online' : 'Error', `pill ${p.ok ? 'reconciled' : 'held'}`),
              String(p.total_models || 0),
              p.selected_vision || (p.error ? p.error : '-'),
              p.selected_text || '-',
              `${p.latency_ms} ms`,
            ],
          })),
          'Live AI provider probe results'
        ));
      }
    }
    await refreshAiAndScans();
    const summary = providers.length
      ? `${res.healthy_count}/${res.configured_count} configured LLM provider(s) online.`
      : '0 external LLM keys configured; local two-pass RapidOCR is online.';
    const stateLevel = (!providers.length || res.healthy_count === res.configured_count) ? 'ok' : (res.healthy_count > 0 ? 'warn' : 'error');
    opProgress.step('probe', stateLevel === 'error' ? 'fail' : stateLevel, summary, 100);
    opProgress.finish(stateLevel, summary, 'AI provider check complete', summary);
  } catch (error) {
    opProgress.step('probe', 'fail', error.message);
    opProgress.finish('error', error.message, 'AI provider probe failed', error.message);
  }
}

async function runVaultAudit() {
  const optDlg = get('#options-dialog');
  if (optDlg && optDlg.open) optDlg.close();
  opProgress.start(
    'Running SQLite Vault SHA-256 audit',
    [{ id: 'audit', text: 'Recomputing version seals, raw blob hashes and hash-chained audit log' }],
    'Verifying cryptographic integrity of local SQLite vault...'
  );
  opProgress.step('audit', 'run', undefined, 45);
  try {
    const health = await api('/api/vault/health');
    await refreshVaultHealth();
    if (health.ok) {
      const msg = `Intact: ${health.versions_checked} sealed version(s), ${health.blobs_checked ?? 0} blob(s), ${health.audit_entries} hash-chained audit entries verified.`;
      opProgress.step('audit', 'ok', msg, 100);
      opProgress.finish('ok', msg, 'Vault SHA-256 audit passed', msg);
    } else {
      const msg = `Integrity issues detected (${health.problems.length}): ${health.problems.join('; ')}`;
      opProgress.step('audit', 'fail', msg, 100);
      opProgress.finish('error', msg, 'Vault audit found issues', msg);
    }
  } catch (error) {
    opProgress.step('audit', 'fail', error.message);
    opProgress.finish('error', error.message, 'Vault audit failed', error.message);
  }
}

function openOptionsDialog() {
  const dlg = get('#options-dialog');
  if (!dlg) return;
  syncPrefsControls();
  syncMenuSectionCards();
  loadProviderList();
  displayGpsData(loadGpsData());
  if (typeof dlg.showModal === 'function') {
    if (!dlg.open) dlg.showModal();
  } else {
    dlg.setAttribute('open', '');
  }
}

sourceDialog.addEventListener('close', () => {
  get('#source-title').textContent = 'Original source';
  get('#source-download').hidden = false;
});

for (const btn of document.querySelectorAll('.nav-tab[data-view], .m-nav-btn[data-view]')) {
  btn.addEventListener('click', () => setActiveView(btn.dataset.view));
}
get('#brand-home')?.addEventListener('click', (event) => {
  event.preventDefault();
  setActiveView('all');
});
get('#ai-engine-pill')?.addEventListener('click', () => setActiveView('scans', { scrollTarget: '#ai-scans' }));
get('#options-menu-btn')?.addEventListener('click', openOptionsDialog);
get('#m-nav-more-btn')?.addEventListener('click', openOptionsDialog);

// Export dropdown toggle
const exportMenuBtn = get('#export-menu-btn');
const exportDropdown = get('#export-dropdown-menu');
if (exportMenuBtn && exportDropdown) {
  exportMenuBtn.addEventListener('click', () => {
    exportDropdown.hidden = !exportDropdown.hidden;
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.export-dropdown')) exportDropdown.hidden = true;
  });
  for (const opt of exportDropdown.querySelectorAll('.export-opt')) {
    opt.addEventListener('click', () => { exportDropdown.hidden = true; });
  }
}

get('#cmd-start-blank')?.addEventListener('click', () => {
  if (state.busy) return;
  if (activeView !== 'all' && activeView !== 'claim') setActiveView('claim', { scroll: false });
  get('#new-case')?.click();
  opProgress.notify('Blank case ready', 'Add or scan invoices to start a new stock reconciliation.', 'info');
});
get('#cmd-sample-case')?.addEventListener('click', async () => {
  if (state.busy) return;
  if (activeView !== 'all' && activeView !== 'claim') setActiveView('claim', { scroll: false });
  await loadDemo();
});
get('#cmd-jump-verify')?.addEventListener('click', () => {
  if (activeView !== 'all' && activeView !== 'vault') setActiveView('vault', { scroll: false });
  get('#verify-section')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  get('#verify-file')?.focus();
});
get('#cmd-audit-vault')?.addEventListener('click', runVaultAudit);
get('#cmd-probe-ai')?.addEventListener('click', probeAiProviders);
get('#cmd-history-rag')?.addEventListener('click', () => setActiveView('history', { scrollTarget: '#history-rag' }));
get('#cmd-privacy-center')?.addEventListener('click', () => setActiveView('privacy', { scrollTarget: '#privacy-dpdp' }));
for (const card of document.querySelectorAll('#menu-section-grid [data-menu-view]')) {
  card.addEventListener('click', () => {
    const optDlg = get('#options-dialog');
    if (optDlg && optDlg.open) optDlg.close();
    setActiveView(card.dataset.menuView);
  });
}

/* --- Privacy, DPDP Compliance & PII Redaction Center --- */

const SAMPLE_PII_VECTOR = [
  'Supplier: Shree Kirana Wholesale, GSTIN 27ABCDE1234F1Z5, PAN ABCDE1234F',
  'Owner ID: Aadhaar 1234 5678 9012 / VID 9876-5432-1098-7654',
  'Bank: IFSC HDFC0001234, A/c No: 50100234987612, UPI kirana.pay@paytm',
  'Contact: billing@shreekirana.in, Mobile +91 98765 43210, Hindi \u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966, STD 0124-4567890',
  'Counted line: Inv VG-2048 | Date 2026-11-16 | SKU TEA-250 Cardamom Tea 250 g | 10 cartons x 12 packs',
].join('\n');

let privacyOverviewCache = null;
let privacyRefreshInFlight = null;

function formatByteSize(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

async function withdrawPrivacyConsent(consent) {
  if (state.busy) return;
  const shareNote = consent.active_shares > 0
    ? ` This will immediately revoke ${consent.active_shares} active surveyor review link(s).`
    : '';
  if (!window.confirm(`Withdraw DPDP consent "${consent.purpose}" for ${consent.subject_label}?${shareNote}`)) {
    return;
  }
  try {
    const res = await api('/api/privacy/withdraw-consent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject_id: consent.subject_id, consent_id: consent.id }),
    });
    const detail = res.revoked_shares > 0
      ? `Withdrew ${consent.purpose} and atomically revoked ${res.revoked_shares} active share link(s).`
      : `Withdrew ${consent.purpose} consent.`;
    showNotice(detail);
    opProgress.finish('ok', detail, 'DPDP consent withdrawn', detail);
    await refreshPrivacyCenter();
    await refreshCases();
    if (state.caseId && state.caseId === consent.subject_id) {
      await openCase(state.caseId);
    }
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not withdraw consent', error.message, 'error');
  }
}

function renderPrivacyCenter(data) {
  privacyOverviewCache = data;
  const res = data.residency || {};
  const cnt = data.counts || {};
  const llmC = data.cloud_llm_consent || { allowed: true, state: 'ready_until_withdrawn' };

  const statRes = get('#dpdp-stat-residency');
  if (statRes) {
    statRes.textContent = `Local SQLite (${res.db_file || 'stockproof.sqlite3'}, ${formatByteSize(res.db_bytes)})`;
  }
  const statCon = get('#dpdp-stat-consents');
  if (statCon) {
    statCon.textContent = `${cnt.active_consents || 0} active / ${cnt.withdrawn_consents || 0} withdrawn`;
  }
  const statShares = get('#dpdp-stat-shares');
  if (statShares) {
    statShares.textContent = `${cnt.active_shares || 0} active (${cnt.masked_active_shares || 0} PII-masked) / ${cnt.inactive_shares || 0} closed`;
  }
  const statLlm = get('#dpdp-stat-llm');
  if (statLlm) {
    statLlm.textContent = llmC.allowed
      ? (llmC.state === 'granted' ? 'Explicitly granted (Zero-retention)' : 'Permitted (Zero-retention headers)')
      : 'Withdrawn (100% Offline OCR enforced)';
  }

  const llmPill = get('#dpdp-llm-consent-pill');
  if (llmPill) {
    llmPill.textContent = llmC.allowed
      ? (llmC.state === 'granted' ? 'Consent active' : 'Zero-retention active')
      : 'Withdrawn - Offline only';
    llmPill.className = `pill ${llmC.allowed ? 'reconciled' : 'held'}`;
  }

  const storagePill = get('#dpdp-storage-pill');
  if (storagePill) {
    storagePill.textContent = res.secure_delete_pragma ? 'PRAGMA secure_delete = ON' : 'SQLite local';
    storagePill.className = `pill ${res.secure_delete_pragma ? 'reconciled' : 'provisional'}`;
  }

  const storageSum = get('#dpdp-storage-summary');
  if (storageSum) {
    storageSum.textContent = `On-device footprint: ${cnt.cases || 0} saved case(s), ${cnt.sealed_versions || 0} sealed version(s), ${cnt.shops || 0} shop(s), ${cnt.ledger_entries || 0} ledger document(s), ${cnt.stored_scans || 0} stored scan(s), ${cnt.stored_blobs || 0} content-addressed blob(s) (${formatByteSize(cnt.blob_bytes)}), ${res.audit_entries || 0} hash-chained content-free audit entries (${res.audit_chain_intact ? 'chain verified' : 'check needed'}).`;
  }

  const sealIn = get('#dpdp-seal-input');
  if (sealIn && !sealIn.value.trim()) {
    sealIn.value = data.latest_seal || '0'.repeat(64);
  }

  const consentsHost = get('#dpdp-consents-body');
  if (consentsHost) {
    consentsHost.replaceChildren();
    const consents = Array.isArray(data.consents) ? data.consents : [];
    if (!consents.length) {
      consentsHost.append(el('p', 'No explicit consent records stored yet. Issue a surveyor link or click Record explicit LLM consent above to log an audited entry.', 'empty'));
    } else {
      consentsHost.append(dataTable(
        ['Purpose', 'Subject', 'Notice', 'Status', 'Granted (UTC)', 'Action'],
        consents.map((c) => {
          const badge = el(
            'span',
            c.state === 'active'
              ? (c.active_shares > 0 ? `Active (${c.active_shares} link)` : 'Active')
              : 'Withdrawn',
            `pill ${c.state === 'active' ? 'reconciled' : 'held'}`
          );
          const act = c.state === 'active'
            ? button('Withdraw', () => withdrawPrivacyConsent(c), 'text-button')
            : el('span', c.withdrawn_at || '-', 'small');
          return {
            cells: [
              c.purpose,
              c.subject_label,
              c.notice_version,
              badge,
              c.granted_at,
              act,
            ],
          };
        }),
        'DPDP purpose consent ledger'
      ));
    }
  }
}

async function refreshPrivacyCenter(options = {}) {
  if (privacyRefreshInFlight && !options.manual) {
    return privacyRefreshInFlight;
  }
  const runFetch = (async () => {
    try {
      const data = await api('/api/privacy/overview');
      renderPrivacyCenter(data);
      if (options.manual) {
        opProgress.notify('DPDP posture refreshed', 'Verified local SQLite residency, consent ledger, and active share links.', 'ok');
      }
    } catch (error) {
      if (options.manual) {
        opProgress.notify('Could not refresh DPDP posture', error.message, 'error');
      }
    } finally {
      if (privacyRefreshInFlight === runFetch) privacyRefreshInFlight = null;
    }
  })();
  privacyRefreshInFlight = runFetch;
  return runFetch;
}

async function updateWorkspaceLlmConsent(grant) {
  try {
    await api('/api/privacy/llm-consent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ grant: Boolean(grant) }),
    });
    prefs.allowLlm = Boolean(grant);
    savePrefs();
    syncPrefsControls();
    renderAiStatus(llmRouterStatus);
    await refreshPrivacyCenter();
    const msg = grant
      ? 'Recorded explicit DPDP consent (cloud_llm_extraction) with zero-retention headers.'
      : 'Withdrew external LLM consent. Server now enforces 100% offline RapidOCR + ZBar QR for all scans.';
    showNotice(msg);
    opProgress.notify(grant ? 'LLM scan consent recorded' : 'LLM consent withdrawn', msg, 'ok');
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Consent update failed', error.message, 'error');
  }
}

async function runRedactionPreview() {
  const input = get('#dpdp-redact-input');
  const outBox = get('#dpdp-redact-output');
  if (!input || !outBox) return;
  const text = input.value;
  try {
    const res = await api('/api/privacy/redact-preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    outBox.hidden = false;
    outBox.replaceChildren();
    outBox.append(
      el('strong', `Masked ${res.total_masked} personal/tax/banking identifier(s) while preserving stock quantities, SKUs and dates:`),
      el('pre', res.redacted_text || '(empty)')
    );
    const counts = res.counts || {};
    const tagRow = el('div', undefined, 'dpdp-tag-row');
    const entries = Object.entries(counts);
    if (entries.length) {
      for (const [cat, count] of entries) {
        tagRow.append(el('span', `${cat.toUpperCase()}: ${count} masked`, 'pill reconciled'));
      }
    } else {
      tagRow.append(el('span', '0 PII tokens detected in sample', 'pill'));
    }
    outBox.append(tagRow);
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Redaction test failed', error.message, 'error');
  }
}

async function probeSealRegistryZeroLeak() {
  const input = get('#dpdp-seal-input');
  const out = get('#dpdp-seal-output');
  if (!input || !out) return;
  const seal = input.value.trim().toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(seal)) {
    const msg = 'Enter a 64-character lowercase hexadecimal SHA-256 seal.';
    showNotice(msg, true);
    opProgress.notify('Invalid seal format', msg, 'warn');
    return;
  }
  try {
    const res = await api(`/verify/${seal}`);
    out.hidden = false;
    out.textContent = `GET /verify/${seal}\n` + JSON.stringify(res, null, 2);
  } catch (error) {
    out.hidden = false;
    out.textContent = `Error: ${error.message}`;
  }
}

async function revokeAllSurveyorShares() {
  if (!window.confirm('Withdraw all active claim_evidence_share consents and immediately revoke every active surveyor link across this vault?')) {
    return;
  }
  try {
    const res = await api('/api/privacy/revoke-all-shares', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    const msg = `Revoked ${res.revoked_shares} surveyor link(s) and withdrew ${res.withdrawn_consents} sharing consent(s).`;
    showNotice(msg);
    opProgress.finish('ok', msg, 'All surveyor shares revoked', msg);
    await refreshPrivacyCenter();
    await refreshCases();
    if (state.caseId) await openCase(state.caseId);
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not revoke shares', error.message, 'error');
  }
}

async function purgeAllStoredScans() {
  if (!window.confirm('Purge all stored camera scan records from scan_extractions, prune unreferenced image blobs, and compact SQLite pages? Sealed cases are not affected.')) {
    return;
  }
  try {
    const res = await api('/api/privacy/purge-scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    const msg = `Purged ${res.purged_scans} stored scan(s), zeroed ${res.pruned_blobs} unreferenced blob(s), and compacted SQLite disk pages.`;
    showNotice(msg);
    opProgress.finish('ok', msg, 'Scan archive purged', msg);
    await refreshAiAndScans();
    await refreshPrivacyCenter();
    await refreshVaultHealth();
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not purge scans', error.message, 'error');
  }
}

async function eraseEntireLocalVault() {
  const confirmIn = get('#dpdp-erase-confirm-input');
  const phrase = (confirmIn?.value || '').trim();
  if (phrase !== 'ERASE LOCAL VAULT') {
    showNotice('Type exact phrase ERASE LOCAL VAULT first.', true);
    return;
  }
  if (!window.confirm('Permanently erase ALL saved cases, sealed versions, shares, shops, ledger entries, scans, consents, and blobs from this local SQLite vault? This cannot be undone.')) {
    return;
  }
  try {
    const res = await api('/api/privacy/erase-all', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: phrase, double_confirm: true }),
    });
    if (confirmIn) confirmIn.value = '';
    const btn = get('#dpdp-erase-vault-btn');
    if (btn) btn.disabled = true;
    get('#history').hidden = true;
    state.caseId = null;
    state.saved = null;
    renderSeal();
    const msg = `Erased ${res.cases_erased} case(s), ${res.shops_erased} shop(s), ${res.scans_erased} scan(s), ${res.shares_erased} share(s), and ${res.blobs_erased} blob(s) with secure_delete + VACUUM.`;
    showNotice(msg);
    opProgress.finish('ok', msg, 'Local vault erased', msg);
    await refreshCases();
    await refreshAiAndScans();
    await refreshPrivacyCenter();
    if (typeof window.initDashboard === 'function') window.initDashboard();
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Vault erasure failed', error.message, 'error');
  }
}

function downloadDpdpRegister() {
  const payload = {
    exported_at: new Date().toISOString(),
    product: 'StockProof Local Evidence Suite',
    framework: 'India Digital Personal Data Protection (DPDP) Act 2023 & MeitY DPDP Rules 2025',
    overview: privacyOverviewCache,
    llm_router: llmRouterStatus,
  };
  const day = new Date().toISOString().slice(0, 10);
  saveBlob(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }), `stockproof-dpdp-register-${day}.json`);
  opProgress.notify('DPDP register exported', `Saved stockproof-dpdp-register-${day}.json`, 'ok');
}

const redactInputEl = get('#dpdp-redact-input');
if (redactInputEl && !redactInputEl.value) {
  redactInputEl.value = SAMPLE_PII_VECTOR;
}

get('#dpdp-refresh-btn')?.addEventListener('click', () => refreshPrivacyCenter({ manual: true }));
get('#dpdp-export-register-btn')?.addEventListener('click', downloadDpdpRegister);
get('#dpdp-revoke-all-btn')?.addEventListener('click', revokeAllSurveyorShares);
get('#dpdp-erase-shares-btn')?.addEventListener('click', revokeAllSurveyorShares);
get('#dpdp-purge-scans-btn')?.addEventListener('click', purgeAllStoredScans);
get('#dpdp-grant-llm-btn')?.addEventListener('click', () => updateWorkspaceLlmConsent(true));
get('#dpdp-withdraw-llm-btn')?.addEventListener('click', () => updateWorkspaceLlmConsent(false));
get('#dpdp-redact-run-btn')?.addEventListener('click', runRedactionPreview);
get('#dpdp-redact-sample-btn')?.addEventListener('click', () => {
  if (redactInputEl) redactInputEl.value = SAMPLE_PII_VECTOR;
  runRedactionPreview();
});
get('#dpdp-seal-probe-btn')?.addEventListener('click', probeSealRegistryZeroLeak);
get('#dpdp-erase-confirm-input')?.addEventListener('input', (event) => {
  const btn = get('#dpdp-erase-vault-btn');
  if (btn) btn.disabled = event.target.value.trim() !== 'ERASE LOCAL VAULT';
});
get('#dpdp-erase-vault-btn')?.addEventListener('click', eraseEntireLocalVault);

/* --- Multilingual AI Copilot Chat, Hands-Free Voice (Mic + Speaker), and Inline AI Briefs --- */

const chatHistory = [];
let chatBusy = false;

function currentLangCode() {
  return window.StockProofI18n ? window.StockProofI18n.getLanguage() : 'en-IN';
}

function renderInlineBriefBox(hostEl, data) {
  if (!hostEl) return;
  hostEl.hidden = false;
  hostEl.replaceChildren();
  if (data.rtl) hostEl.setAttribute('dir', 'rtl');
  else hostEl.removeAttribute('dir');
  const head = el('div', undefined, 'ai-inline-head');
  const engineTag = el('span', `${data.native_name || data.language} / ${data.provider}:${data.model}`, 'pill reconciled');
  const controls = el('div', undefined, 'source-actions');
  const listenLabel = window.StockProofI18n ? window.StockProofI18n.t('chat_listen', 'Listen') : 'Listen';
  const listenBtn = button(listenLabel, () => {
    if (window.StockProofVoice) window.StockProofVoice.speak(data.reply, data.language);
  }, 'secondary');
  const stopBtn = button('Stop', () => {
    if (window.StockProofVoice) window.StockProofVoice.stopSpeaking();
  }, 'text-button');
  const closeBtn = button('Hide', () => {
    if (window.StockProofVoice) window.StockProofVoice.stopSpeaking();
    hostEl.hidden = true;
  }, 'text-button');
  controls.append(listenBtn, stopBtn, closeBtn);
  head.append(engineTag, controls);
  const body = el('div', data.reply || '', 'ai-inline-text');
  hostEl.append(head, body);
}

async function requestInlineAiBrief(mode, hostEl, opts = {}) {
  if (!hostEl) return null;
  hostEl.hidden = false;
  hostEl.replaceChildren(el('p', 'Generating grounded AI briefing in your selected language...', 'small'));
  const lang = currentLangCode();
  try {
    const res = await api('/api/llm/assist', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode,
        language: lang,
        allow_llm: Boolean(prefs.allowLlm),
        sku: opts.sku || state.sku || '',
        report: state.report,
        active_case_title: get('#case-title')?.value || get('#case-label')?.textContent || '',
        extra: opts.extra || null,
      }),
    });
    renderInlineBriefBox(hostEl, res);
    if (opts.autoSpeak && window.StockProofVoice) {
      window.StockProofVoice.speak(res.reply, res.language || lang);
    }
    return res;
  } catch (error) {
    hostEl.replaceChildren(el('p', `AI summary failed: ${error.message}`, 'small'));
    opProgress.notify('AI briefing failed', error.message, 'error');
    return null;
  }
}

window.StockProofRequestAiBrief = requestInlineAiBrief;

function runGroundedChatAction(act) {
  if (!act || typeof act !== 'object') return;
  const dlg = get('#ai-chat-dialog');
  if (dlg && dlg.open) dlg.close();
  if (act.type === 'set_view' && act.view) {
    setActiveView(act.view);
    return;
  }
  if (act.type === 'open_review_tab') {
    if (activeView !== 'all' && activeView !== 'claim') setActiveView('claim', { scroll: false });
    state.section = 'review';
    if (state.report) renderReport();
    get('#report')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  if (act.type === 'select_sku' && act.sku) {
    if (activeView !== 'all' && activeView !== 'claim') setActiveView('claim', { scroll: false });
    state.sku = act.sku;
    if (state.report) renderReport();
    get('#evidence')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  if (act.type === 'inspect_history' && act.file_hash) {
    inspectHistoryItem(act.file_hash);
  }
}

function appendChatMessage(role, content, meta = {}) {
  const feed = get('#chat-messages');
  if (!feed) return;
  const card = el('div', undefined, `chat-msg ${role === 'user' ? 'chat-msg-user' : 'chat-msg-ai'}`);
  if (meta.rtl) card.setAttribute('dir', 'rtl');
  if (role === 'assistant') {
    const head = el('div', undefined, 'chat-msg-head');
    const provLabel = meta.provider ? `${meta.native_name || meta.language} / ${meta.provider}:${meta.model}` : (meta.language || 'AI Copilot');
    head.append(el('span', provLabel));
    const speakLabel = window.StockProofI18n ? window.StockProofI18n.t('chat_listen', 'Listen') : 'Listen';
    const speakBtn = button(speakLabel, () => {
      if (window.StockProofVoice) window.StockProofVoice.speak(content, meta.language || currentLangCode());
    }, 'text-button');
    head.append(speakBtn);
    card.append(head);
  }
  card.append(el('div', content));
  if (role === 'assistant' && Array.isArray(meta.citations) && meta.citations.length) {
    const citeRow = el('div', undefined, 'chat-citations-row');
    for (const cite of meta.citations.slice(0, 4)) {
      citeRow.append(buildRagCitationCard(cite, { compact: true }));
    }
    card.append(citeRow);
  }
  if (role === 'assistant' && Array.isArray(meta.actions) && meta.actions.length) {
    const actRow = el('div', undefined, 'chat-msg-actions');
    for (const act of meta.actions) {
      actRow.append(button(act.label, () => runGroundedChatAction(act), 'ai-query-chip'));
    }
    card.append(actRow);
  }
  feed.append(card);
  feed.scrollTop = feed.scrollHeight;
}

function ensureChatWelcome() {
  const feed = get('#chat-messages');
  if (!feed || feed.childElementCount > 0) return;
  const langInfo = window.StockProofI18n ? window.StockProofI18n.getLangInfo() : { code: 'en-IN', name: 'English (India)' };
  appendChatMessage(
    'assistant',
    `Ready in ${langInfo.name}. Tap Mic to speak without typing, or tap any prompt chip above to fetch all stock balances, items needing review, saved cases, camera scans, and shop insurance cover checks.`,
    { language: langInfo.code, native_name: langInfo.label, provider: 'StockProof', model: 'Voice-Copilot' }
  );
}

function openAiChatDialog({ startMic = false, focusInput = true } = {}) {
  const dlg = get('#ai-chat-dialog');
  if (!dlg) return;
  ensureChatWelcome();
  if (typeof dlg.showModal === 'function') {
    if (!dlg.open) dlg.showModal();
  } else {
    dlg.setAttribute('open', '');
  }
  if (startMic) {
    const autoSpeak = get('#chat-auto-speak');
    if (autoSpeak) autoSpeak.checked = true;
    startVoiceChatCapture();
  } else if (focusInput && window.innerWidth > 768) {
    get('#chat-input')?.focus();
  }
}

async function askAiCopilot(questionText, { fromVoice = false, forceOpen = true } = {}) {
  const cleanQ = String(questionText || '').trim();
  if (!cleanQ || chatBusy) return null;
  if (forceOpen) openAiChatDialog({ startMic: false, focusInput: false });
  chatBusy = true;
  const sendBtn = get('#chat-send-btn');
  if (sendBtn) sendBtn.disabled = true;
  const statusPill = get('#chat-voice-status');
  const lang = currentLangCode();
  if (statusPill) {
    statusPill.textContent = 'Fetching results...';
    statusPill.className = 'pill provisional';
  }
  appendChatMessage('user', cleanQ);
  try {
    const res = await api('/api/llm/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question: cleanQ,
        language: lang,
        history: chatHistory.slice(-10),
        allow_llm: Boolean(prefs.allowLlm),
        report: state.report,
        active_case_title: get('#case-title')?.value || get('#case-label')?.textContent || '',
      }),
    });
    chatHistory.push({ role: 'user', content: cleanQ }, { role: 'assistant', content: res.reply });
    while (chatHistory.length > 16) chatHistory.shift();
    appendChatMessage('assistant', res.reply, res);
    if (statusPill) {
      statusPill.textContent = `Answered (${res.native_name || res.language})`;
      statusPill.className = 'pill reconciled';
    }
    const shouldSpeak = fromVoice || Boolean(get('#chat-auto-speak')?.checked);
    if (shouldSpeak && window.StockProofVoice) {
      window.StockProofVoice.speak(res.reply, res.language || lang);
    }
    return res;
  } catch (error) {
    appendChatMessage('assistant', `Error: ${error.message}`, { language: lang });
    if (statusPill) {
      statusPill.textContent = 'Query failed';
      statusPill.className = 'pill held';
    }
    opProgress.notify('AI query failed', error.message, 'error');
    return null;
  } finally {
    chatBusy = false;
    if (sendBtn) sendBtn.disabled = false;
  }
}

function setMicButtonsListening(listening) {
  for (const sel of ['#topbar-mic-btn', '#voice-bar-mic-btn', '#chat-mic-btn', '#rag-mic-btn']) {
    const btn = get(sel);
    if (btn) btn.classList.toggle('is-listening', Boolean(listening));
  }
  const statusPill = get('#chat-voice-status');
  if (statusPill) {
    if (listening) {
      const msg = window.StockProofI18n ? window.StockProofI18n.t('chat_listening', 'Listening... speak now') : 'Listening... speak now';
      statusPill.textContent = msg;
      statusPill.className = 'pill held';
    } else if (statusPill.textContent.includes('Listening') || statusPill.textContent.includes('...')) {
      statusPill.textContent = 'Voice ready';
      statusPill.className = 'pill';
    }
  }
}

function startVoiceChatCapture() {
  if (!window.StockProofVoice) return;
  const dlg = get('#ai-chat-dialog');
  if (dlg && !dlg.open) openAiChatDialog({ startMic: false });
  const autoSpeak = get('#chat-auto-speak');
  if (autoSpeak) autoSpeak.checked = true;
  const input = get('#chat-input');
  window.StockProofVoice.startListening({
    langCode: currentLangCode(),
    onState: (listening) => setMicButtonsListening(listening),
    onInterim: (interim) => {
      if (input) input.value = interim;
    },
    onResult: (transcript) => {
      if (input) input.value = '';
      askAiCopilot(transcript, { fromVoice: true, forceOpen: true });
    },
    onError: (errMsg) => {
      opProgress.notify('Voice input unavailable', errMsg, 'warn');
      const statusPill = get('#chat-voice-status');
      if (statusPill) {
        statusPill.textContent = 'Tap a prompt chip or type';
        statusPill.className = 'pill provisional';
      }
    },
  });
}

if (window.StockProofI18n) {
  for (const sel of document.querySelectorAll('.sp-lang-select')) {
    window.StockProofI18n.populateSelect(sel);
    sel.addEventListener('change', (event) => {
      const chosen = window.StockProofI18n.setLanguage(event.target.value);
      const info = window.StockProofI18n.getLangInfo(chosen);
      opProgress.notify('Language updated', `${info.name} (${info.label}) active for UI, AI Chat, Mic and Speaker.`, 'info');
    });
  }
  window.StockProofI18n.applyDomTranslations();
  window.StockProofI18n.onChange(() => {
    if (state.report && !state.dirty) renderReport();
  });
}

if (window.StockProofVoice) {
  window.StockProofVoice.onSpeakState((speaking) => {
    for (const sel of ['#voice-bar-stop-btn', '#chat-stop-tts-btn']) {
      const btn = get(sel);
      if (btn) btn.hidden = !speaking;
    }
  });
}

get('#topbar-chat-btn')?.addEventListener('click', () => openAiChatDialog({ startMic: false }));
get('#voice-bar-chat-btn')?.addEventListener('click', () => openAiChatDialog({ startMic: false }));
get('#topbar-mic-btn')?.addEventListener('click', () => openAiChatDialog({ startMic: true }));
get('#voice-bar-mic-btn')?.addEventListener('click', () => openAiChatDialog({ startMic: true }));
get('#chat-mic-btn')?.addEventListener('click', startVoiceChatCapture);

get('#voice-bar-speak-btn')?.addEventListener('click', async () => {
  const reportHost = get('#ai-report-brief');
  if (state.report && !state.dirty && reportHost) {
    if (activeView !== 'all' && activeView !== 'claim') setActiveView('claim', { scroll: false });
    await requestInlineAiBrief('explain_report', reportHost, { autoSpeak: true });
    reportHost.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } else {
    const q = get('#chip-fetch-vault')?.textContent || 'Summarize all saved cases, scans, and shops';
    await askAiCopilot(q, { fromVoice: true, forceOpen: true });
  }
});

for (const sel of ['#voice-bar-stop-btn', '#chat-stop-tts-btn']) {
  get(sel)?.addEventListener('click', () => {
    if (window.StockProofVoice) window.StockProofVoice.stopSpeaking();
  });
}

get('#ai-explain-report-btn')?.addEventListener('click', () => {
  if (!state.report || state.dirty) return;
  requestInlineAiBrief('explain_report', get('#ai-report-brief'), { autoSpeak: true });
});

get('#ai-summarize-scans-btn')?.addEventListener('click', () => {
  requestInlineAiBrief('summarize_scans', get('#ai-scans-brief'), { autoSpeak: true });
});

for (const id of ['#chip-fetch-stock', '#chip-fetch-review', '#chip-fetch-vault', '#chip-fetch-cover', '#chip-fetch-history', '#chip-fetch-privacy']) {
  get(id)?.addEventListener('click', (event) => {
    const q = event.currentTarget.textContent.trim();
    askAiCopilot(q, { fromVoice: false, forceOpen: true });
  });
}

for (const chip of document.querySelectorAll('.chat-quick-chip')) {
  chip.addEventListener('click', () => {
    askAiCopilot(chip.textContent.trim(), { fromVoice: false, forceOpen: true });
  });
}

get('#chat-form')?.addEventListener('submit', (event) => {
  event.preventDefault();
  const input = get('#chat-input');
  const q = (input?.value || '').trim();
  if (!q) return;
  if (input) input.value = '';
  askAiCopilot(q, { fromVoice: false, forceOpen: false });
});

get('#chat-clear-btn')?.addEventListener('click', () => {
  chatHistory.length = 0;
  if (window.StockProofVoice) window.StockProofVoice.stopSpeaking();
  const feed = get('#chat-messages');
  if (feed) feed.replaceChildren();
  ensureChatWelcome();
});

get('#chat-close-btn')?.addEventListener('click', () => {
  const dlg = get('#ai-chat-dialog');
  if (dlg && dlg.open) dlg.close();
});

get('#ai-chat-dialog')?.addEventListener('close', () => {
  if (window.StockProofVoice) window.StockProofVoice.stopListening();
  setMicButtonsListening(false);
});

get('#refresh-scans-btn')?.addEventListener('click', () => refreshAiAndScans({ manual: true }));
get('#probe-llm-btn')?.addEventListener('click', probeAiProviders);
get('#scan-search')?.addEventListener('input', renderScanArchive);
get('#case-title')?.addEventListener('input', updateSubbarMeta);

get('#auto-save-scan')?.addEventListener('change', (event) => {
  prefs.autoSaveScan = Boolean(event.target.checked);
  savePrefs();
  syncPrefsControls();
});
get('#opt-auto-save')?.addEventListener('change', (event) => {
  prefs.autoSaveScan = Boolean(event.target.checked);
  savePrefs();
  syncPrefsControls();
});
get('#opt-allow-llm')?.addEventListener('change', (event) => {
  prefs.allowLlm = Boolean(event.target.checked);
  savePrefs();
  syncPrefsControls();
  renderAiStatus(llmRouterStatus);
});
get('#opt-auto-reconcile')?.addEventListener('change', (event) => {
  prefs.autoReconcile = Boolean(event.target.checked);
  savePrefs();
  syncPrefsControls();
});
get('#opt-default-view')?.addEventListener('change', (event) => {
  prefs.defaultView = event.target.value || 'all';
  savePrefs();
  syncPrefsControls();
  setActiveView(prefs.defaultView, { scroll: false });
});
get('#opt-table-density')?.addEventListener('change', (event) => {
  prefs.tableDensity = event.target.value === 'compact' ? 'compact' : 'comfortable';
  savePrefs();
  syncPrefsControls();
});
get('#opt-show-subbar')?.addEventListener('change', (event) => {
  prefs.showSubbar = Boolean(event.target.checked);
  savePrefs();
  syncPrefsControls();
});
get('#opt-run-audit')?.addEventListener('click', runVaultAudit);
get('#opt-probe-llm')?.addEventListener('click', probeAiProviders);
get('#opt-open-chat')?.addEventListener('click', () => {
  const optDlg = get('#options-dialog');
  if (optDlg && optDlg.open) optDlg.close();
  openAiChatDialog({ startMic: false });
});

/* --- Unified Invoice & Photo History Archive + Hybrid Multilingual RAG Explorer --- */

let historyRefreshInFlight = null;
let ragBusy = false;

async function inspectHistoryItem(fileHash) {
  if (state.busy || !fileHash) return;
  const chatDlg = get('#ai-chat-dialog');
  if (chatDlg && chatDlg.open) chatDlg.close();
  try {
    const { item } = await api(`/api/history/item/${fileHash}`);
    if (!item) throw new Error('Historical record could not be loaded.');
    if (item.content) {
      const bytes = Uint8Array.from(atob(item.content), (ch) => ch.charCodeAt(0));
      openedSource = {
        name: item.file_name || `record-${fileHash.slice(0, 8)}`,
        blob: new Blob([bytes], { type: item.media_type || 'application/octet-stream' }),
      };
    } else {
      openedSource = null;
    }
    get('#source-title').textContent = item.is_photo ? 'Historical photo inspection' : 'Historical document inspection';
    const refParts = [
      item.file_name,
      kinds[item.document_kind] || item.document_kind,
      item.document_id ? `Doc ${item.document_id}` : '',
      item.document_date || '',
      formatByteSize(item.size_bytes),
    ].filter(Boolean);
    get('#source-reference').textContent = refParts.join(' / ');
    const body = get('#source-dialog-body');
    body.replaceChildren();

    if (openedSource && item.is_photo) {
      const wrap = el('div', undefined, 'source-preview-wrap');
      const frame = el('div', undefined, 'source-preview-frame');
      const img = el('img');
      img.alt = `Historical photo ${item.file_name}`;
      previewUrl = URL.createObjectURL(openedSource.blob);
      img.src = previewUrl;
      frame.append(img);
      wrap.append(frame);
      body.append(wrap);
    }

    const kv = el('dl', undefined, 'ai-kv');
    const metaPairs = [
      ['Supplier / Issuer', item.issuer || '-'],
      ['Supplier GSTIN', item.issuer_gstin || '-'],
      ['Document ID', item.document_id || '-'],
      ['Document date', item.document_date || '-'],
      ['Invoice total', item.invoice_total !== null && item.invoice_total !== undefined ? `INR ${item.invoice_total}` : '-'],
      ['Vault origins', (item.origins || []).join(' ; ') || 'Local vault'],
    ];
    for (const [k, v] of metaPairs) {
      const cell = el('div', undefined, 'ai-kv-item');
      cell.append(el('dt', k), el('dd', String(v)));
      kv.append(cell);
    }
    body.append(kv);

    const items = Array.isArray(item.items) ? item.items : [];
    if (items.length) {
      body.append(el('p', `Indexed stock & invoice items (${items.length}):`, 'small'));
      body.append(dataTable(
        ['Line', 'Item / SKU', 'Qty', 'Unit', 'Pack factor', 'Rate (INR)', 'Source excerpt'],
        items.map((it) => ({
          cells: [
            String(it.line || '-'),
            it.sku ? `${it.item} (${it.sku})` : (it.item || '-'),
            String(it.quantity || '-'),
            it.unit || '-',
            it.factor || '-',
            it.unit_cost || '-',
            it.excerpt || '-',
          ],
        })),
        'Historical record items'
      ));
    }

    if (item.ocr_text) {
      const ocrDetails = el('details', undefined, 'source');
      const sum = el('summary');
      sum.append(el('strong', 'Extracted OCR text'), el('span', 'Searchable in Hybrid RAG'));
      ocrDetails.append(sum, el('pre', item.ocr_text));
      body.append(ocrDetails);
    } else if (Array.isArray(item.excerpts) && item.excerpts.length) {
      const excDetails = el('details', undefined, 'source');
      const sum = el('summary');
      sum.append(el('strong', `Evidence excerpts (${item.excerpts.length})`), el('span', 'Searchable in Hybrid RAG'));
      excDetails.append(sum, el('pre', item.excerpts.join('\n')));
      body.append(excDetails);
    }

    body.append(el('p', `SHA-256: ${item.file_hash} / Last seen ${item.last_seen_at || '-'}`, 'small'));
    get('#source-download').hidden = !openedSource;
    sourceDialog.showModal();
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not inspect history item', error.message, 'error');
  }
}

async function stageHistoryItemIntoCase(fileHash) {
  if (state.busy || !fileHash) return;
  if (state.files.length >= 50) {
    const msg = 'This case already has 50 files. Remove a file or start a blank case first.';
    showNotice(msg, true);
    opProgress.notify('Case file limit reached', msg, 'error');
    return;
  }
  const stageKindMap = { opening: 'opening', invoice: 'invoice', sale: 'sale', return: 'return' };
  busy(true);
  try {
    const { item } = await api(`/api/history/item/${fileHash}`);
    if (!item || !item.content) throw new Error('Historical file binary is unavailable.');
    if (item.document_kind === 'gstr2b') {
      state.gstr2b = { name: item.file_name || 'gstr2b.csv', content: item.content };
      renderGstr2bStatus();
      changed(false);
      if (activeView === 'history') setActiveView('claim', { scroll: false });
      showNotice(`Attached historical GSTR-2B register "${item.file_name}" to the current case.`);
      opProgress.notify('Attached GSTR-2B to case', `${item.file_name} attached from archive.`, 'ok');
      busy(false);
      return;
    }
    const kind = stageKindMap[item.document_kind] || 'invoice';
    const detectedDate = item.document_date || '';
    state.files.push({
      id: ++sequence,
      name: item.file_name || `history-${fileHash.slice(0, 8)}`,
      kind,
      content: item.content,
      detectMethod: 'content',
      detectDetail: `Restored from Invoice & Photo History (${(item.origins || [])[0] || 'Vault'})`,
      detectedDate,
    });
    const startInput = get('#start');
    const endInput = get('#end');
    if (detectedDate) {
      if (startInput && !startInput.value) startInput.value = detectedDate;
      if (endInput && (!endInput.value || detectedDate > endInput.value)) endInput.value = detectedDate;
      if (startInput && startInput.value && detectedDate < startInput.value) startInput.value = detectedDate;
    }
    changed(false);
    renderFiles();
    if (activeView === 'history') setActiveView('claim', { scroll: false });
    showNotice(`Added historical ${item.is_photo ? 'photo' : 'document'} "${item.file_name}" to the current case.`);
    opProgress.notify('Added from history', `${item.file_name} staged into Case documents.`, 'ok');
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not add history item', error.message, 'error');
    busy(false);
    return;
  }
  busy(false);
  if (prefs.autoReconcile && Boolean(get('#start')?.value) && Boolean(get('#end')?.value)) {
    await run();
  }
}

function buildRagCitationCard(cite, { compact = false } = {}) {
  const card = el('article', undefined, 'rag-cite-card');
  const top = el('div', undefined, 'rag-cite-top');
  if (cite.is_photo && cite.blob_url) {
    const thumb = el('img', undefined, 'rag-cite-thumb');
    thumb.src = cite.blob_url;
    thumb.loading = 'lazy';
    thumb.alt = `Photo thumbnail for ${cite.file_name}`;
    thumb.addEventListener('click', () => inspectHistoryItem(cite.file_hash));
    top.append(thumb);
  } else {
    const ext = (cite.file_name || 'DOC').split('.').pop().slice(0, 4).toUpperCase();
    top.append(el('div', ext || 'DOC', 'rag-cite-badge'));
  }
  const meta = el('div', undefined, 'rag-cite-meta');
  const title = cite.document_id ? `${cite.document_id} (${cite.file_name})` : cite.file_name;
  meta.append(el('strong', title || 'Archived document'));
  const subBits = [
    kinds[cite.document_kind] || cite.document_kind,
    cite.is_photo ? 'Photo' : '',
    cite.document_date || '',
    cite.issuer || '',
    cite.invoice_total !== null && cite.invoice_total !== undefined ? `INR ${cite.invoice_total}` : '',
    typeof cite.score === 'number' ? `Match ${Math.round(cite.score * 100)}%` : '',
  ].filter(Boolean);
  meta.append(el('p', subBits.join(' / ')));
  if (!compact && Array.isArray(cite.origins) && cite.origins.length) {
    meta.append(el('p', cite.origins.join(' ; ')));
  }
  top.append(meta);
  card.append(top);

  if (!compact && Array.isArray(cite.snippets) && cite.snippets.length) {
    card.append(el('div', cite.snippets[0].slice(0, 210), 'rag-cite-snip'));
  }

  const actions = el('div', undefined, 'source-actions');
  const viewBtn = button(cite.is_photo ? 'View photo' : 'Inspect', () => inspectHistoryItem(cite.file_hash), 'secondary');
  viewBtn.setAttribute('aria-label', `Inspect historical record ${cite.file_name}`);
  const addBtn = button('Add to case', () => stageHistoryItemIntoCase(cite.file_hash), 'secondary');
  addBtn.setAttribute('aria-label', `Add historical record ${cite.file_name} to case`);
  actions.append(viewBtn, addBtn);
  if (!compact && cite.blob_url) {
    const dlLink = el('a', 'Download', 'text-button');
    dlLink.href = `${cite.blob_url}?download=1`;
    dlLink.setAttribute('download', cite.file_name || '');
    actions.append(dlLink);
  }
  card.append(actions);
  return card;
}

function renderHistoryArchive() {
  const summary = historyArchiveCache.summary || {
    total_documents: 0,
    total_photos: 0,
    total_invoices: 0,
    total_items_indexed: 0,
    total_rag_chunks: 0,
    total_bytes: 0,
  };
  const records = Array.isArray(historyArchiveCache.records) ? historyArchiveCache.records : [];

  const vendorSelect = get('#history-vendor-filter');
  if (vendorSelect && vendorSelect.options.length <= 1) {
    const vendors = [...new Set(records.map(r => r.issuer).filter(Boolean))].sort();
    vendors.forEach(v => { const o = document.createElement('option'); o.value = v.toLowerCase(); o.textContent = v; vendorSelect.append(o); });
  }

  const setTxt = (sel, val) => {
    const node = get(sel);
    if (node) node.textContent = String(val);
  };
  setTxt('#history-archive-pill', `${summary.total_documents} archived ${summary.total_documents === 1 ? 'record' : 'records'}`);
  setTxt('#hist-stat-docs', summary.total_documents);
  setTxt('#hist-stat-photos', summary.total_photos);
  setTxt('#hist-stat-invoices', summary.total_invoices);
  setTxt('#hist-stat-items', summary.total_items_indexed);
  setTxt('#hist-stat-chunks', summary.total_rag_chunks);
  setTxt('#hist-stat-bytes', formatByteSize(summary.total_bytes));

  // 1. Visual Photo Evidence Gallery
  const gallery = get('#history-photo-gallery');
  const photoRecords = records.filter((r) => r.is_photo);
  setTxt('#history-photo-count', `${photoRecords.length} ${photoRecords.length === 1 ? 'photo' : 'photos'}`);
  if (gallery) {
    gallery.replaceChildren();
    if (!photoRecords.length) {
      gallery.append(el('p', 'No invoice or return photos archived yet. Scan an invoice or save a case with PNG/JPEG photos to view thumbnails here.', 'empty'));
    } else {
      for (const rec of photoRecords.slice(0, 36)) {
        const pCard = el('article', undefined, 'photo-card');
        const thumbWrap = el('div', undefined, 'photo-thumb-wrap');
        const img = el('img');
        img.src = rec.blob_url;
        img.loading = 'lazy';
        img.alt = `Archived photo ${rec.file_name}`;
        thumbWrap.append(img);
        thumbWrap.addEventListener('click', () => inspectHistoryItem(rec.file_hash));

        const body = el('div', undefined, 'photo-card-body');
        body.append(el('strong', rec.document_id ? `${rec.document_id} (${rec.file_name})` : rec.file_name));
        const metaBits = [
          kinds[rec.document_kind] || rec.document_kind,
          rec.document_date || '',
          rec.issuer || '',
          rec.invoice_total !== null && rec.invoice_total !== undefined ? `INR ${rec.invoice_total}` : '',
          `${rec.item_count || 0} item(s)`,
        ].filter(Boolean);
        body.append(el('p', metaBits.join(' / ')));

        const actBar = el('div', undefined, 'photo-card-actions');
        const vBtn = button('View photo', () => inspectHistoryItem(rec.file_hash), 'secondary');
        vBtn.setAttribute('aria-label', `View photo ${rec.file_name}`);
        const sBtn = button('Add to case', () => stageHistoryItemIntoCase(rec.file_hash), 'secondary');
        sBtn.setAttribute('aria-label', `Add photo ${rec.file_name} to case`);
        actBar.append(vBtn, sBtn);
        pCard.append(thumbWrap, body, actBar);
        gallery.append(pCard);
      }
    }
  }

  // 2. Complete Filterable Invoice & Document Timeline
  const timelineHost = get('#history-timeline-list');
  if (!timelineHost) return;
  const q = (get('#history-filter-input')?.value || '').trim().toLowerCase();
  const originFilter = (get('#history-origin-filter')?.value || '').trim().toLowerCase();
  const kindFilter = (get('#history-kind-filter')?.value || '').trim().toLowerCase();
  const photosOnly = Boolean(get('#history-photos-toggle')?.checked);
  const dateFrom = get('#history-date-from')?.value || '';
  const dateTo = get('#history-date-to')?.value || '';
  const vendorFilter = (get('#history-vendor-filter')?.value || '').trim().toLowerCase();
  const amountFilter = get('#history-amount-filter')?.value || '';

  const filtered = records.filter((rec) => {
    if (photosOnly && !rec.is_photo) return false;
    if (kindFilter && String(rec.document_kind || '').toLowerCase() !== kindFilter) return false;
    if (originFilter && !(rec.origin_types || []).includes(originFilter)) return false;
    if (dateFrom && rec.document_date && rec.document_date < dateFrom) return false;
    if (dateTo && rec.document_date && rec.document_date > dateTo) return false;
    if (vendorFilter && (rec.issuer || '').toLowerCase() !== vendorFilter) return false;
    if (amountFilter) {
      const total = Number(rec.invoice_total) || 0;
      if (amountFilter === '0-1000' && total >= 1000) return false;
      if (amountFilter === '1000-5000' && (total < 1000 || total >= 5000)) return false;
      if (amountFilter === '5000-25000' && (total < 5000 || total >= 25000)) return false;
      if (amountFilter === '25000-100000' && (total < 25000 || total >= 100000)) return false;
      if (amountFilter === '100000+' && total < 100000) return false;
    }
    if (q) {
      const itemStr = (rec.items || []).map((it) => `${it.sku} ${it.item}`).join(' ');
      const hay = `${rec.file_name} ${rec.document_id} ${rec.issuer} ${rec.issuer_gstin} ${rec.document_date} ${(rec.origins || []).join(' ')} ${itemStr}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  setTxt('#history-timeline-count', `${filtered.length} ${filtered.length === 1 ? 'record' : 'records'}`);
  timelineHost.replaceChildren();
  if (!filtered.length) {
    timelineHost.append(el('p', records.length ? 'No historical documents match the active timeline filters.' : 'Save a case, upload shop ledger files, or scan an invoice photo to populate your history timeline.', 'empty'));
    return;
  }

  const ul = el('ul', undefined, 'scan-list');
  ul.setAttribute('aria-label', 'Historical invoices and photos');
  for (const rec of filtered.slice(0, 60)) {
    const li = el('li', undefined, 'scan-row');
    const main = el('div', undefined, 'scan-row-main');
    const titleRow = el('div', undefined, 'scan-row-title');
    const label = rec.issuer ? `${rec.issuer} (${rec.file_name})` : rec.file_name;
    titleRow.append(
      el('strong', label),
      el('span', kinds[rec.document_kind] || rec.document_kind || 'Doc', 'pill'),
      el('span', rec.is_photo ? 'Photo' : (rec.file_name.split('.').pop() || 'File').toUpperCase(), `pill ${rec.is_photo ? 'reconciled' : ''}`)
    );
    const metaBits = [
      rec.document_id ? `Doc ${rec.document_id}` : '',
      rec.document_date ? `Date ${rec.document_date}` : '',
      `${rec.item_count || 0} item(s)`,
      rec.invoice_total !== null && rec.invoice_total !== undefined ? `INR ${rec.invoice_total}` : '',
      formatByteSize(rec.size_bytes),
      `SHA ${rec.file_hash.slice(0, 10)}`,
      (rec.origins || []).join(' ; '),
    ].filter(Boolean);
    main.append(titleRow, el('p', metaBits.join(' | '), 'scan-row-meta'));

    const controls = el('div', undefined, 'file-controls');
    const inspBtn = button(rec.is_photo ? 'View photo' : 'Inspect', () => inspectHistoryItem(rec.file_hash), 'secondary');
    inspBtn.setAttribute('aria-label', `Inspect history ${rec.file_name}`);
    const stageBtn = button('Add to case', () => stageHistoryItemIntoCase(rec.file_hash), 'secondary');
    stageBtn.setAttribute('aria-label', `Add history ${rec.file_name} to case`);
    const dlLink = el('a', 'Download', 'text-button');
    dlLink.href = `${rec.blob_url}?download=1`;
    dlLink.setAttribute('download', rec.file_name || '');
    controls.append(inspBtn, stageBtn, dlLink);
    li.append(main, controls);
    ul.append(li);
  }
  timelineHost.append(ul);
}

async function refreshHistoryArchive(options = {}) {
  if (historyRefreshInFlight && !options.manual) {
    return historyRefreshInFlight;
  }
  const runFetch = (async () => {
    try {
      const data = await api('/api/history');
      historyArchiveCache = {
        summary: data.summary || null,
        records: Array.isArray(data.records) ? data.records : [],
      };
      renderHistoryArchive();
      updateSubbarMeta();
      if (options.manual) {
        const tot = historyArchiveCache.summary?.total_documents ?? historyArchiveCache.records.length;
        const ph = historyArchiveCache.summary?.total_photos ?? 0;
        opProgress.notify('Archive refreshed', `${tot} historical document(s) (${ph} photo(s)) indexed for RAG.`, 'ok');
      }
    } catch (error) {
      if (options.manual) {
        opProgress.notify('Could not load history archive', error.message, 'error');
      }
    } finally {
      if (historyRefreshInFlight === runFetch) historyRefreshInFlight = null;
    }
  })();
  historyRefreshInFlight = runFetch;
  return runFetch;
}

async function runHistoryRagQuery(questionText, { fromVoice = false } = {}) {
  const cleanQ = String(questionText || '').trim();
  if (!cleanQ || ragBusy) return null;
  ragBusy = true;
  const submitBtn = get('#rag-submit-btn');
  if (submitBtn) submitBtn.disabled = true;
  const box = get('#rag-answer-box');
  const briefHost = get('#rag-answer-brief');
  const citeGrid = get('#rag-citations-grid');
  const citeHead = get('#rag-citations-heading');
  if (box) box.hidden = false;
  if (briefHost) {
    briefHost.hidden = false;
    briefHost.replaceChildren(el('p', 'Running Hybrid BM25 + semantic trigram RAG over historical invoices and photos...', 'small'));
  }
  if (citeGrid) citeGrid.replaceChildren();

  const lang = currentLangCode();
  const kind = get('#rag-kind-filter')?.value || '';
  const photosOnly = Boolean(get('#rag-photos-only')?.checked);
  try {
    const res = await api('/api/rag/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question: cleanQ,
        language: lang,
        kind,
        photos_only: photosOnly,
        allow_llm: Boolean(prefs.allowLlm),
        top_k: 8,
      }),
    });
    renderInlineBriefBox(briefHost, res);
    const cites = Array.isArray(res.citations) ? res.citations : [];
    if (citeHead) {
      citeHead.textContent = `Grounded invoice and photo citations (${cites.length} matched across ${res.stats?.total_chunks_indexed ?? 0} RAG chunks)`;
    }
    if (citeGrid) {
      if (!cites.length) {
        citeGrid.append(el('p', 'No matching historical documents or photos were cited for this query.', 'small'));
      } else {
        for (const cite of cites) {
          citeGrid.append(buildRagCitationCard(cite));
        }
      }
    }
    if ((fromVoice || Boolean(get('#chat-auto-speak')?.checked)) && window.StockProofVoice) {
      window.StockProofVoice.speak(res.reply, res.language || lang);
    }
    return res;
  } catch (error) {
    if (briefHost) {
      briefHost.replaceChildren(el('p', `RAG search failed: ${error.message}`, 'small'));
    }
    opProgress.notify('RAG query failed', error.message, 'error');
    return null;
  } finally {
    ragBusy = false;
    if (submitBtn) submitBtn.disabled = false;
  }
}

get('#refresh-history-btn')?.addEventListener('click', () => refreshHistoryArchive({ manual: true }));
get('#history-scan-btn')?.addEventListener('click', () => triggerCameraCapture('claim'));
get('#history-filter-input')?.addEventListener('input', renderHistoryArchive);
get('#history-origin-filter')?.addEventListener('change', renderHistoryArchive);
get('#history-kind-filter')?.addEventListener('change', renderHistoryArchive);
get('#history-photos-toggle')?.addEventListener('change', renderHistoryArchive);
get('#history-date-from')?.addEventListener('change', renderHistoryArchive);
get('#history-date-to')?.addEventListener('change', renderHistoryArchive);
get('#history-vendor-filter')?.addEventListener('change', renderHistoryArchive);
get('#history-amount-filter')?.addEventListener('change', renderHistoryArchive);
get('#history-clear-filters')?.addEventListener('click', () => {
  const ids = ['history-filter-input', 'history-origin-filter', 'history-kind-filter', 'history-date-from', 'history-date-to', 'history-vendor-filter', 'history-amount-filter'];
  ids.forEach(id => { const el = get('#' + id); if (el) el.value = ''; });
  const toggle = get('#history-photos-toggle');
  if (toggle) toggle.checked = false;
  renderHistoryArchive();
});

get('#rag-query-form')?.addEventListener('submit', (event) => {
  event.preventDefault();
  const q = (get('#rag-query-input')?.value || '').trim();
  if (!q) return;
  runHistoryRagQuery(q, { fromVoice: false });
});

for (const chip of document.querySelectorAll('.rag-sample-chip')) {
  chip.addEventListener('click', () => {
    const q = chip.dataset.ragQ || chip.textContent.trim();
    const input = get('#rag-query-input');
    if (input) input.value = q;
    runHistoryRagQuery(q, { fromVoice: false });
  });
}

get('#rag-mic-btn')?.addEventListener('click', () => {
  if (!window.StockProofVoice) return;
  const input = get('#rag-query-input');
  window.StockProofVoice.startListening({
    langCode: currentLangCode(),
    onState: (listening) => setMicButtonsListening(listening),
    onInterim: (interim) => {
      if (input) input.value = interim;
    },
    onResult: (transcript) => {
      if (input) input.value = transcript;
      runHistoryRagQuery(transcript, { fromVoice: true });
    },
    onError: (errMsg) => opProgress.notify('Voice RAG input unavailable', errMsg, 'warn'),
  });
});
get('#opt-download-backup')?.addEventListener('click', () => {
  const optDlg = get('#options-dialog');
  if (optDlg && optDlg.open) optDlg.close();
  get('#backup-vault')?.click();
  opProgress.notify('Vault backup started', 'Downloading raw SQLite vault snapshot (.sqlite3).', 'info');
});
get('#opt-reset-prefs')?.addEventListener('click', () => {
  prefs = { ...DEFAULT_PREFS };
  savePrefs();
  if (window.StockProofI18n) window.StockProofI18n.setLanguage('en-IN');
  syncPrefsControls();
  setActiveView('all', { scroll: false });
  renderAiStatus(llmRouterStatus);
  opProgress.notify('Preferences reset', 'Restored default workspace layout, language, scanning and AI settings.', 'ok');
});

// --- GPS Location Capture ---
const GPS_STORAGE_KEY = 'stockproof_shop_gps';

function loadGpsData() {
  try {
    const raw = localStorage.getItem(GPS_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

function displayGpsData(data) {
  get('#opt-gps-lat').value = data ? data.lat.toFixed(6) : '';
  get('#opt-gps-lng').value = data ? data.lng.toFixed(6) : '';
  get('#opt-gps-acc').value = data ? `${data.accuracy} m` : '';
  get('#opt-gps-time').value = data ? new Date(data.timestamp).toLocaleString() : '';
}

get('#opt-capture-gps')?.addEventListener('click', () => {
  if (!navigator.geolocation) {
    opProgress.notify('GPS unavailable', 'Geolocation is not supported by this browser or device.', 'error');
    return;
  }
  get('#opt-capture-gps').textContent = 'Capturing...';
  get('#opt-capture-gps').disabled = true;
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      const data = {
        lat: pos.coords.latitude,
        lng: pos.coords.longitude,
        accuracy: Math.round(pos.coords.accuracy),
        timestamp: Date.now(),
      };
      localStorage.setItem(GPS_STORAGE_KEY, JSON.stringify(data));
      displayGpsData(data);
      get('#opt-capture-gps').textContent = 'Capture shop GPS location';
      get('#opt-capture-gps').disabled = false;
      opProgress.notify('GPS captured', `Shop location: ${data.lat.toFixed(6)}, ${data.lng.toFixed(6)} (accuracy ${data.accuracy} m)`, 'ok');
    },
    (err) => {
      get('#opt-capture-gps').textContent = 'Capture shop GPS location';
      get('#opt-capture-gps').disabled = false;
      opProgress.notify('GPS error', `Could not capture location: ${err.message}. Enable location permissions in device settings.`, 'error');
    },
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
  );
});

get('#opt-clear-gps')?.addEventListener('click', () => {
  localStorage.removeItem(GPS_STORAGE_KEY);
  displayGpsData(null);
  opProgress.notify('GPS cleared', 'Shop location data removed from device.', 'info');
});

displayGpsData(loadGpsData());

// --- LLM Provider Fallback Order ---
const PROVIDER_ORDER_KEY = 'stockproof_provider_order';
let providerListData = [];

async function loadProviderList() {
  try {
    const res = await api('/api/llm/provider-order');
    const allProviders = res?.providers || [];
    const currentPriority = (res?.priority || '').split(',').map(s => s.trim()).filter(Boolean);
    const statusRes = await api('/api/llm/status');
    const configured = statusRes?.configured_providers || [];
    const disabled = JSON.parse(localStorage.getItem(PROVIDER_ORDER_KEY + '_disabled') || '[]');
    if (currentPriority.length) {
      providerListData = currentPriority.map(id => allProviders.find(p => p.id === id)).filter(Boolean);
      for (const p of allProviders) {
        if (!providerListData.find(x => x.id === p.id)) providerListData.push(p);
      }
    } else {
      providerListData = [...allProviders];
    }
    providerListData = providerListData.map(p => ({
      ...p,
      configured: configured.includes(p.id),
      enabled: !disabled.includes(p.id),
    }));
    renderProviderList();
  } catch {}
}

function renderProviderList() {
  const container = get('#llm-provider-list');
  if (!container) return;
  container.innerHTML = providerListData.map((p, i) => `
    <label class="checkbox menu-toggle-card" draggable="true" data-provider-idx="${i}" style="cursor:grab;opacity:${p.configured ? 1 : 0.5}">
      <input type="checkbox" data-provider-id="${p.id}" ${p.enabled && p.configured ? 'checked' : ''} ${!p.configured ? 'disabled' : ''}>
      <span>
        <strong>${i + 1}. ${p.name}</strong>
        <small>${p.configured ? (p.enabled ? 'Active' : 'Disabled') : 'No API key configured'}</small>
      </span>
    </label>
  `).join('');

  container.querySelectorAll('[draggable]').forEach(el => {
    el.addEventListener('dragstart', (e) => { e.dataTransfer.setData('text/plain', el.dataset.providerIdx); });
    el.addEventListener('dragover', (e) => { e.preventDefault(); el.style.borderTop = '2px solid #42A5F5'; });
    el.addEventListener('dragleave', () => { el.style.borderTop = ''; });
    el.addEventListener('drop', (e) => {
      e.preventDefault();
      el.style.borderTop = '';
      const fromIdx = parseInt(e.dataTransfer.getData('text/plain'));
      const toIdx = parseInt(el.dataset.providerIdx);
      if (fromIdx !== toIdx) {
        const item = providerListData.splice(fromIdx, 1)[0];
        providerListData.splice(toIdx, 0, item);
        renderProviderList();
      }
    });
  });

  container.querySelectorAll('input[type=checkbox]').forEach(cb => {
    cb.addEventListener('change', () => {
      const p = providerListData.find(x => x.id === cb.dataset.providerId);
      if (p) p.enabled = cb.checked;
    });
  });
}

get('#opt-save-provider-order')?.addEventListener('click', async () => {
  const enabled = providerListData.filter(p => p.enabled && p.configured).map(p => p.id);
  const disabled = providerListData.filter(p => !p.enabled && p.configured).map(p => p.id);
  localStorage.setItem(PROVIDER_ORDER_KEY + '_disabled', JSON.stringify(disabled));
  try {
    await api('/api/llm/provider-order', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ priority: enabled.join(',') }),
    });
    opProgress.notify('Provider order saved', `Fallback cascade: ${enabled.join(' -> ')} -> local_ocr`, 'ok');
  } catch (err) {
    opProgress.notify('Save failed', err.message, 'error');
  }
});

get('#opt-reset-provider-order')?.addEventListener('click', async () => {
  localStorage.removeItem(PROVIDER_ORDER_KEY + '_disabled');
  try {
    await api('/api/llm/provider-order', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ priority: '' }),
    });
    await loadProviderList();
    opProgress.notify('Provider order reset', 'Restored default cascade order.', 'ok');
  } catch {}
});

// --- Offline Queue and Auto-Sync ---
const OFFLINE_QUEUE_KEY = 'stockproof_offline_queue';
let isOnline = navigator.onLine;

function getOfflineQueue() {
  try { return JSON.parse(localStorage.getItem(OFFLINE_QUEUE_KEY) || '[]'); } catch { return []; }
}

function saveOfflineQueue(queue) {
  localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(queue.slice(0, 50)));
}

function queueOfflineScan(name, base64) {
  const queue = getOfflineQueue();
  queue.push({ name, content: base64, timestamp: Date.now() });
  saveOfflineQueue(queue);
  updateOfflineBanner();
}

function updateOfflineBanner() {
  let banner = get('#offline-banner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'offline-banner';
    banner.style.cssText = 'position:fixed;bottom:60px;left:0;right:0;z-index:9999;padding:8px 16px;text-align:center;font-size:13px;font-weight:600;transition:all 0.3s;';
    document.body.appendChild(banner);
  }
  const queue = getOfflineQueue();
  if (!isOnline) {
    banner.style.background = '#EF5350';
    banner.style.color = '#fff';
    banner.textContent = `Offline mode - ${queue.length} scan${queue.length !== 1 ? 's' : ''} queued for sync. Local OCR active, LLM processing will resume when network returns.`;
    banner.style.display = 'block';
  } else if (queue.length > 0) {
    banner.style.background = '#FFA726';
    banner.style.color = '#000';
    banner.textContent = `${queue.length} offline scan${queue.length !== 1 ? 's' : ''} pending sync...`;
    banner.style.display = 'block';
  } else {
    banner.style.display = 'none';
  }
}

async function syncOfflineQueue() {
  const queue = getOfflineQueue();
  if (!queue.length || !isOnline) return;
  opProgress.notify('Syncing offline scans', `Processing ${queue.length} queued scan(s) now that network is available...`, 'info');
  const remaining = [];
  for (const item of queue) {
    try {
      await ingestScannedPhoto(item.name, item.content);
    } catch {
      remaining.push(item);
    }
  }
  saveOfflineQueue(remaining);
  updateOfflineBanner();
  if (remaining.length === 0) {
    opProgress.notify('Offline sync complete', 'All queued scans have been processed.', 'ok');
  } else {
    opProgress.notify('Partial sync', `${remaining.length} scan(s) still pending.`, 'warn');
  }
}

window.addEventListener('online', () => {
  isOnline = true;
  updateOfflineBanner();
  opProgress.notify('Network restored', 'Connection detected. Syncing offline scans with LLM providers...', 'ok');
  setTimeout(syncOfflineQueue, 2000);
});

window.addEventListener('offline', () => {
  isOnline = false;
  updateOfflineBanner();
  opProgress.notify('Network lost', 'Working offline. Scans will use local OCR and queue for LLM sync when network returns.', 'warn');
});

updateOfflineBanner();

window.StockProofApp = {
  setView: (view) => setActiveView(view),
  getView: () => activeView,
  openOptions: openOptionsDialog,
  openChat: (opts) => openAiChatDialog(opts || {}),
  askAi: (q, opts) => askAiCopilot(q, opts || {}),
  setLanguage: (code) => (window.StockProofI18n ? window.StockProofI18n.setLanguage(code) : 'en-IN'),
  getLanguage: currentLangCode,
  probeAi: probeAiProviders,
  runAudit: runVaultAudit,
  refreshScans: refreshAiAndScans,
  refreshHistory: refreshHistoryArchive,
  queryRag: (q, opts) => runHistoryRagQuery(q, opts || {}),
  refreshPrivacy: refreshPrivacyCenter,
  revokeAllShares: revokeAllSurveyorShares,
  triggerScan: triggerCameraCapture,
  getPrefs: () => ({ ...prefs }),
};

prefs = loadPrefs();
syncPrefsControls();
if (prefs.defaultView && prefs.defaultView !== 'all') {
  setActiveView(prefs.defaultView, { scroll: false });
} else {
  setActiveView('all', { scroll: false });
}

refreshCases();
refreshAiAndScans();
refreshHistoryArchive();
refreshPrivacyCenter();
loadDemo();

window.loadLedgerIntoWorkspace = async function loadLedgerIntoWorkspace(data) {
  if (state.busy) return;
  if (!data || !Array.isArray(data.files) || !data.files.length) {
    showNotice('This shop has no ledger documents to reconcile.', true);
    return;
  }
  if (data.files.length > 50) {
    showNotice('Claim pack supports up to 50 files at once. Select a narrower date range or remove extra entries.', true);
    return;
  }
  if (activeView !== 'all' && activeView !== 'claim') {
    setActiveView('claim', { scroll: false });
  }
  resetReport();
  state.files = data.files.map((item) => ({ ...item, id: ++sequence }));
  get('#case-label').textContent = `${data.name} claim pack`;
  get('#case-title').value = `${data.name} (${data.end})`;
  get('#start').value = data.start;
  get('#end').value = data.end;
  get('#coverage').checked = false;
  get('#catalog').value = data.catalog;
  get('#history').hidden = true;
  renderFiles();
  get('#documents').scrollIntoView({ behavior: 'smooth', block: 'start' });
  await run();
};

// --- Demo orchestrator poller ---
(function initDemoPoller() {
  let lastSeq = 0;
  setInterval(async () => {
    try {
      const res = await fetch('/api/demo-state');
      if (!res.ok) return;
      const st = await res.json();
      if (st.seq <= lastSeq) return;
      lastSeq = st.seq;
      if (st.view && VALID_VIEWS.has(st.view)) setActiveView(st.view);
      if (st.lang) {
        const sel = get('#lang-select');
        if (sel && sel.value !== st.lang) {
          sel.value = st.lang;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
      }
      if (st.action === 'load_sample') {
        const btn = get('#cmd-sample-case');
        if (btn) btn.click();
      } else if (st.action === 'test_ai_models') {
        const btn = get('#cmd-probe-ai');
        if (btn) btn.click();
      }
    } catch (_) {}
  }, 1000);
})();

// --- Audit trail ---
let auditOffset = 0;
const AUDIT_PAGE_SIZE = 50;

async function refreshAuditTrail() {
  const filter = get('#audit-filter')?.value || '';
  try {
    const url = `/api/audit?limit=${AUDIT_PAGE_SIZE}&offset=${auditOffset}` + (filter ? `&action=${filter}` : '');
    const res = await fetch(url);
    if (!res.ok) return;
    const data = await res.json();
    const list = get('#audit-list');
    if (!data.entries || data.entries.length === 0) {
      list.innerHTML = '<p class="empty-state">No audit entries</p>';
    } else {
      list.innerHTML = data.entries.map(e => {
        const detail = typeof e.detail === 'object' ? JSON.stringify(e.detail, null, 1) : String(e.detail || '');
        const time = e.at ? new Date(e.at).toLocaleString() : '';
        return `<div class="audit-entry">
          <div class="audit-entry-header"><span class="audit-entry-action">${esc(e.action)}</span><span class="audit-entry-time">${esc(time)}</span></div>
          <div class="audit-entry-detail">${esc(e.case_id || '')} - ${esc(detail)}</div>
          <div class="audit-entry-hash">Hash: ${esc((e.entry_hash || '').slice(0, 16))}...</div>
        </div>`;
      }).join('');
    }
    const info = get('#audit-page-info');
    if (info) info.textContent = `${auditOffset + 1} - ${Math.min(auditOffset + AUDIT_PAGE_SIZE, data.total)} of ${data.total}`;
    const prev = get('#audit-prev');
    const next = get('#audit-next');
    if (prev) prev.disabled = auditOffset === 0;
    if (next) next.disabled = auditOffset + AUDIT_PAGE_SIZE >= data.total;
    const hcStat = get('#hc-audit-stat');
    if (hcStat) hcStat.textContent = `${data.total} entries`;
  } catch (_) {}
}

function esc(s) { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }

get('#audit-filter')?.addEventListener('change', () => { auditOffset = 0; refreshAuditTrail(); });
get('#audit-refresh')?.addEventListener('click', refreshAuditTrail);
get('#audit-prev')?.addEventListener('click', () => { auditOffset = Math.max(0, auditOffset - AUDIT_PAGE_SIZE); refreshAuditTrail(); });
get('#audit-next')?.addEventListener('click', () => { auditOffset += AUDIT_PAGE_SIZE; refreshAuditTrail(); });

get('#audit-verify')?.addEventListener('click', async () => {
  const status = get('#audit-chain-status');
  if (!status) return;
  try {
    const res = await fetch('/api/vault/health');
    const data = await res.json();
    if (data.audit_intact) {
      status.className = 'audit-chain-status ok';
      status.textContent = 'Audit chain verified - all hashes intact (' + (data.audit_entries || 0) + ' entries)';
    } else {
      status.className = 'audit-chain-status broken';
      status.textContent = 'Audit chain BROKEN - possible tampering detected (' + (data.audit_entries || 0) + ' entries checked)';
    }
    status.hidden = false;
  } catch (_) {
    status.className = 'audit-chain-status broken';
    status.textContent = 'Could not verify audit chain';
    status.hidden = false;
  }
});

// --- Recently deleted / trash ---
async function refreshTrash() {
  try {
    const res = await fetch('/api/trash');
    if (!res.ok) return;
    const data = await res.json();
    const list = get('#trash-list');
    if (!data.items || data.items.length === 0) {
      list.innerHTML = '<p class="empty-state">No deleted items</p>';
      return;
    }
    list.innerHTML = data.items.map(item => {
      const deleted = item.deleted_at ? new Date(item.deleted_at).toLocaleDateString() : '';
      const expires = item.expires_at ? new Date(item.expires_at).toLocaleDateString() : '';
      return `<div class="trash-item">
        <div class="trash-item-info">
          <div class="trash-item-title">${esc(item.record_title)}</div>
          <div class="trash-item-meta">Deleted ${esc(deleted)} - recoverable until ${esc(expires)}</div>
        </div>
        <div class="trash-item-actions">
          <button type="button" class="secondary small" data-trash-restore="${esc(item.id)}">Restore</button>
          <button type="button" class="danger small" data-trash-delete="${esc(item.id)}" data-trash-title="${esc(item.record_title)}">Delete forever</button>
        </div>
      </div>`;
    }).join('');
    list.querySelectorAll('[data-trash-restore]').forEach(btn => {
      btn.addEventListener('click', () => restoreFromTrash(btn.dataset.trashRestore));
    });
    list.querySelectorAll('[data-trash-delete]').forEach(btn => {
      btn.addEventListener('click', () => permanentDeleteFromTrash(btn.dataset.trashDelete, btn.dataset.trashTitle));
    });
  } catch (_) {}
}

window.restoreFromTrash = async function(trashId) {
  try {
    const res = await fetch(`/api/trash/${trashId}/restore`, { method: 'POST' });
    const data = await res.json();
    if (data.restored) {
      showNotice(`Restored: ${data.title}`);
      refreshTrash();
      refreshCases();
    } else {
      showNotice(data.error || 'Restore failed', true);
    }
  } catch (e) { showNotice('Restore failed: ' + e.message, true); }
};

window.permanentDeleteFromTrash = async function(trashId, title) {
  if (!window.confirm(`Permanently delete "${title}"? This cannot be undone.`)) return;
  try {
    const res = await fetch(`/api/trash/${trashId}`, { method: 'DELETE' });
    const data = await res.json();
    if (data.permanently_deleted) {
      showNotice('Permanently deleted');
      refreshTrash();
    } else {
      showNotice(data.error || 'Delete failed', true);
    }
  } catch (e) { showNotice('Delete failed: ' + e.message, true); }
};

// --- Home dashboard ---
async function refreshHomeDashboard() {
  try {
    const [casesRes, auditRes, trashRes] = await Promise.all([
      fetch('/api/cases').then(r => r.ok ? r.json() : {}),
      fetch('/api/audit?limit=1').then(r => r.ok ? r.json() : {}),
      fetch('/api/trash').then(r => r.ok ? r.json() : {}),
    ]);
    const hcVault = get('#hc-vault-stat');
    if (hcVault && casesRes.cases) hcVault.textContent = casesRes.cases.length + ' cases';
    const hcAudit = get('#hc-audit-stat');
    if (hcAudit && auditRes.total != null) hcAudit.textContent = auditRes.total + ' entries';
  } catch (_) {}
  refreshTrash();
}

// Home card navigation
for (const card of document.querySelectorAll('.home-card[data-nav]')) {
  card.addEventListener('click', () => setActiveView(card.dataset.nav));
}

// --- Countdown timers for destructive operations ---
const origEraseHandler = get('#dpdp-erase-vault-btn');
if (origEraseHandler) {
  let eraseCountdownActive = false;
  let eraseTimer = null;
  origEraseHandler.addEventListener('click', function(e) {
    e.stopImmediatePropagation();
    const input = get('#dpdp-erase-confirm-input');
    const btn = this;
    if (eraseCountdownActive) {
      clearInterval(eraseTimer);
      eraseCountdownActive = false;
      btn.textContent = 'Erase local vault';
      return;
    }
    if (!input || input.value.trim() !== 'ERASE LOCAL VAULT') return;
    eraseCountdownActive = true;
    let countdown = 10;
    const origText = btn.textContent;
    btn.textContent = `Erasing in ${countdown}s - click to cancel`;
    eraseTimer = setInterval(() => {
      countdown--;
      if (countdown <= 0) {
        clearInterval(eraseTimer);
        eraseCountdownActive = false;
        btn.textContent = origText;
        performVaultErase(input.value.trim());
      } else {
        btn.textContent = `Erasing in ${countdown}s - click to cancel`;
      }
    }, 1000);
  }, { capture: true });
}

async function performVaultErase(phrase) {
  try {
    const res = await fetch('/api/privacy/erase-all', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm: phrase, double_confirm: true }),
    });
    const data = await res.json();
    if (data.erased) {
      showNotice('Local vault erased');
      refreshCases();
    } else {
      showNotice(data.error || 'Erase failed', true);
    }
  } catch (e) { showNotice('Erase failed: ' + e.message, true); }
  const btn = get('#dpdp-erase-vault-btn');
  if (btn) btn.disabled = false;
}
