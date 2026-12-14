/* StockProof - Read-only Surveyor Review View */
'use strict';

const S = {
  token: window.location.pathname.split('/').pop() || '',
  share: null,
  exportData: null,
  redactedExcerpts: {},
  sealCheck: null,
  comments: [],
  selectedSku: null,
  reviewer: 'Surveyor Priya Nair',
  openedSource: null,
  previewUrl: null,
};

const KIND_LABELS = {
  opening: 'Opening count',
  invoice: 'Purchase invoice',
  sale: 'Sales record',
  return: 'Supplier return',
};

function sEl(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function showSNotice(message, isError = false) {
  const box = document.getElementById('surveyor-notice');
  if (!box) return;
  box.textContent = message || '';
  box.className = `notice${isError ? ' error' : ''}`;
  box.hidden = !message;
}

async function sApi(path, opts) {
  const response = await fetch(path, opts);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Could not load this surveyor review link.');
  return data;
}

async function loadShare() {
  try {
    const data = await sApi(`/api/shares/${S.token}`);
    S.share = data.share;
    S.exportData = data.export;
    S.redactedExcerpts = data.redacted_excerpts || {};
    S.comments = data.comments || [];
    if (!S.selectedSku && S.exportData.stock && S.exportData.stock.length) {
      S.selectedSku = S.exportData.stock[0].sku;
    }
    const seal = S.exportData.seal.seal;
    S.sealCheck = await sApi(`/verify/${seal}`);
    renderSurveyor();
  } catch (error) {
    document.getElementById('surveyor-subtitle').textContent = 'Link unavailable.';
    showSNotice(error.message, true);
    const root = document.getElementById('surveyor-root');
    if (root) root.replaceChildren(sEl('p', error.message, 'empty'));
  }
}

async function submitComment(rowId, decision, reviewer, comment) {
  showSNotice('');
  try {
    const created = await sApi(`/api/shares/${S.token}/comments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ row_id: rowId, decision, reviewer, comment }),
    });
    S.reviewer = reviewer;
    S.comments.push(created);
    showSNotice(decision === 'accepted' ? 'Line marked accepted.' : 'Query recorded on this line.');
    renderSurveyor();
  } catch (error) {
    showSNotice(error.message, true);
  }
}

async function inspectSurveyorSource(source, displayExcerpt) {
  const dialog = document.getElementById('surveyor-source-dialog');
  if (!dialog || dialog.open || !source || !source.document_hash) return;
  showSNotice('');
  try {
    const masked = Boolean(S.share && S.share.redact_pii);
    let blob = null;
    if (!masked) {
      const resp = await fetch(`/api/shares/${S.token}/files/${source.document_hash}`);
      if (!resp.ok) throw new Error('Could not load the original source file.');
      blob = await resp.blob();
    }
    const fileName = source.file || 'original-source';
    const ext = fileName.toLowerCase().split('.').pop();
    const isImage = !masked && (ext === 'png' || ext === 'jpg' || ext === 'jpeg');
    S.openedSource = masked ? null : { name: fileName, blob };
    const dlBtnEl = document.getElementById('surveyor-source-download');
    if (dlBtnEl) dlBtnEl.hidden = masked;
    document.getElementById('surveyor-source-reference').textContent =
      [fileName, source.document_id, source.page ? `p. ${source.page}, line ${source.line}` : '', source.method]
        .filter(Boolean)
        .join(' / ');
    const body = document.getElementById('surveyor-source-dialog-body');
    body.replaceChildren();
    const excerpt = displayExcerpt !== undefined ? displayExcerpt : source.text;
    if (excerpt) body.append(sEl('pre', excerpt));
    if (isImage) {
      const wrap = sEl('div', null, 'source-preview-wrap');
      const frame = sEl('div', null, 'source-preview-frame');
      const img = document.createElement('img');
      img.alt = `Original image from ${fileName}`;
      S.previewUrl = URL.createObjectURL(blob);
      img.src = S.previewUrl;
      img.addEventListener('load', () => {
        if (!Array.isArray(source.bounds) || source.bounds.length !== 4) return;
        const [x1, y1, x2, y2] = source.bounds;
        const dims = Array.isArray(source.image_size) && source.image_size.length === 2
          ? source.image_size
          : [img.naturalWidth, img.naturalHeight];
        const [w, h] = dims;
        if (!w || !h || x2 <= x1 || y2 <= y1) return;
        const box = sEl('div', null, `ocr-highlight-box${source.confidence != null && source.confidence < 0.84 ? ' low' : ''}`);
        box.style.left = `${(x1 / w) * 100}%`;
        box.style.top = `${(y1 / h) * 100}%`;
        box.style.width = `${((x2 - x1) / w) * 100}%`;
        box.style.height = `${((y2 - y1) / h) * 100}%`;
        box.setAttribute('aria-label', `Highlighted OCR line bounds ${x1}, ${y1}, ${x2}, ${y2}`);
        frame.append(box);
      });
      img.addEventListener('error', () => wrap.replaceWith(sEl('p', 'Image preview unavailable. The original file can still be downloaded.')));
      frame.append(img);
      wrap.append(frame);
      body.append(wrap);
      if (Array.isArray(source.bounds) && source.bounds.length === 4) {
        const scorePart = source.confidence != null ? ` / OCR score ${source.confidence.toFixed(2)}` : '';
        const sizePart = Array.isArray(source.image_size) && source.image_size.length === 2
          ? ` on ${source.image_size[0]}x${source.image_size[1]} px` : '';
        body.append(sEl('p', `Highlighted OCR region: [${source.bounds.join(', ')}]${sizePart}${scorePart}`, 'ocr-highlight-caption'));
      }
    } else if (!excerpt) {
      body.append(sEl('p', 'No source line was extracted. Download the original file to inspect it.'));
    }
    if (masked) body.append(sEl('p', 'Original files are withheld on this PII-masked link. Only the masked excerpt is shown.', 'small'));
    body.append(sEl('p', `SHA-256: ${source.document_hash}`, 'small'));
    if (source.reader) body.append(sEl('p', `Reader trace: ${source.reader}`, 'small reader-trace'));
    dialog.showModal();
  } catch (error) {
    showSNotice(error.message, true);
  }
}

function initSurveyorSourceDialog() {
  const dialog = document.getElementById('surveyor-source-dialog');
  const dlBtn = document.getElementById('surveyor-source-download');
  if (dialog) {
    dialog.addEventListener('close', () => {
      if (S.previewUrl) URL.revokeObjectURL(S.previewUrl);
      S.previewUrl = null;
      S.openedSource = null;
      const body = document.getElementById('surveyor-source-dialog-body');
      if (body) body.replaceChildren();
    });
  }
  if (dlBtn) {
    dlBtn.addEventListener('click', () => {
      if (!S.openedSource) return;
      const url = URL.createObjectURL(S.openedSource.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = S.openedSource.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
}

function commentsFor(rowId) {
  return S.comments.filter((c) => c.row_id === rowId);
}

function renderRowReviewBox(rowId) {
  const wrap = sEl('div', null, 'surveyor-review-box');
  const existing = commentsFor(rowId);
  if (existing.length) {
    const list = sEl('ul', null, 'surveyor-comment-list');
    for (const c of existing) {
      const li = sEl('li', null, `surveyor-comment ${c.decision}`);
      const badge = sEl('span', c.decision === 'accepted' ? 'Accepted' : 'Queried', `pill ${c.decision === 'accepted' ? 'reconciled' : 'held'}`);
      const head = sEl('div', null, 'surveyor-comment-head');
      head.append(badge, sEl('strong', c.reviewer), sEl('span', c.created_at, 'small'));
      li.append(head);
      if (c.comment) li.append(sEl('p', c.comment));
      list.append(li);
    }
    wrap.append(list);
  }

  const form = sEl('form', null, 'surveyor-comment-form');
  const revLabel = sEl('label', 'Reviewer');
  const revInput = document.createElement('input');
  revInput.type = 'text';
  revInput.required = true;
  revInput.minLength = 2;
  revInput.maxLength = 80;
  revInput.value = S.reviewer;
  revLabel.append(revInput);

  const noteLabel = sEl('label', 'Note (required for a query)');
  const noteInput = document.createElement('input');
  noteInput.type = 'text';
  noteInput.maxLength = 400;
  noteInput.placeholder = 'Optional note for accept, or query details';
  noteLabel.append(noteInput);

  const actions = sEl('div', null, 'source-actions');
  const acceptBtn = sEl('button', 'Accept line', 'secondary');
  acceptBtn.type = 'button';
  acceptBtn.addEventListener('click', () => {
    submitComment(rowId, 'accepted', revInput.value.trim(), noteInput.value.trim());
  });
  const queryBtn = sEl('button', 'Raise query', 'secondary');
  queryBtn.type = 'submit';
  actions.append(acceptBtn, queryBtn);

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitComment(rowId, 'queried', revInput.value.trim(), noteInput.value.trim());
  });

  form.append(revLabel, noteLabel, actions);
  wrap.append(form);
  return wrap;
}

function renderSurveyor() {
  const root = document.getElementById('surveyor-root');
  if (!root || !S.exportData || !S.share) return;
  const report = S.exportData;
  const seal = report.seal;
  const registry = S.sealCheck;

  document.getElementById('surveyor-title').textContent = seal.title || 'Sealed stock packet';
  document.getElementById('surveyor-subtitle').textContent =
    `Version ${seal.version} / Period ${report.start} to ${report.end} / Link expires ${S.share.expires_at}`;

  root.replaceChildren();

  // Seal & summary panel
  const summaryPanel = sEl('section', null, 'panel');
  const head = sEl('div', null, 'panel-title');
  const headText = sEl('div');
  headText.append(
    sEl('h2', 'Seal verification and summary'),
    sEl('p', `SHA-256 seal ${seal.seal.slice(0, 24)}... / sealed ${seal.sealed_at} by ${seal.sealed_by}`, 'small seal-line')
  );
  const sealPill = sEl(
    'span',
    registry && registry.registered ? 'Seal registered in vault' : 'Seal not found',
    `pill ${registry && registry.registered ? 'reconciled' : 'held'}`
  );
  const exportReviewBtn = sEl('button', 'Export review record', 'secondary');
  exportReviewBtn.type = 'button';
  exportReviewBtn.addEventListener('click', () => {
    const record = {
      schema: 1,
      case_id: seal.case_id,
      title: seal.title,
      version: seal.version,
      seal: seal.seal,
      registry_check: registry,
      share: S.share,
      comments: S.comments,
    };
    const blob = new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `stockproof-surveyor-review-v${seal.version}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  const printPacketBtn = sEl('button', 'Print-ready packet', 'secondary');
  printPacketBtn.type = 'button';
  printPacketBtn.addEventListener('click', () => {
    if (typeof printablePacket !== 'function') return;
    const printableReport = S.share.redact_pii ? structuredClone(report) : report;
    if (S.share.redact_pii) {
      for (const item of printableReport.stock || []) {
        for (const entry of item.evidence || []) {
          if (S.redactedExcerpts[entry.id] !== undefined) entry.source.text = S.redactedExcerpts[entry.id];
        }
      }
      for (const issue of printableReport.review || []) {
        if (issue.id && S.redactedExcerpts[issue.id] !== undefined) issue.source.text = S.redactedExcerpts[issue.id];
      }
    }
    const html = printablePacket(printableReport, seal.title || 'Sealed stock packet', seal, S.comments);
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `stockproof-surveyor-packet-v${seal.version}.html`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  const bundleLink = sEl('a', 'Download bundle (.zip)', 'secondary');
  bundleLink.href = `/api/shares/${S.token}/bundle`;
  bundleLink.setAttribute('download', '');
  bundleLink.style.textDecoration = 'none';
  bundleLink.style.display = 'inline-flex';
  bundleLink.style.alignItems = 'center';

  const exportCsvBtn = sEl('button', 'Export CSV', 'secondary');
  exportCsvBtn.type = 'button';
  exportCsvBtn.addEventListener('click', () => {
    if (typeof stockScheduleCsv !== 'function') return;
    const csv = stockScheduleCsv(report, seal.title || 'Sealed stock packet', seal);
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `stockproof-surveyor-v${seal.version}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  const exportLinesCsvBtn = sEl('button', 'Evidence lines CSV', 'secondary');
  exportLinesCsvBtn.type = 'button';
  exportLinesCsvBtn.addEventListener('click', () => {
    if (typeof evidenceLinesCsv !== 'function') return;
    const csv = evidenceLinesCsv(report, seal.title || 'Sealed stock packet', seal, S.share.redact_pii ? S.redactedExcerpts : null);
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `stockproof-surveyor-lines-v${seal.version}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  const headActions = sEl('div', null, 'report-actions');
  if (S.share.redact_pii) headActions.append(sEl('span', 'PII excerpts masked', 'pill'));
  headActions.append(sealPill, printPacketBtn, exportCsvBtn, exportLinesCsvBtn);
  if (!S.share.redact_pii) headActions.append(bundleLink);
  headActions.append(exportReviewBtn);
  head.append(headText, headActions);

  const acceptedTotal = S.comments.filter((c) => c.decision === 'accepted').length;
  const queriedTotal = S.comments.filter((c) => c.decision === 'queried').length;
  const stats = sEl('dl', null, 'stats');
  for (const [label, val] of [
    ['Evidence status', report.status === 'reconciled' ? 'Reconciled' : 'Provisional'],
    ['Counted rows', String(report.counted_rows)],
    ['Surveyor actions', `${acceptedTotal} accepted / ${queriedTotal} queried`],
  ]) {
    const stat = sEl('div', null, 'stat');
    stat.append(sEl('dt', label), sEl('dd', val));
    stats.append(stat);
  }
  summaryPanel.append(head, stats);
  if (S.share.label) {
    summaryPanel.append(sEl('p', `Share label: ${S.share.label}`, 'report-note'));
  }
  if (Array.isArray(report.checklist) && report.checklist.length) {
    const checkBox = sEl('div', null, 'readiness-box');
    checkBox.id = 'surveyor-checklist';
    checkBox.append(sEl('h3', 'Surveyor readiness checklist'));
    const list = document.createElement('ul');
    for (const item of report.checklist) {
      const li = sEl('li', null, item.severity === 'ready' ? 'check-ready' : 'check-blocker');
      const pillText = item.severity === 'ready' ? 'Ready' : (item.severity === 'warning' ? 'Check' : 'Action needed');
      li.append(
        sEl('span', pillText, `pill ${item.severity === 'ready' ? 'reconciled' : 'held'}`),
        sEl('strong', ` ${item.title}`),
        sEl('span', item.detail ? ` - ${item.detail}` : '', 'small')
      );
      list.append(li);
    }
    checkBox.append(list);
    summaryPanel.append(checkBox);
  }
  if (report.gstr2b) {
    const g = report.gstr2b;
    const gBox = sEl('div', null, 'readiness-box');
    gBox.id = 'surveyor-gstr2b';
    gBox.append(sEl('h3', `GSTR-2B purchase coverage check (${g.file})`));
    gBox.append(sEl('p', `${g.matched_count} matched / ${g.missing_from_uploads_count} in GSTR-2B but not uploaded / ${g.missing_from_gstr2b_count} uploaded but not in GSTR-2B. ${g.note}`, 'small'));
    const buildGTable = (caption, headers, rows) => {
      if (!rows.length) return;
      gBox.append(sEl('p', caption, 'small'));
      const wrap = sEl('div', null, 'table-scroll');
      const tbl = document.createElement('table');
      const theadG = document.createElement('thead');
      const hr = document.createElement('tr');
      for (const h of headers) hr.append(sEl('th', h));
      theadG.append(hr);
      const tb = document.createElement('tbody');
      for (const r of rows) {
        const tr = document.createElement('tr');
        for (const cell of r) tr.append(sEl('td', cell));
        tb.append(tr);
      }
      tbl.append(theadG, tb);
      wrap.append(tbl);
      gBox.append(wrap);
    };
    buildGTable('In GSTR-2B for this period, not uploaded:', ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Note'],
      (g.missing_from_uploads || []).map((r) => [r.invoice_number, r.invoice_date, r.supplier_gstin || '-', r.supplier_name || '-', r.reason]));
    buildGTable('Matched purchase invoices:', ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Uploaded file'],
      (g.matched || []).map((r) => [r.invoice_number, r.invoice_date, r.supplier_gstin || '-', r.supplier_name || '-', r.uploaded_file]));
    buildGTable('Uploaded purchase invoices not in GSTR-2B:', ['Uploaded file', 'Document ID', 'Issuer', 'Note'],
      (g.missing_from_gstr2b || []).map((r) => [r.uploaded_file, r.uploaded_document_id, r.uploaded_issuer, r.reason]));
    summaryPanel.append(gBox);
  }
  root.append(summaryPanel);

  // Stock balances panel
  const stockPanel = sEl('section', null, 'panel vault');
  stockPanel.append(sEl('h2', 'Reconstructed stock balances'));
  const tableWrap = sEl('div', null, 'table-scroll');
  tableWrap.style.marginTop = '12px';
  const table = document.createElement('table');
  const thead = document.createElement('thead');
  const trHead = document.createElement('tr');
  for (const col of ['Product', 'Opening', 'Purchased', 'Sold', 'Returned', 'Supported balance', 'Unit']) {
    trHead.append(sEl('th', col));
  }
  thead.append(trHead);
  const tbody = document.createElement('tbody');
  for (const row of report.stock || []) {
    const tr = document.createElement('tr');
    if (row.sku === S.selectedSku) tr.className = 'selected';
    const choice = sEl('button', row.name, 'stock-choice');
    choice.type = 'button';
    choice.addEventListener('click', () => {
      S.selectedSku = row.sku;
      renderSurveyor();
    });
    const nameTd = document.createElement('td');
    nameTd.append(choice);
    tr.append(
      nameTd,
      sEl('td', row.opening === null ? '-' : String(row.opening)),
      sEl('td', String(row.purchases)),
      sEl('td', String(row.sales)),
      sEl('td', String(row.returns)),
      sEl('td', row.balance === null ? '-' : String(row.balance), 'total'),
      sEl('td', row.base_unit)
    );
    tbody.append(tr);
  }
  table.append(thead, tbody);
  tableWrap.append(table);
  stockPanel.append(tableWrap);
  root.append(stockPanel);

  // Selected SKU evidence & per-line surveyor review
  const selected = (report.stock || []).find((r) => r.sku === S.selectedSku) || (report.stock || [])[0];
  if (selected) {
    const evPanel = sEl('section', null, 'panel vault');
    evPanel.append(sEl('h2', `Evidence and line review: ${selected.name} (${selected.sku})`));
    const formula = sEl('div', null, 'equation');
    formula.style.marginTop = '10px';
    const expr = selected.opening === null
      ? `Net movement: +${selected.purchases} - ${selected.sales} - ${selected.returns} = ${selected.net} ${selected.base_unit}`
      : `${selected.opening} + ${selected.purchases} - ${selected.sales} - ${selected.returns} = ${selected.balance} ${selected.base_unit}`;
    formula.append(sEl('strong', expr));
    evPanel.append(formula);
    if (selected.salvage) {
      const sv = selected.salvage;
      const svNote = sv.note ? ` / Note: ${sv.note}` : '';
      const svLine = sEl(
        'p',
        `Declared salvage split (quantities only): Damaged ${sv.damaged} / Salvageable ${sv.salvageable} / Undamaged ${sv.undamaged} ${selected.base_unit}${svNote}`,
        'report-note'
      );
      svLine.id = 'surveyor-salvage';
      evPanel.append(svLine);
    }

    const list = sEl('div', null, 'source-list');
    for (const entry of selected.evidence || []) {
      const card = sEl('details', null, 'source');
      card.open = true;
      const summary = sEl('summary');
      const sign = entry.contribution >= 0 ? `+${entry.contribution}` : String(entry.contribution);
      const count = commentsFor(entry.id).length;
      summary.append(
        sEl('strong', `${KIND_LABELS[entry.kind] || entry.kind} / ${entry.source.document_id} (${entry.date})`),
        sEl('span', `${sign} ${selected.base_unit}${count ? ` / ${count} review note(s)` : ''}`)
      );
      card.append(summary);
      card.append(sEl('p', `${entry.source.file} / page ${entry.source.page}, line ${entry.source.line} / ${entry.source.method} / ${entry.match}`));
      if (entry.review_note) card.append(sEl('p', `Merchant review note: ${entry.review_note}`));
      const excerpt = S.redactedExcerpts[entry.id] !== undefined ? S.redactedExcerpts[entry.id] : entry.source.text;
      card.append(sEl('blockquote', excerpt));
      const inspectBtn = sEl('button', 'Inspect source', 'text-button source-open');
      inspectBtn.type = 'button';
      inspectBtn.addEventListener('click', () => inspectSurveyorSource(entry.source, excerpt));
      const dl = sEl('a', `Download original (${entry.source.file})`, 'text-button');
      dl.href = `/api/shares/${S.token}/files/${entry.source.document_hash}`;
      dl.setAttribute('download', entry.source.file);
      const metaRow = sEl('div', null, 'source-actions');
      metaRow.append(inspectBtn);
      if (!S.share.redact_pii) metaRow.append(dl);
      metaRow.append(sEl('span', `SHA-256 ${entry.source.document_hash.slice(0, 16)}`, 'small'));
      card.append(metaRow, renderRowReviewBox(entry.id));
      list.append(card);
    }
    evPanel.append(list);
    root.append(evPanel);
  }

  // Review queue & exclusions summary
  if ((report.review && report.review.length) || (report.excluded && report.excluded.length)) {
    const extraPanel = sEl('section', null, 'panel vault');
    extraPanel.append(sEl('h2', 'Held items and cutoff exclusions'));
    if (report.review && report.review.length) {
      for (const issue of report.review) {
        const card = sEl('div', null, 'review-card');
        card.style.marginTop = '10px';
        card.append(sEl('h3', issue.item || issue.sku || 'Held record'), sEl('p', issue.reason));
        if (issue.source && issue.source.text) {
          const excerpt = issue.id && S.redactedExcerpts[issue.id] !== undefined ? S.redactedExcerpts[issue.id] : issue.source.text;
          card.append(sEl('blockquote', excerpt));
        }
        if (issue.source && issue.source.document_hash) {
          const excerpt = issue.id && S.redactedExcerpts[issue.id] !== undefined ? S.redactedExcerpts[issue.id] : issue.source.text;
          const inspectBtn = sEl('button', 'Inspect source', 'text-button source-open');
          inspectBtn.type = 'button';
          inspectBtn.addEventListener('click', () => inspectSurveyorSource(issue.source, excerpt));
          const actionRow = sEl('div', null, 'source-actions');
          actionRow.append(inspectBtn);
          card.append(actionRow);
        }
        if (issue.id) card.append(renderRowReviewBox(issue.id));
        extraPanel.append(card);
      }
    }
    if (report.excluded && report.excluded.length) {
      extraPanel.append(sEl('p', `Outside period (${report.excluded.length}):`, 'report-note'));
      for (const item of report.excluded) {
        extraPanel.append(sEl('p', `${item.date} / ${item.item} (${item.quantity} ${item.unit}) - ${item.reason}`, 'small'));
      }
    }
    root.append(extraPanel);
  }
}

initSurveyorSourceDialog();
loadShare();
