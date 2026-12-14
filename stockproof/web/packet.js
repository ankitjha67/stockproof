const packetStyles = `
  @page { size: A4; margin: 14mm; }
  * { box-sizing: border-box; }
  body { margin: 22px auto; max-width: 850px; padding-inline: 16px; font: 14px/1.44 'Segoe UI', system-ui, sans-serif; color: #172b40; }
  h1, h2, h3, p { margin: 0; }
  header { padding: 18px; background: #edf3f6; border-top: 4px solid #214e71; }
  header h1 { font-size: 30px; letter-spacing: -.04em; margin: 2px 0 6px; }
  .eyebrow { color: #34546c; font-weight: 700; }
  .state { margin-top: 8px; font-weight: 700; }
  .notice { margin-top: 6px; }
  section { margin-top: 22px; }
  h2 { margin-bottom: 6px; font-size: 18px; }
  h3 { margin: 12px 0 3px; font-size: 15px; }
  h2, h3 { break-after: avoid; }
  table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  th, td { border: 1px solid #dce3e7; padding: 5px 7px; text-align: left; overflow-wrap: anywhere; }
  th { background: #edf3f6; }
  tr { break-inside: avoid; }
  article { border-top: 1px solid #dce3e7; margin-top: 6px; padding-top: 6px; break-inside: avoid; overflow-wrap: anywhere; }
  .formula { margin-bottom: 5px; }
  .amount { font-weight: 700; }
  .meta, .note { color: #425c71; font-size: 12px; }
  pre { margin: 4px 0; border-left: 2px solid #9eb8c9; padding: 4px 7px; background: #f5f7f9; white-space: pre-wrap; overflow-wrap: anywhere; font: 11px/1.4 Consolas, monospace; }
  code { font: 10px/1.35 Consolas, monospace; overflow-wrap: anywhere; }
  .registry th:nth-child(4) { width: 38%; }
  @media print { body { margin: 0; padding: 0; max-width: unset; font-size: 10pt; } }
`;

function einvoiceLabel(info) {
  if (!info) return 'No GST e-invoice QR found';
  const labels = {
    signature_verified: 'GST e-invoice QR: IRP signature verified and fields match the page',
    payload_matched: 'GST e-invoice QR: fields match the page, signature not checked (no IRP key supplied)',
    mismatch: 'GST e-invoice QR: does not match the page, rows held',
    signature_invalid: 'GST e-invoice QR: signature failed with the supplied key, rows held',
  };
  const base = labels[info.status] || 'GST e-invoice QR: status unknown';
  return info.irn ? `${base} / IRN ${String(info.irn).slice(0, 16)}` : base;
}

