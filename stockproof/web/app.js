const get = (selector) => document.querySelector(selector);
const kinds = { opening: 'Opening count', invoice: 'Purchase invoice', sale: 'Sales record', return: 'Supplier return' };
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
  for (const node of document.querySelectorAll('#download, #export-csv, #export-lines-csv, #print-packet, #save-case, .source-open, .match-action, .review-form button')) {
    node.disabled = disabled;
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
  if (item.resolution === 'confirm_sku' && !state.dirty) card.append(matchForm(item));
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
  equation.append(el('strong', stockEquation(sku)), el('span', sku.balance === null ? `Net movement in ${sku.base_unit}s` : `Opening + purchase - sale - return (${sku.base_unit}s)`));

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
  evidenceBody.replaceChildren(...[equation, salvageBox, sources].filter(Boolean));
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
  if (state.busy || !window.confirm(`Delete "${entry.title}" and all ${entry.versions} sealed versions from this device? This cannot be undone.`)) return;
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
}

async function refreshCases() {
  const list = get('#cases');
  try {
    const { cases } = await api('/api/cases');
    savedCasesCache = cases;
    get('#case-count').textContent = `${cases.length} ${cases.length === 1 ? 'case' : 'cases'}`;
    refreshVaultHealth();
    renderCasesList();
  } catch (error) {
    savedCasesCache = [];
    list.replaceChildren(el('li', error.message, 'empty'));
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
    opProgress.finish('ok', `Added ${added.length} document(s). Tap Reconcile stock to process.`, 'Documents added', added.map((f) => f.name).join(', '));
  } catch (error) {
    showNotice(error.message, true);
    opProgress.step('stage', 'fail', error.message);
    opProgress.finish('error', `Could not add files: ${error.message}`, 'File upload failed', error.message);
  } finally {
    busy(false);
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
  const autoSave = Boolean(get('#auto-save-scan')?.checked);
  const steps = [
    { id: 'photo', text: `Photo received: ${name} (${approxKb} KB)` },
    { id: 'extract', text: 'Vision / Text LLM + two-pass OCR & e-invoice QR extraction' },
    { id: 'scan_db', text: 'Save extracted scan record to SQLite scan_extractions DB' },
    { id: 'reconcile', text: 'Reconcile stock balances & AI catalog matching' },
  ];
  if (autoSave) {
    steps.push({ id: 'vault_db', text: 'Seal version into SQLite Vault DB' });
  }
  opProgress.start(`Scanning ${name}`, steps, 'Validating photo and sending to Vision LLM + OCR...');
  opProgress.step('photo', 'ok', `Photo ready: ${name} (${approxKb} KB)`, 15);
  opProgress.step('extract', 'run', 'Running Vision/Text LLM (NVIDIA NIM / fallback) + local OCR...', 22);
  opProgress.trickle(64, [
    'Running local two-pass OCR & e-invoice QR check...',
    'Querying Vision / Text LLM (NVIDIA NIM / configured fallback)...',
    'Parsing supplier, GSTIN, invoice date & line items...',
    'Still extracting high-resolution scan (large Vision models can take 15-30s)...',
  ]);
  get('#op-progress')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

  busy(true);
  showNotice(`Scanning "${name}" with Vision/Text LLM + two-pass OCR and saving to database...`);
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
      body: JSON.stringify({ name, content: base64, allow_llm: true }),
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
    const failedProviders = Array.isArray(scanRes?.failed_providers) ? scanRes.failed_providers : [];
    const fallbackUsed = Boolean(scanRes?.fallback_used || scan?.fallback_used || extraction?.fallback_used);
    const metaParts = [];
    if (scan?.document_id) metaParts.push(`Doc ${scan.document_id}`);
    if (scan?.supplier_gstin) metaParts.push(`GSTIN ${scan.supplier_gstin}`);
    if (scan?.total_amount !== null && scan?.total_amount !== undefined) metaParts.push(`Total INR ${scan.total_amount}`);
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
    } else if (isLocalOcr) {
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
          ? `Configured LLM provider(s) (${failedProviders.join(', ')}) failed; extracted ${extractedItems} item(s) using ${engineLabel}.`
          : `Primary Vision LLM was unavailable; extracted ${extractedItems} item(s) using ${engineLabel}.`,
        'warn'
      );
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
}

get('#scan-camera-btn')?.addEventListener('click', () => {
  if (state.busy) return;
  if (window.StockProofAndroid && typeof window.StockProofAndroid.openCameraScan === 'function') {
    window.StockProofAndroid.openCameraScan('claim');
  } else {
    get('#camera-capture-input')?.click();
  }
});

get('#camera-capture-input')?.addEventListener('change', async (event) => {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || state.busy) return;
  if (file.size > 6 * 1024 * 1024) {
    const msg = 'Scanned photo must be no larger than 6 MB.';
    showNotice(msg, true);
    opProgress.notify('Photo too large', msg, 'error');
    return;
  }
  try {
    const b64 = await readFile(file);
    await ingestScannedPhoto(file.name || `scan-${Date.now()}.jpg`, b64);
  } catch (error) {
    showNotice(error.message, true);
    opProgress.notify('Could not read photo', error.message, 'error');
  }
});

window.__spOnCameraScan = (name, base64, target) => {
  if (target === 'ledger' && typeof window.__spLedgerReceiveScan === 'function') {
    window.__spLedgerReceiveScan(name, base64);
    return;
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

refreshCases();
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