function printablePacket(report, caseName, seal, surveyorComments = []) {
  const kindLabels = typeof kinds !== 'undefined'
    ? kinds
    : { opening: 'Opening count', invoice: 'Purchase invoice', sale: 'Sales record', return: 'Supplier return' };
  const fmtSigned = typeof signed === 'function'
    ? signed
    : (n) => (n > 0 ? `+${n}` : String(n));
  const fmtSource = typeof sourceInfo === 'function'
    ? sourceInfo
    : (s) => [s.file, s.document_id, s.page ? `page ${s.page}` : '', s.line ? `line ${s.line}` : '', s.method,
        s.document_hash ? `SHA-256 ${s.document_hash.slice(0, 12)}` : ''].filter(Boolean).join(' / ');
  const fmtEquation = typeof stockEquation === 'function'
    ? stockEquation
    : (item) => (item.opening === null
        ? `Net movement: +${item.purchases} - ${item.sales} - ${item.returns} = ${item.net} ${item.base_unit}`
        : `${item.opening} + ${item.purchases} - ${item.sales} - ${item.returns} = ${item.balance} ${item.base_unit}`);
  const fmtMatch = typeof matchDetails === 'function'
    ? matchDetails
    : (entry) => [entry.match, entry.review_note ? `Review note: ${entry.review_note}` : ''].filter(Boolean).join(' / ');

  const doc = document.implementation.createHTMLDocument('StockProof evidence packet');
  doc.documentElement.lang = 'en-IN';
  const add = (parent, tag, text, className) => {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  };
  const charset = doc.createElement('meta');
  charset.setAttribute('charset', 'utf-8');
  doc.head.prepend(charset);
  const policy = add(doc.head, 'meta');
  policy.httpEquiv = 'Content-Security-Policy';
  policy.content = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
  add(doc.head, 'style', packetStyles);

  const header = add(doc.body, 'header');
  add(header, 'p', 'StockProof / Merchant insurance', 'eyebrow');
  add(header, 'h1', 'Stock evidence packet');
  add(header, 'p', caseName);
  add(header, 'p', `${report.start} to ${report.end}, inclusive`);
  add(header, 'p', `${report.status === 'reconciled' ? 'Reconciled' : 'Provisional'} / ${report.counted_rows} counted source rows`, 'state');
  add(header, 'p', report.coverage_attested ? 'The preparer attested to movement coverage for this period.' :
    'The preparer has not attested to full movement coverage.', 'notice');
  add(header, 'p', seal ? `Sealed version ${seal.version} / ${seal.sealed_at} / SHA-256 seal ${seal.seal}` :
    'Unsealed working copy. Save the case to seal a version.', 'notice');
  add(header, 'p', 'Keep the original documents with this packet. Quantities support stock reconstruction for review.', 'notice');

  const section = (title) => {
    const block = add(doc.body, 'section');
    add(block, 'h2', title);
    return block;
  };
  const table = (parent, headers, rows, css) => {
    const grid = add(parent, 'table', undefined, css);
    const head = add(add(grid, 'thead'), 'tr');
    for (const title of headers) add(head, 'th', title).scope = 'col';
    const body = add(grid, 'tbody');
    for (const values of rows) {
      const row = add(body, 'tr');
      for (const value of values) {
        const cell = add(row, 'td');
        if (value?.nodeType) cell.append(value);
        else cell.textContent = String(value);
      }
    }
  };
  const statuses = { read: 'Read', partial: 'Check lines', held: 'Held', duplicate: 'Duplicate' };
  const printSource = (parent, source) => {
    if (!source) return;
    add(parent, 'p', fmtSource(source), 'meta');
    if (source.issuer) add(parent, 'p', `Issuer: ${source.issuer}`, 'meta');
    if (source.text) add(parent, 'pre', source.text);
  };
  const printReview = (parent, entries, empty) => {
    if (!entries.length) add(parent, 'p', empty);
    for (const entry of entries) {
      const article = add(parent, 'article');
      const label = entry.item || entry.sku || entry.source?.file || 'Case review';
      add(article, 'p', [label, entry.date, entry.reason].filter(Boolean).join(' / '));
      printSource(article, entry.source);
      if (entry.review_note) add(article, 'p', `Review reason: ${entry.review_note}`, 'note');
      if (entry.ai_suggestion) add(article, 'p', `AI suggestion: ${entry.ai_suggestion.sku}`, 'note');
    }
  };

  const totals = section('Stock balances');
  if (report.stock.length) {
    table(totals, ['Product', 'Unit', 'Opening', 'Purchased', 'Sold', 'Returned', 'Supported balance'],
      report.stock.map((item) => [`${item.name} (${item.sku})`, item.base_unit, item.opening ?? 'Missing', item.purchases,
        item.sales, item.returns, item.balance ?? `${item.net} net movement`]));
  } else add(totals, 'p', 'No supported product movements.');

  const salvageRows = (report.stock || []).filter((item) => item.salvage);
  if (salvageRows.length) {
    const salvSection = section('Salvage and damage schedule (quantities only)');
    add(salvSection, 'p', 'Quantities declared by the preparer for surveyor verification. Does not determine admissibility, salvage value or claim payout.', 'meta');
    table(salvSection, ['Product', 'Unit', 'Supported balance', 'Damaged', 'Salvageable', 'Undamaged', 'Note'],
      salvageRows.map((item) => [
        `${item.name} (${item.sku})`, item.base_unit, item.balance,
        item.salvage.damaged, item.salvage.salvageable, item.salvage.undamaged, item.salvage.note || '-',
      ]));
  }

  const lines = section('Counted source lines');
  if (!report.stock.length) add(lines, 'p', 'No counted lines.');
  for (const item of report.stock) {
    add(lines, 'h3', `${item.name} (${item.sku})`);
    add(lines, 'p', fmtEquation(item), 'formula');
    for (const entry of item.evidence) {
      const article = add(lines, 'article');
      add(article, 'p', `${kindLabels[entry.kind]} / ${entry.date} / ${entry.quantity} ${entry.unit} x ${entry.factor} = ${fmtSigned(entry.contribution)}`, 'amount');
      printSource(article, entry.source);
      add(article, 'p', fmtMatch(entry), 'note');
    }
  }
  printReview(section(`Needs review (${report.review.length})`), report.review, 'No unresolved issues in this report.');
  printReview(section(`Outside period (${report.excluded.length})`), report.excluded, 'No date exclusions.');

  if (Array.isArray(report.checklist) && report.checklist.length) {
    const checkSection = section('Surveyor readiness checklist');
    table(checkSection, ['Status', 'Action', 'Details'],
      report.checklist.map((item) => [
        item.severity === 'ready' ? 'Ready' : (item.severity === 'warning' ? 'Check' : 'Action needed'),
        item.title,
        item.detail || '-',
      ]));
  }

  if (report.gstr2b) {
    const g = report.gstr2b;
    const gSection = section('GSTR-2B purchase coverage check');
    add(gSection, 'p', `${g.file} (SHA-256 ${g.hash}) / ${g.matched_count} matched, ${g.missing_from_uploads_count} in GSTR-2B not uploaded, ${g.missing_from_gstr2b_count} uploaded not in GSTR-2B. ${g.note}`, 'meta');
    if (g.missing_from_uploads && g.missing_from_uploads.length) {
      add(gSection, 'h3', 'In GSTR-2B for this period, not uploaded');
      table(gSection, ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Invoice value', 'Note'],
        g.missing_from_uploads.map((r) => [r.invoice_number, r.invoice_date, r.supplier_gstin || '-', r.supplier_name || '-',
          r.invoice_value !== null && r.invoice_value !== undefined ? String(r.invoice_value) : '-', r.reason]));
    }
    if (g.matched && g.matched.length) {
      add(gSection, 'h3', 'Matched between GSTR-2B and uploaded invoices');
      table(gSection, ['Invoice no', 'Date', 'Supplier GSTIN', 'Supplier', 'Uploaded file'],
        g.matched.map((r) => [r.invoice_number, r.invoice_date, r.supplier_gstin || '-', r.supplier_name || '-', r.uploaded_file]));
    }
    if (g.missing_from_gstr2b && g.missing_from_gstr2b.length) {
      add(gSection, 'h3', 'Uploaded purchase invoices not in GSTR-2B');
      table(gSection, ['Uploaded file', 'Document ID', 'Issuer', 'Note'],
        g.missing_from_gstr2b.map((r) => [r.uploaded_file, r.uploaded_document_id, r.uploaded_issuer, r.reason]));
    }
  }

  if (Array.isArray(surveyorComments) && surveyorComments.length) {
    const revSection = section(`Surveyor review notes (${surveyorComments.length})`);
    table(revSection, ['Time (UTC)', 'Reviewer', 'Decision', 'Row ID', 'Note'],
      surveyorComments.map((c) => [c.created_at, c.reviewer, c.unverified ? `${c.decision} (unverified, imported from bundle)` : c.decision, c.row_id, c.comment || '-']));
  }

  const registry = section('Source register');
  add(registry, 'p', 'SHA-256 identifies the source file bytes used for this calculation.', 'meta');
  table(registry, ['Source file', 'Type', 'Status', 'E-invoice QR', 'SHA-256'], report.documents.map((source) => {
    const hash = doc.createElement('code');
    hash.textContent = source.hash;
    return [source.name, kindLabels[source.kind], statuses[source.status], source.einvoice ? einvoiceLabel(source.einvoice) : '-', hash];
  }), 'registry');
  return '<!doctype html>\n' + doc.documentElement.outerHTML;
}

function printableCoverCheck(shop, coverCheck) {
  const fmtCurrency = (n) => {
    if (n === null || n === undefined) return 'Unknown';
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      maximumFractionDigits: 2,
      minimumFractionDigits: Number.isInteger(n) ? 0 : 2,
    }).format(n);
  };
  const labels = {
    adequate: 'Adequate',
    partial: 'Partial valuation',
    underinsured: 'Underinsured',
    unknown: 'Unknown',
  };
  const doc = document.implementation.createHTMLDocument('StockProof cover check summary');
  doc.documentElement.lang = 'en-IN';
  const add = (parent, tag, text, className) => {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  };
  const charset = doc.createElement('meta');
  charset.setAttribute('charset', 'utf-8');
  doc.head.prepend(charset);
  const policy = add(doc.head, 'meta');
  policy.httpEquiv = 'Content-Security-Policy';
  policy.content = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
  add(doc.head, 'style', packetStyles);

  const header = add(doc.body, 'header');
  add(header, 'p', 'StockProof / Cover check summary', 'eyebrow');
  add(header, 'h1', shop.name || 'Shop cover check');
  add(header, 'p', `As of ${coverCheck.as_of}${coverCheck.policy_number ? ` / Policy ${coverCheck.policy_number}` : ''}`);
  const signal = labels[coverCheck.adequacy] || 'Unknown';
  const gapText = coverCheck.gap !== null
    ? `${fmtCurrency(Math.abs(coverCheck.gap))} ${coverCheck.gap >= 0 ? 'headroom' : 'shortfall'}`
    : 'Unknown';
  add(header, 'p', `Cover signal: ${signal} / Documented stock value: ${fmtCurrency(coverCheck.stock_value)} / Sum insured: ${fmtCurrency(coverCheck.sum_insured)} (${gapText})`, 'state');
  if (coverCheck.notice) add(header, 'p', coverCheck.notice, 'notice');

  const section = (title) => {
    const block = add(doc.body, 'section');
    add(block, 'h2', title);
    return block;
  };
  const table = (parent, headers, rows) => {
    const grid = add(parent, 'table');
    const head = add(add(grid, 'thead'), 'tr');
    for (const title of headers) add(head, 'th', title).scope = 'col';
    const body = add(grid, 'tbody');
    for (const values of rows) {
      const row = add(body, 'tr');
      for (const value of values) add(row, 'td', String(value));
    }
  };

  const valSection = section('Documented stock valuation by product');
  if (Array.isArray(coverCheck.items) && coverCheck.items.length) {
    table(
      valSection,
      ['Product', 'Unit', 'Balance', 'Invoice cost/unit', 'Cost source', 'Documented value'],
      coverCheck.items.map((item) => {
        const src = item.cost_source
          ? `${item.cost_source.document_id} / ${item.cost_source.file} (${item.cost_source.date}, line ${item.cost_source.line})`
          : 'Not documented';
        return [
          `${item.name} (${item.sku})`,
          item.base_unit,
          item.balance !== null ? String(item.balance) : 'Missing',
          item.cost_per_unit !== null ? fmtCurrency(item.cost_per_unit) : '-',
          src,
          item.value !== null ? fmtCurrency(item.value) : '-',
        ];
      })
    );
  } else {
    add(valSection, 'p', 'No counted stock movements on or before this date.');
  }

  if (Array.isArray(coverCheck.unvalued_skus) && coverCheck.unvalued_skus.length) {
    const unval = section(`Unvalued SKUs (${coverCheck.unvalued_skus.length})`);
    add(unval, 'p', `Missing opening count or documented invoice unit cost: ${coverCheck.unvalued_skus.join(', ')}`);
  }
  if (Array.isArray(coverCheck.gaps_in_records) && coverCheck.gaps_in_records.length) {
    const gaps = section(`Record gaps (${coverCheck.gaps_in_records.length})`);
    add(gaps, 'p', `Weeks without uploaded records before ${coverCheck.as_of}: ${coverCheck.gaps_in_records.join(', ')}`);
  }
  return '<!doctype html>\n' + doc.documentElement.outerHTML;
}

function _csvCell(value, isNumeric = false) {
  if (value === null || value === undefined) return '';
  if (isNumeric && typeof value === 'number' && Number.isFinite(value)) return String(value);
  let text = String(value);
  if (/^[\s\u00a0]*[=+\-@\t\r\uff1d\uff0b\uff0d\uff20]/.test(text)) text = `'${text}`;
  if (/[",\n\r]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

function stockScheduleCsv(report, caseName, seal) {
  const headers = [
    'case', 'period_start', 'period_end', 'status', 'seal_version', 'seal_prefix',
    'sku', 'product', 'base_unit', 'opening', 'purchased', 'sold', 'returned',
    'supported_balance', 'net_movement', 'evidence_rows',
    'damaged', 'salvageable', 'undamaged',
  ];
  const lines = [headers.join(',')];
  const version = seal ? seal.version : '';
  const sealPrefix = seal && seal.seal ? seal.seal.slice(0, 16) : '';
  for (const item of report.stock || []) {
    const salv = item.salvage || {};
    lines.push([
      _csvCell(caseName || ''),
      _csvCell(report.start || ''),
      _csvCell(report.end || ''),
      _csvCell(report.status || ''),
      _csvCell(version, true),
      _csvCell(sealPrefix),
      _csvCell(item.sku),
      _csvCell(item.name),
      _csvCell(item.base_unit),
      _csvCell(item.opening, true),
      _csvCell(item.purchases, true),
      _csvCell(item.sales, true),
      _csvCell(item.returns, true),
      _csvCell(item.balance, true),
      _csvCell(item.net, true),
      _csvCell((item.evidence || []).length, true),
      _csvCell(salv.damaged, true),
      _csvCell(salv.salvageable, true),
      _csvCell(salv.undamaged, true),
    ].join(','));
  }
  return `${lines.join('\r\n')}\r\n`;
}

function evidenceLinesCsv(report, caseName, seal, redactedExcerpts = null) {
  const headers = [
    'case', 'period_start', 'period_end', 'status', 'seal_version',
    'sku', 'product', 'base_unit', 'kind', 'date',
    'quantity', 'unit', 'factor', 'signed_contribution',
    'match_method', 'review_note', 'document_id', 'issuer', 'file',
    'page', 'line', 'extraction_method', 'reader_trace', 'ocr_confidence', 'source_sha256', 'raw_excerpt',
  ];
  const lines = [headers.join(',')];
  const version = seal ? seal.version : '';
  for (const item of report.stock || []) {
    for (const entry of item.evidence || []) {
      const src = entry.source || {};
      const excerpt = redactedExcerpts && redactedExcerpts[entry.id] !== undefined
        ? redactedExcerpts[entry.id]
        : (src.text || '');
      lines.push([
        _csvCell(caseName || ''),
        _csvCell(report.start || ''),
        _csvCell(report.end || ''),
        _csvCell(report.status || ''),
        _csvCell(version, true),
        _csvCell(item.sku),
        _csvCell(item.name),
        _csvCell(item.base_unit),
        _csvCell(entry.kind || ''),
        _csvCell(entry.date || ''),
        _csvCell(entry.quantity, true),
        _csvCell(entry.unit || ''),
        _csvCell(entry.factor, true),
        _csvCell(entry.contribution, true),
        _csvCell(entry.match || ''),
        _csvCell(entry.review_note || ''),
        _csvCell(src.document_id || ''),
        _csvCell(src.issuer || ''),
        _csvCell(src.file || ''),
        _csvCell(src.page ?? '', true),
        _csvCell(src.line ?? '', true),
        _csvCell(src.method || ''),
        _csvCell(src.reader || ''),
        _csvCell(src.confidence ?? '', true),
        _csvCell(src.document_hash || ''),
        _csvCell(excerpt),
      ].join(','));
    }
  }
  return `${lines.join('\r\n')}\r\n`;
}

function coverCheckCsv(shop, coverCheck) {
  const headers = [
    'shop_name', 'policy_number', 'as_of', 'cover_signal', 'sum_insured',
    'sku', 'product', 'base_unit', 'balance', 'invoice_unit_cost', 'documented_value',
    'cost_document_id', 'cost_file', 'cost_date', 'cost_line',
  ];
  const lines = [headers.join(',')];
  for (const item of (coverCheck && coverCheck.items) || []) {
    const src = item.cost_source || {};
    lines.push([
      _csvCell((shop && shop.name) || ''),
      _csvCell((coverCheck && coverCheck.policy_number) || ''),
      _csvCell((coverCheck && coverCheck.as_of) || ''),
      _csvCell((coverCheck && coverCheck.adequacy) || ''),
      _csvCell(coverCheck ? coverCheck.sum_insured : '', true),
      _csvCell(item.sku),
      _csvCell(item.name),
      _csvCell(item.base_unit),
      _csvCell(item.balance, true),
      _csvCell(item.cost_per_unit, true),
      _csvCell(item.value, true),
      _csvCell(src.document_id || ''),
      _csvCell(src.file || ''),
      _csvCell(src.date || ''),
      _csvCell(src.line ?? '', true),
    ].join(','));
  }
  return `${lines.join('\r\n')}\r\n`;
}

function brokerPortfolioCsv(summary) {
  const headers = [
    'shop_name', 'policy_number', 'as_of', 'readiness_score', 'gap_weeks',
    'claim_ready', 'documented_stock_value', 'sum_insured', 'cover_signal',
  ];
  const lines = [headers.join(',')];
  for (const row of (summary && summary.shops) || []) {
    lines.push([
      _csvCell(row.name),
      _csvCell(row.policy_number || ''),
      _csvCell(row.as_of || ''),
      _csvCell(row.readiness_score, true),
      _csvCell(row.gap_weeks, true),
      _csvCell(row.claim_ready ? 'Ready' : 'Needs records'),
      _csvCell(row.stock_value, true),
      _csvCell(row.sum_insured, true),
      _csvCell(row.adequacy || ''),
    ].join(','));
  }
  return `${lines.join('\r\n')}\r\n`;
}
