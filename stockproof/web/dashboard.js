/* StockProof - Stock Ledger and Cover Check Dashboard */
'use strict';

const D = {
  shops: [],
  current: null,
  position: null,
  selectedPosSku: null,
  coverCheck: null,
  brokerSummary: null,
  asOf: '',
  section: 'shops',
  busy: false,
  notice: null,
};

function dApi(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  return fetch(path, opts).then((r) =>
    r.json().then((d) => (r.ok ? d : Promise.reject(new Error(d.error || 'Request failed.'))))
  );
}

function setDNotice(msg, isError = false) {
  D.notice = msg ? { text: msg, isError } : null;
}

function dBusy(fn) {
  if (D.busy) return Promise.resolve();
  D.busy = true;
  renderDashboard();
  return Promise.resolve()
    .then(fn)
    .catch((e) => setDNotice(e.error || e.message || 'Something went wrong.', true))
    .finally(() => {
      D.busy = false;
      renderDashboard();
    });
}

function defaultAsOf(shop) {
  return (shop && shop.latest_document_date) || new Date().toISOString().slice(0, 10);
}

function refreshShops() {
  return dApi('GET', '/api/shops').then((d) => {
    D.shops = d.shops || [];
    if (window.StockProofApp && typeof window.StockProofApp.refreshHistory === 'function') {
      window.StockProofApp.refreshHistory();
    }
  });
}

function loadBrokerSummary() {
  return dApi('GET', '/api/broker/summary').then((summary) => {
    D.brokerSummary = summary;
    D.section = 'broker';
  });
}

function createShop(name, catalog, sumInsured, policyNumber) {
  return dApi('POST', '/api/shops', {
    name,
    catalog,
    sum_insured: sumInsured,
    policy_number: policyNumber,
  }).then(async (created) => {
    await refreshShops();
    await openShop(created.id);
    setDNotice(`Shop "${created.name}" created.`);
  });
}

function updateShopPolicy(shopId, sumInsured, policyNumber) {
  return dApi('POST', `/api/shops/${shopId}`, {
    sum_insured: sumInsured,
    policy_number: policyNumber,
  }).then(async () => {
    await refreshShops();
    await openShop(shopId);
    setDNotice('Policy details updated.');
  });
}

function updateShopCatalog(shopId, catalogText) {
  return dApi('POST', `/api/shops/${shopId}`, {
    catalog: catalogText,
  }).then(async () => {
    await refreshShops();
    await openShop(shopId);
    setDNotice('Shop catalog updated.');
  });
}

function deleteShop(id) {
  return dApi('DELETE', `/api/shops/${id}`).then(async () => {
    if (D.current && D.current.id === id) {
      D.current = null;
      D.position = null;
      D.coverCheck = null;
      D.asOf = '';
      D.section = 'shops';
    }
    await refreshShops();
    setDNotice('Shop and its ledger entries were deleted.');
  });
}

function openShop(id) {
  return dApi('GET', `/api/shops/${id}`).then((shop) => {
    D.current = shop;
    D.asOf = defaultAsOf(shop);
    D.position = null;
    D.coverCheck = null;
    D.section = 'detail';
  });
}

function loadPosition(shopId, asOf) {
  const date = asOf || D.asOf || defaultAsOf(D.current);
  D.asOf = date;
  const query = date ? `?as_of=${encodeURIComponent(date)}` : '';
  return dApi('GET', `/api/shops/${shopId}/position${query}`).then((pos) => {
    D.position = pos;
    D.selectedPosSku = pos.stock && pos.stock.length ? pos.stock[0].sku : null;
    D.asOf = pos.as_of;
    D.section = 'position';
  });
}

function loadCoverCheck(shopId, asOf) {
  const date = asOf || D.asOf || defaultAsOf(D.current);
  D.asOf = date;
  const query = date ? `?as_of=${encodeURIComponent(date)}` : '';
  return dApi('GET', `/api/shops/${shopId}/cover-check${query}`).then((cc) => {
    D.coverCheck = cc;
    D.asOf = cc.as_of;
    D.section = 'cover';
  });
}

function openInClaimPack(shopId, asOf) {
  const date = asOf || D.asOf || defaultAsOf(D.current);
  const query = date ? `?as_of=${encodeURIComponent(date)}` : '';
  return dApi('GET', `/api/shops/${shopId}/claim-inputs${query}`).then(async (data) => {
    if (typeof window.loadLedgerIntoWorkspace === 'function') {
      await window.loadLedgerIntoWorkspace(data);
      setDNotice(`Loaded ${data.files.length} ledger files into the claim pack workspace.`);
    }
  });
}

async function uploadDocuments(shopId, fileList, fallbackKind, fallbackDate) {
  const files = [...(fileList || [])];
  if (!files.length) throw new Error('Select at least one file to upload.');
  if (files.length > 25) throw new Error('Upload up to 25 documents per batch.');
  const multi = files.length > 1;
  let added = 0;
  let skipped = 0;
  for (const file of files) {
    const data = await fileToBase64(file);
    let kind = fallbackKind;
    let docDate = fallbackDate;
    if (multi) {
      try {
        const detected = await dApi('POST', '/api/detect-kind', { name: file.name, content: data });
        if (detected && detected.kind) kind = detected.kind;
        if (detected && detected.document_date) docDate = detected.document_date;
      } catch {
        // Fall back to form defaults when content detection cannot inspect a file.
      }
    }
    const res = await dApi('POST', `/api/shops/${shopId}/documents`, {
      name: file.name,
      kind,
      content: data,
      date: docDate,
    });
    if (res && res.duplicate) skipped += 1;
    else added += 1;
  }
  await refreshShops();
  await openShop(shopId);
  if (added === 0 && skipped > 0) {
    setDNotice(skipped === 1 ? `${files[0].name} is already in the ledger.` : `All ${skipped} selected files are already in the ledger.`);
  } else if (skipped > 0) {
    setDNotice(`Added ${added} ${added === 1 ? 'document' : 'documents'} to the ledger (${skipped} already in ledger skipped).`);
  } else {
    setDNotice(files.length === 1 ? `Added ${files[0].name} to the ledger.` : `Added ${files.length} documents to the ledger.`);
  }
}

async function removeLedgerEntry(shopId, entryId, fileName) {
  await dApi('DELETE', `/api/shops/${shopId}/documents/${entryId}`);
  await refreshShops();
  await openShop(shopId);
  setDNotice(`Removed ${fileName} from the ledger.`);
}

async function rememberShopAlias(shopId, alias, sku, note, reloadPosition = false) {
  await dApi('POST', `/api/shops/${shopId}/aliases`, { alias, sku, note });
  await refreshShops();
  const shop = await dApi('GET', `/api/shops/${shopId}`);
  D.current = shop;
  if (reloadPosition) {
    await loadPosition(shopId, D.asOf);
  } else {
    D.section = 'detail';
  }
  setDNotice(`Remembered "${alias}" as ${sku} for future uploads.`);
}

async function removeShopAlias(shopId, aliasId, aliasLabel) {
  await dApi('DELETE', `/api/shops/${shopId}/aliases/${aliasId}`);
  await openShop(shopId);
  setDNotice(`Removed remembered alias "${aliasLabel}".`);
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(new Error('Could not read the selected file.'));
    reader.readAsDataURL(file);
  });
}

async function loadLedgerDemo() {
  const demo = await dApi('GET', '/api/ledger-demo');
  const shop = await dApi('POST', '/api/shops', {
    name: 'Verma General Store',
    catalog: demo.catalog,
    sum_insured: demo.sum_insured,
    policy_number: demo.policy_number,
  });
  for (const week of demo.weeks) {
    for (const f of week.files) {
      const resp = await fetch(f.url);
      if (!resp.ok) throw new Error(`Could not fetch ${f.name}.`);
      const blob = await resp.blob();
      const data = await fileToBase64(new File([blob], f.name));
      await dApi('POST', `/api/shops/${shop.id}/documents`, {
        name: f.name,
        kind: f.kind,
        content: data,
        date: f.date,
      });
    }
  }
  await refreshShops();
  await openShop(shop.id);
  setDNotice('Demo shop loaded with opening count and 3 weeks of records.');
}

/* --- Rendering --- */

function renderDashboard() {
  const root = document.getElementById('dashboard-root');
  if (!root) return;
  root.replaceChildren();

  const nav = dEl('div', 'd-nav');
  nav.setAttribute('role', 'tablist');
  nav.setAttribute('aria-label', 'Stock ledger views');
  nav.append(
    dBtn('Shops', () => {
      setDNotice('');
      D.section = 'shops';
      renderDashboard();
    }, D.section === 'shops' || D.section === 'new-shop'),
    dBtn('Broker overview', () => {
      setDNotice('');
      dBusy(loadBrokerSummary);
    }, D.section === 'broker')
  );
  if (D.current) {
    nav.append(
      dBtn(D.current.name, () => {
        setDNotice('');
        D.section = 'detail';
        renderDashboard();
      }, D.section === 'detail'),
      dBtn('Position', () => {
        setDNotice('');
        dBusy(() => loadPosition(D.current.id, D.asOf));
      }, D.section === 'position'),
      dBtn('Cover check', () => {
        setDNotice('');
        dBusy(() => loadCoverCheck(D.current.id, D.asOf));
      }, D.section === 'cover')
    );
  }
  root.append(nav);

  if (D.notice && D.notice.text) {
    const notice = dEl('div', `notice d-notice-bar${D.notice.isError ? ' error' : ''}`, D.notice.text);
    notice.id = 'd-notice';
    notice.setAttribute('role', 'status');
    root.append(notice);
  }

  if (D.busy) {
    root.append(dEl('p', 'd-busy', 'Working...'));
    return;
  }

  if (D.section === 'shops') renderShopList(root);
  else if (D.section === 'broker') renderBrokerSummary(root);
  else if (D.section === 'new-shop') renderNewShopForm(root);
  else if (D.section === 'detail') renderShopDetail(root);
  else if (D.section === 'position') renderPosition(root);
  else if (D.section === 'cover') renderCoverCheck(root);
}

function renderBrokerSummary(root) {
  const summary = D.brokerSummary;
  if (!summary) return;
  const header = dEl('div', 'd-header');
  header.append(dEl('h3', '', 'Broker portfolio readiness'));
  if (summary.shops && summary.shops.length && typeof brokerPortfolioCsv === 'function') {
    header.append(dBtn('Export broker CSV', () => {
      const csv = brokerPortfolioCsv(summary);
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'stockproof-broker-portfolio.csv';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));
  }
  root.append(header);
  const stats = dEl('div', 'd-info-grid');
  stats.append(
    infoCell('Registered shops', String(summary.total_shops)),
    infoCell('Claim-ready', String(summary.claim_ready_shops), summary.claim_ready_shops ? 'd-badge-ok' : 'd-badge-unknown'),
    infoCell('Underinsured', String(summary.underinsured_shops), summary.underinsured_shops ? 'd-badge-warn' : 'd-badge-ok'),
    infoCell('Documented stock', formatINR(summary.total_documented_stock_value)),
    infoCell('Total sum insured', formatINR(summary.total_sum_insured))
  );
  root.append(stats);

  if (summary.notice) root.append(dEl('p', 'd-compliance', summary.notice));

  if (!summary.shops.length) {
    root.append(dEl('p', 'd-empty', 'No shops registered yet. Load the demo shop or create a shop to inspect portfolio readiness.'));
    return;
  }

  const table = dEl('table', 'd-table');
  const thead = dEl('thead');
  const headRow = dEl('tr');
  for (const h of ['Shop', 'Policy', 'Readiness', 'Claim-ready', 'Stock value', 'Sum insured', 'Cover signal', 'Action']) {
    headRow.append(dEl('th', '', h));
  }
  thead.append(headRow);
  const tbody = dEl('tbody');
  for (const row of summary.shops) {
    const tr = dEl('tr');
    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'text-button';
    openBtn.textContent = 'Open';
    openBtn.addEventListener('click', () => {
      setDNotice('');
      dBusy(() => openShop(row.shop_id));
    });
    const actTd = dEl('td');
    actTd.append(openBtn);
    tr.append(
      dEl('td', '', row.name),
      dEl('td', '', row.policy_number || '-'),
      dEl('td', 'num', `${row.readiness_score}%`),
      dEl('td', '', row.claim_ready ? 'Ready' : 'Needs records'),
      dEl('td', 'num', row.stock_value !== null ? formatINR(row.stock_value) : '-'),
      dEl('td', 'num', row.sum_insured !== null ? formatINR(row.sum_insured) : '-'),
      dEl('td', '', row.adequacy),
      actTd
    );
    tbody.append(tr);
  }
  table.append(thead, tbody);
  root.append(wrapTable(table));
}

function renderShopList(root) {
  const header = dEl('div', 'd-header');
  header.append(dEl('h3', '', 'Your shops'));
  const actions = dEl('div', 'd-actions');
  actions.append(
    dBtn('Load demo shop', () => {
      setDNotice('');
      dBusy(loadLedgerDemo);
    }),
    dBtn('New shop', () => {
      setDNotice('');
      D.section = 'new-shop';
      renderDashboard();
    })
  );
  header.append(actions);
  root.append(header);

  if (!D.shops.length) {
    root.append(dEl('p', 'd-empty', 'No shops yet. Create one or load the demo shop.'));
    return;
  }

  const list = dEl('div', 'd-shop-list');
  for (const shop of D.shops) {
    const card = dEl('div', 'd-shop-card');
    card.append(dEl('h3', '', shop.name));
    const meta = dEl('div', 'd-meta');
    if (shop.policy_number) meta.append(dEl('span', 'd-tag', shop.policy_number));
    if (shop.sum_insured !== null && shop.sum_insured !== undefined) {
      meta.append(dEl('span', 'd-tag', `Sum insured: ${formatINR(shop.sum_insured)}`));
    }
    meta.append(dEl('span', 'd-tag', `${shop.entries || 0} docs`));
    card.append(meta);
    const foot = dEl('div', 'd-foot');
    const openButton = dBtn('Open', () => {
      setDNotice('');
      dBusy(() => openShop(shop.id));
    });
    openButton.setAttribute('aria-label', `Open shop ${shop.name}`);
    const deleteButton = dBtn('Delete', () => {
      if (window.confirm(`Delete "${shop.name}" and all its ledger entries?`)) {
        setDNotice('');
        dBusy(() => deleteShop(shop.id));
      }
    }, false, true);
    deleteButton.setAttribute('aria-label', `Delete shop ${shop.name}`);
    foot.append(openButton, deleteButton);
    card.append(foot);
    list.append(card);
  }
  root.append(list);
}

function renderNewShopForm(root) {
  const form = dEl('form', 'd-form');
  form.append(dEl('h3', '', 'Create a new shop'));

  const nameLabel = dEl('label', '', 'Shop name');
  const nameIn = inp('e.g. Verma General Store', 'text');
  nameIn.required = true;
  nameIn.maxLength = 120;
  nameLabel.append(nameIn);

  const catalogLabel = dEl('label', '', 'Catalog CSV');
  const catalogIn = dEl('textarea', 'd-textarea');
  catalogIn.placeholder = 'sku,name,base_unit,aliases';
  catalogIn.rows = 6;
  catalogIn.required = true;
  const mainCatalog = document.getElementById('catalog');
  if (mainCatalog && mainCatalog.value.trim()) catalogIn.value = mainCatalog.value.trim();
  catalogLabel.append(catalogIn);

  const sumLabel = dEl('label', '', 'Sum insured in INR (optional)');
  const sumIn = inp('e.g. 250000', 'number');
  sumIn.min = '0';
  sumIn.step = '1';
  sumLabel.append(sumIn);

  const polLabel = dEl('label', '', 'Policy number (optional)');
  const polIn = inp('e.g. PIB-2026-VGS-001', 'text');
  polIn.maxLength = 64;
  polLabel.append(polIn);

  const submit = dBtn('Create shop', null, true);
  submit.type = 'submit';
  const cancel = dBtn('Cancel', () => {
    setDNotice('');
    D.section = 'shops';
    renderDashboard();
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = nameIn.value.trim();
    const catalog = catalogIn.value.trim();
    if (!name || !catalog) {
      setDNotice('Shop name and catalog CSV are required.', true);
      renderDashboard();
      return;
    }
    const rawSum = sumIn.value.trim();
    const sumVal = rawSum === '' ? null : Number(rawSum);
    const polVal = polIn.value.trim() || null;
    setDNotice('');
    dBusy(() => createShop(name, catalog, sumVal, polVal));
  });

  form.append(nameLabel, catalogLabel, sumLabel, polLabel, dEl('div', 'd-actions', '', [submit, cancel]));
  root.append(form);
}

function renderShopDetail(root) {
  const shop = D.current;
  if (!shop) return;
  root.append(dEl('h3', '', shop.name));

  const info = dEl('div', 'd-info-grid');
  info.append(
    infoCell('Policy', shop.policy_number || '-'),
    infoCell('Sum insured', shop.sum_insured !== null && shop.sum_insured !== undefined ? formatINR(shop.sum_insured) : '-'),
    infoCell('Documents', String(shop.entries)),
    infoCell('Latest doc', shop.latest_document_date || '-')
  );
  root.append(info);

  const actions = dEl('div', 'd-actions');
  actions.style.marginBottom = '18px';
  actions.append(
    dBtn('Scan invoice to DB', () => {
      if (window.StockProofAndroid && typeof window.StockProofAndroid.openCameraScan === 'function') {
        window.StockProofAndroid.openCameraScan('ledger');
      } else {
        setDNotice('Use the Android app Scan button or upload a photo below.');
      }
    }),
    dBtn('View position', () => {
      setDNotice('');
      dBusy(() => loadPosition(shop.id, D.asOf));
    }, true),
    dBtn('Run cover check', () => {
      setDNotice('');
      dBusy(() => loadCoverCheck(shop.id, D.asOf));
    }),
    dBtn('Open in claim pack', () => {
      setDNotice('');
      dBusy(() => openInClaimPack(shop.id, D.asOf));
    })
  );
  root.append(actions);

  const policyHeading = dEl('h3', '', 'Policy and sum insured');
  root.append(policyHeading);
  const policyForm = dEl('form', 'd-policy-form');
  const sumLabel = dEl('label', '', 'Sum insured (INR)');
  const sumIn = inp('e.g. 250000', 'number');
  sumIn.min = '0';
  sumIn.step = '1';
  if (shop.sum_insured !== null && shop.sum_insured !== undefined) sumIn.value = String(shop.sum_insured);
  sumLabel.append(sumIn);

  const polLabel = dEl('label', '', 'Policy number');
  const polIn = inp('Policy reference', 'text');
  polIn.maxLength = 64;
  if (shop.policy_number) polIn.value = shop.policy_number;
  polLabel.append(polIn);

  const savePolicy = dBtn('Save policy', null);
  savePolicy.type = 'submit';
  policyForm.append(sumLabel, polLabel, savePolicy);
  policyForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const rawSum = sumIn.value.trim();
    const sumVal = rawSum === '' ? null : Number(rawSum);
    const polVal = polIn.value.trim() || null;
    setDNotice('');
    dBusy(() => updateShopPolicy(shop.id, sumVal, polVal));
  });
  root.append(policyForm);

  const catDetails = dEl('details', 'source');
  catDetails.id = 'd-shop-catalog';
  catDetails.style.marginBottom = '16px';
  const catSummary = dEl('summary');
  const skuCount = (shop.catalog_products || []).length;
  catSummary.append(dEl('strong', '', `Product catalog (${skuCount} SKU${skuCount === 1 ? '' : 's'})`), dEl('span', '', 'Edit SKUs and aliases'));
  catDetails.append(catSummary);
  const catForm = dEl('form');
  catForm.style.marginTop = '10px';
  const catLabel = dEl('label', '', 'Shop catalog CSV');
  const catArea = dEl('textarea', 'd-textarea');
  catArea.rows = 6;
  catArea.spellcheck = false;
  catArea.required = true;
  catArea.value = shop.catalog || '';
  catLabel.append(catArea);
  const saveCatBtn = dBtn('Save catalog', null);
  saveCatBtn.type = 'submit';
  catForm.append(catLabel, saveCatBtn);
  catForm.addEventListener('submit', (event) => {
    event.preventDefault();
    setDNotice('');
    dBusy(() => updateShopCatalog(shop.id, catArea.value.trim()));
  });
  catDetails.append(catForm);
  root.append(catDetails);

  if (shop.weeks && shop.weeks.length) {
    root.append(dEl('h3', '', 'Week coverage'));
    const table = dEl('table', 'd-table');
    const thead = dEl('thead');
    const headRow = dEl('tr');
    for (const h of ['Week', 'Documents', 'Kinds']) headRow.append(dEl('th', '', h));
    thead.append(headRow);
    const tbody = dEl('tbody');
    for (const w of shop.weeks) {
      const tr = dEl('tr');
      tr.append(dEl('td', '', w.week), dEl('td', '', String(w.documents)), dEl('td', '', w.kinds.join(', ')));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    root.append(wrapTable(table));
  }

  if (shop.documents && shop.documents.length) {
    root.append(dEl('h3', '', 'Ledger documents'));
    const table = dEl('table', 'd-table');
    const thead = dEl('thead');
    const headRow = dEl('tr');
    for (const h of ['Date', 'Week', 'File', 'Type', 'Action']) headRow.append(dEl('th', '', h));
    thead.append(headRow);
    const tbody = dEl('tbody');
    for (const doc of shop.documents) {
      const tr = dEl('tr');
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'text-button';
      removeBtn.textContent = 'Remove';
      removeBtn.setAttribute('aria-label', `Remove ${doc.file_name}`);
      removeBtn.addEventListener('click', () => {
        setDNotice('');
        dBusy(() => removeLedgerEntry(shop.id, doc.id, doc.file_name));
      });
      const actionTd = dEl('td');
      actionTd.append(removeBtn);
      tr.append(
        dEl('td', '', doc.document_date),
        dEl('td', '', doc.week),
        dEl('td', '', doc.file_name),
        dEl('td', '', doc.file_kind),
        actionTd
      );
      tbody.append(tr);
    }
    table.append(thead, tbody);
    root.append(wrapTable(table));
  }

  root.append(dEl('h3', '', 'Remembered item aliases'));
  if (shop.aliases && shop.aliases.length) {
    const table = dEl('table', 'd-table');
    const thead = dEl('thead');
    const headRow = dEl('tr');
    for (const h of ['Shorthand alias', 'Catalog SKU', 'Reason', 'Action']) headRow.append(dEl('th', '', h));
    thead.append(headRow);
    const tbody = dEl('tbody');
    for (const a of shop.aliases) {
      const tr = dEl('tr');
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'text-button';
      removeBtn.textContent = 'Remove';
      removeBtn.setAttribute('aria-label', `Remove alias ${a.alias}`);
      removeBtn.addEventListener('click', () => {
        setDNotice('');
        dBusy(() => removeShopAlias(shop.id, a.id, a.alias));
      });
      const actionTd = dEl('td');
      actionTd.append(removeBtn);
      tr.append(dEl('td', '', a.alias), dEl('td', '', a.sku), dEl('td', '', a.note), actionTd);
      tbody.append(tr);
    }
    table.append(thead, tbody);
    root.append(wrapTable(table));
  } else {
    root.append(dEl('p', 'small', 'No remembered aliases yet. Map an unfamiliar shorthand once to reuse it every week.'));
  }

  const aliasForm = dEl('form', 'd-policy-form');
  const aliasLabel = dEl('label', '', 'Shorthand name');
  const aliasIn = inp('e.g. JH-BDL', 'text');
  aliasIn.required = true;
  aliasIn.maxLength = 120;
  aliasLabel.append(aliasIn);

  const skuLabel = dEl('label', '', 'Catalog SKU');
  const skuSel = document.createElement('select');
  for (const p of shop.catalog_products || []) {
    const o = document.createElement('option');
    o.value = p.sku;
    o.textContent = `${p.name} (${p.sku})`;
    skuSel.append(o);
  }
  skuLabel.append(skuSel);

  const noteLabel = dEl('label', '', 'Reason');
  const noteIn = inp('Checked shelf label', 'text');
  noteIn.required = true;
  noteIn.minLength = 4;
  noteIn.maxLength = 250;
  noteLabel.append(noteIn);

  const aliasBtn = dBtn('Remember alias', null);
  aliasBtn.type = 'submit';
  aliasForm.append(aliasLabel, skuLabel, noteLabel, aliasBtn);
  aliasForm.addEventListener('submit', (event) => {
    event.preventDefault();
    setDNotice('');
    dBusy(() => rememberShopAlias(shop.id, aliasIn.value.trim(), skuSel.value, noteIn.value.trim(), false));
  });
  root.append(aliasForm);

  root.append(dEl('h3', '', 'Add document(s)'));
  const uploadForm = dEl('form', 'd-upload-row');
  const fileLabel = dEl('label', '', 'Source file(s)');
  const fileIn = document.createElement('input');
  fileIn.type = 'file';
  fileIn.multiple = true;
  fileIn.accept = '.csv,.txt,.pdf,.png,.jpg,.jpeg';
  fileLabel.append(fileIn);

  const kindLabel = dEl('label', '', 'Document type');
  const kindSel = document.createElement('select');
  for (const k of ['invoice', 'sale', 'opening', 'return']) {
    const o = document.createElement('option');
    o.value = k;
    o.textContent = k;
    kindSel.append(o);
  }
  kindLabel.append(kindSel);

  const dateLabel = dEl('label', '', 'Document date');
  const dateIn = inp('', 'date');
  dateIn.value = shop.latest_document_date || new Date().toISOString().slice(0, 10);
  dateLabel.append(dateIn);

  const detectHint = dEl('p', 'small', '');
  detectHint.hidden = true;

  fileIn.addEventListener('change', async () => {
    const selectedFiles = [...(fileIn.files || [])];
    if (!selectedFiles.length) {
      detectHint.hidden = true;
      return;
    }
    if (selectedFiles.length > 1) {
      detectHint.textContent = `${selectedFiles.length} files selected. Each file's type and date will be auto-detected on upload.`;
      detectHint.hidden = false;
      return;
    }
    const [selected] = selectedFiles;
    try {
      const content = await fileToBase64(selected);
      const detected = await dApi('POST', '/api/detect-kind', { name: selected.name, content });
      const notes = [];
      if (detected && detected.kind) {
        kindSel.value = detected.kind;
        notes.push(`type ${detected.kind} (${detected.method})`);
      }
      if (detected && detected.document_date) {
        dateIn.value = detected.document_date;
        notes.push(`date ${detected.document_date}`);
      }
      if (notes.length) {
        detectHint.textContent = `Auto-detected ${notes.join(', ')}.`;
        detectHint.hidden = false;
      }
    } catch {
      // Keep current selection when content detection cannot infer a kind.
    }
  });

  const uploadBtn = dBtn('Upload', null);
  uploadBtn.type = 'submit';
  uploadForm.append(fileLabel, kindLabel, dateLabel, uploadBtn);
  uploadForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!fileIn.files.length) {
      setDNotice('Select a file to upload.', true);
      renderDashboard();
      return;
    }
    if (!dateIn.value) {
      setDNotice('Pick a document date.', true);
      renderDashboard();
      return;
    }
    setDNotice('');
    dBusy(() => uploadDocuments(shop.id, fileIn.files, kindSel.value, dateIn.value));
  });
  root.append(uploadForm, detectHint);
}

function renderAsOfBar(currentDate, onRefresh, shopId) {
  const bar = dEl('form', 'd-as-of-bar');
  const label = dEl('label', '', 'As-of date');
  const dateIn = inp('', 'date');
  dateIn.value = currentDate || '';
  dateIn.required = true;
  label.append(dateIn);
  const refresh = dBtn('Update date', null);
  refresh.type = 'submit';
  const claimBtn = dBtn('Open in claim pack', () => {
    setDNotice('');
    dBusy(() => openInClaimPack(shopId, dateIn.value));
  });
  bar.append(label, refresh, claimBtn);
  bar.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!dateIn.value) return;
    setDNotice('');
    onRefresh(dateIn.value);
  });
  return bar;
}

function renderPosition(root) {
  const pos = D.position;
  if (!pos || !D.current) return;
  const header = dEl('div', 'd-header');
  header.append(dEl('h3', '', `Stock position as of ${pos.as_of}`));
  if (pos.stock && pos.stock.length && typeof stockScheduleCsv === 'function') {
    header.append(dBtn('Export position CSV', () => {
      const csv = stockScheduleCsv(
        { start: pos.start || pos.as_of, end: pos.as_of, status: pos.status || 'provisional', stock: pos.stock },
        D.current.name,
        null
      );
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `stockproof-position-${pos.as_of}.csv`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));
  }
  root.append(header);
  root.append(renderAsOfBar(pos.as_of, (date) => dBusy(() => loadPosition(D.current.id, date)), D.current.id));

  const readiness = pos.readiness || { covered_weeks: 0, total_weeks: 0, score: 0 };
  const summary = dEl('div', 'd-info-grid');
  summary.append(
    infoCell('Status', pos.status || 'provisional'),
    infoCell('Documents', String(pos.documents)),
    infoCell('Counted rows', String(pos.counted_rows || 0)),
    infoCell('Record readiness', readiness.total_weeks ? `${readiness.score}% (${readiness.covered_weeks}/${readiness.total_weeks} wk)` : '-')
  );
  root.append(summary);

  if (Array.isArray(pos.checklist) && pos.checklist.length) {
    const checkBox = dEl('div', 'readiness-box');
    checkBox.id = 'd-pos-checklist';
    checkBox.append(dEl('h3', '', 'Surveyor readiness checklist'));
    const ul = document.createElement('ul');
    for (const item of pos.checklist) {
      const li = dEl('li', item.severity === 'ready' ? 'check-ready' : 'check-blocker');
      li.append(
        dEl('span', `pill ${item.severity === 'ready' ? 'reconciled' : 'held'}`, item.severity === 'ready' ? 'Ready' : 'Action needed'),
        dEl('strong', '', ` ${item.title}`),
        dEl('span', 'small', item.detail ? ` - ${item.detail}` : '')
      );
      ul.append(li);
    }
    checkBox.append(ul);
    root.append(checkBox);
  }

  if (pos.gaps && pos.gaps.length) {
    root.append(dEl('h3', '', 'Gaps in records'));
    const gapList = dEl('div', 'd-gap-list');
    for (const g of pos.gaps) gapList.append(dEl('span', 'd-tag d-tag-warn', g));
    root.append(gapList);
  }

  if (pos.stock && pos.stock.length) {
    root.append(dEl('h3', '', 'Stock by product'));
    const table = dEl('table', 'd-table');
    const thead = dEl('thead');
    const headRow = dEl('tr');
    for (const h of ['SKU', 'Name', 'Opening', 'Purchases', 'Sales', 'Returns', 'Balance', 'Unit']) {
      headRow.append(dEl('th', '', h));
    }
    thead.append(headRow);
    const tbody = dEl('tbody');
    for (const item of pos.stock) {
      const tr = dEl('tr');
      if (item.sku === D.selectedPosSku) tr.className = 'selected';
      const pick = document.createElement('button');
      pick.type = 'button';
      pick.className = 'stock-choice';
      pick.textContent = item.name;
      pick.setAttribute('aria-label', `Inspect ledger evidence for ${item.sku}`);
      pick.addEventListener('click', () => {
        D.selectedPosSku = item.sku;
        renderDashboard();
      });
      const nameTd = dEl('td');
      nameTd.append(pick);
      tr.append(
        dEl('td', '', item.sku),
        nameTd,
        dEl('td', 'num', item.opening !== null ? String(item.opening) : '-'),
        dEl('td', 'num', String(item.purchases)),
        dEl('td', 'num', String(item.sales)),
        dEl('td', 'num', String(item.returns)),
        dEl('td', 'num bold', item.balance !== null ? String(item.balance) : '-'),
        dEl('td', '', item.base_unit)
      );
      tbody.append(tr);
    }
    table.append(thead, tbody);
    root.append(wrapTable(table));

    const selected = pos.stock.find((s) => s.sku === D.selectedPosSku) || pos.stock[0];
    if (selected && Array.isArray(selected.evidence)) {
      const evWrap = dEl('div', 'shares-box');
      evWrap.id = 'd-pos-evidence';
      evWrap.append(dEl('h3', '', `Ledger evidence: ${selected.name} (${selected.sku})`));
      const formula = selected.opening === null
        ? `Net movement: +${selected.purchases} - ${selected.sales} - ${selected.returns} = ${selected.net} ${selected.base_unit}`
        : `${selected.opening} + ${selected.purchases} - ${selected.sales} - ${selected.returns} = ${selected.balance} ${selected.base_unit}`;
      const eq = dEl('div', 'equation');
      eq.append(dEl('strong', '', formula));
      evWrap.append(eq);
      const list = dEl('div', 'source-list');
      for (const entry of selected.evidence) {
        const card = dEl('details', 'source');
        const sum = dEl('summary');
        const sign = entry.contribution > 0 ? `+${entry.contribution}` : String(entry.contribution);
        sum.append(
          dEl('strong', '', `${entry.kind} / ${entry.source.document_id} (${entry.date})`),
          dEl('span', '', `${entry.quantity} ${entry.unit} x ${entry.factor} = ${sign}`)
        );
        card.append(
          sum,
          dEl('p', '', `${entry.source.file} / page ${entry.source.page}, line ${entry.source.line} / ${entry.source.method} / ${entry.match}`),
          dEl('blockquote', '', entry.source.text || '')
        );
        list.append(card);
      }
      evWrap.append(list);
      root.append(evWrap);
    }
  } else {
    root.append(dEl('p', 'd-empty', 'No counted stock movements on or before this date.'));
  }

  if (pos.review && pos.review.length) {
    root.append(dEl('h3', '', 'Items needing review'));
    for (const r of pos.review) {
      const card = dEl('div', 'd-review-card');
      const heading = r.item || r.sku || (r.source && r.source.file) || 'Review item';
      card.append(dEl('strong', '', heading));
      card.append(dEl('p', '', r.reason));
      if (r.resolution === 'confirm_sku' && r.item && pos.catalog && pos.catalog.length) {
        const mapForm = dEl('form', 'd-policy-form');
        const skuLabel = dEl('label', '', 'Map to catalog SKU');
        const skuSel = document.createElement('select');
        for (const p of pos.catalog) {
          const o = document.createElement('option');
          o.value = p.sku;
          o.textContent = `${p.name} (${p.sku})`;
          skuSel.append(o);
        }
        skuLabel.append(skuSel);
        const noteLabel = dEl('label', '', 'Review reason');
        const noteIn = inp('Checked against shop register', 'text');
        noteIn.required = true;
        noteIn.minLength = 4;
        noteIn.maxLength = 250;
        noteLabel.append(noteIn);
        const saveBtn = dBtn('Remember for shop', null);
        saveBtn.type = 'submit';
        const aiHint = dEl('p', 'small', '');
        aiHint.hidden = true;
        const aiLabel = window.StockProofI18n ? window.StockProofI18n.t('ai_suggest_btn', 'AI suggest SKU') : 'AI suggest SKU';
        const aiBtn = dBtn(aiLabel, async () => {
          aiBtn.disabled = true;
          aiHint.hidden = false;
          aiHint.textContent = 'Asking AI Copilot to match shorthand against shop catalog...';
          try {
            const lang = window.StockProofI18n ? window.StockProofI18n.getLanguage() : 'en-IN';
            const allowLlm = window.StockProofApp && typeof window.StockProofApp.getPrefs === 'function'
              ? Boolean(window.StockProofApp.getPrefs().allowLlm)
              : true;
            const res = await dApi('POST', '/api/llm/assist', {
              mode: 'suggest_sku',
              language: lang,
              allow_llm: allowLlm,
              review_item: r,
              catalog_products: pos.catalog,
            });
            if (res.recommended_sku) {
              skuSel.value = res.recommended_sku;
              if (res.reason) noteIn.value = res.reason;
              aiHint.textContent = `AI suggestion (${res.provider}:${res.model}): ${res.product_name} (${res.recommended_sku}) - ${res.reason}`;
              if (window.StockProofVoice) window.StockProofVoice.speak(`${res.product_name}. ${res.reason}`, lang);
            } else {
              aiHint.textContent = `AI abstained: ${res.reason}`;
            }
          } catch (err) {
            aiHint.textContent = err.message || 'AI suggestion unavailable.';
          } finally {
            aiBtn.disabled = false;
          }
        });
        mapForm.append(skuLabel, noteLabel, saveBtn, aiBtn);
        mapForm.addEventListener('submit', (event) => {
          event.preventDefault();
          setDNotice('');
          dBusy(() => rememberShopAlias(D.current.id, r.item, skuSel.value, noteIn.value.trim(), true));
        });
        card.append(mapForm, aiHint);
      }
      root.append(card);
    }
  }
}

function renderCoverCheck(root) {
  const cc = D.coverCheck;
  if (!cc || !D.current) return;
  const headerRow = dEl('div', 'd-header');
  headerRow.append(dEl('h3', '', `Cover check as of ${cc.as_of}`));
  const coverActions = dEl('div', 'd-actions');
  const aiBriefHost = dEl('div', 'ai-inline-brief');
  aiBriefHost.id = 'd-cover-ai-brief';
  aiBriefHost.hidden = true;
  const aiCoverLabel = window.StockProofI18n ? window.StockProofI18n.t('ai_cover_btn', 'AI cover & stock brief') : 'AI cover & stock brief';
  coverActions.append(dBtn(aiCoverLabel, () => {
    if (typeof window.StockProofRequestAiBrief === 'function') {
      window.StockProofRequestAiBrief('explain_cover', aiBriefHost, {
        autoSpeak: true,
        extra: { shop: D.current?.name, cover_check: cc },
      });
    }
  }));
  if (typeof coverCheckCsv === 'function') {
    coverActions.append(dBtn('Export cover CSV', () => {
      const csv = coverCheckCsv(D.current, cc);
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `stockproof-cover-check-${cc.as_of}.csv`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));
  }
  if (typeof printableCoverCheck === 'function') {
    coverActions.append(dBtn('Print-ready cover report', () => {
      const html = printableCoverCheck(D.current, cc);
      const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `stockproof-cover-check-${cc.as_of}.html`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));
  }
  if (coverActions.childNodes.length) headerRow.append(coverActions);
  root.append(headerRow, aiBriefHost);
  root.append(renderAsOfBar(cc.as_of, (date) => dBusy(() => loadCoverCheck(D.current.id, date)), D.current.id));

  const badgeMap = {
    adequate: ['Adequate', 'd-badge-ok'],
    partial: ['Partial valuation', 'd-badge-partial'],
    underinsured: ['Underinsured', 'd-badge-warn'],
    unknown: ['Unknown', 'd-badge-unknown'],
  };
  const [adequacyLabel, badge] = badgeMap[cc.adequacy] || ['Unknown', 'd-badge-unknown'];

  const summary = dEl('div', 'd-info-grid');
  summary.append(
    infoCell('Sum insured', formatINR(cc.sum_insured)),
    infoCell('Documented stock value', cc.stock_value !== null ? formatINR(cc.stock_value) : 'Unknown'),
    infoCell('Difference', cc.gap !== null ? `${formatINR(Math.abs(cc.gap))} ${cc.gap >= 0 ? 'headroom' : 'shortfall'}` : 'Unknown'),
    infoCell('Cover signal', adequacyLabel, badge)
  );
  root.append(summary);

  if (cc.policy_number) {
    root.append(dEl('p', 'small', `Policy: ${cc.policy_number}`));
  }
  if (cc.notice) {
    root.append(dEl('p', 'd-compliance', cc.notice));
  }

  if (cc.unvalued_skus && cc.unvalued_skus.length) {
    root.append(dEl('p', 'small', `Unvalued SKUs (missing opening balance or invoice unit cost): ${cc.unvalued_skus.join(', ')}`));
  }

  if (cc.gaps_in_records && cc.gaps_in_records.length) {
    root.append(dEl('h3', '', 'Gaps in records'));
    const gapList = dEl('div', 'd-gap-list');
    for (const g of cc.gaps_in_records) gapList.append(dEl('span', 'd-tag d-tag-warn', g));
    root.append(gapList);
  }

  if (cc.items && cc.items.length) {
    root.append(dEl('h3', '', 'Stock valuation by product'));
    const table = dEl('table', 'd-table');
    const thead = dEl('thead');
    const headRow = dEl('tr');
    for (const h of ['SKU', 'Name', 'Balance', 'Unit', 'Cost/unit', 'Cost source', 'Value']) {
      headRow.append(dEl('th', '', h));
    }
    thead.append(headRow);
    const tbody = dEl('tbody');
    for (const item of cc.items) {
      const tr = dEl('tr');
      const sourceText = item.cost_source
        ? `${item.cost_source.document_id} (${item.cost_source.date}, line ${item.cost_source.line})`
        : '-';
      tr.append(
        dEl('td', '', item.sku),
        dEl('td', '', item.name),
        dEl('td', 'num', item.balance !== null ? String(item.balance) : '-'),
        dEl('td', '', item.base_unit),
        dEl('td', 'num', item.cost_per_unit !== null ? formatINR(item.cost_per_unit) : '-'),
        dEl('td', '', sourceText),
        dEl('td', 'num bold', item.value !== null ? formatINR(item.value) : '-')
      );
      tbody.append(tr);
    }
    table.append(thead, tbody);
    root.append(wrapTable(table));
  }
}

/* --- Helpers --- */

function wrapTable(table) {
  const wrap = dEl('div', 'table-scroll d-table-wrap');
  wrap.append(table);
  return wrap;
}

function dEl(tag, cls, text, children) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== '') e.textContent = text;
  if (children) children.forEach((c) => { if (c) e.append(c); });
  return e;
}

function dBtn(label, onclick, active = false, danger = false) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  b.className = `d-btn${active ? ' d-btn-active' : ''}${danger ? ' d-btn-danger' : ''}`;
  if (onclick) b.addEventListener('click', onclick);
  return b;
}

function inp(placeholder, type) {
  const i = document.createElement('input');
  i.type = type || 'text';
  if (placeholder) i.placeholder = placeholder;
  i.className = 'd-input';
  return i;
}

function infoCell(label, value, extraClass) {
  const d = dEl('div', `d-info-cell${extraClass ? ` ${extraClass}` : ''}`);
  d.append(dEl('div', 'd-info-label', label), dEl('div', 'd-info-value', value));
  return d;
}

function formatINR(n) {
  if (n === null || n === undefined) return '-';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
    minimumFractionDigits: Number.isInteger(n) ? 0 : 2,
  }).format(n);
}

/* --- Init --- */

function initDashboard() {
  dBusy(() => refreshShops());
}

window.initDashboard = initDashboard;
window.renderDashboard = renderDashboard;
window.D = D;
window.__spLedgerReceiveScan = async (name, base64) => {
  const prog = window.StockProofProgress;
  if (!D.current) {
    const msg = 'Open or create a shop in Stock Ledger first to save scanned invoices to the ledger database.';
    setDNotice(msg, true);
    if (prog) prog.notify('No shop selected', msg, 'error');
    return;
  }
  setDNotice(`Scanning "${name}" with Vision/Text LLM + OCR and saving into Stock Ledger database...`);
  if (prog) {
    prog.start(
      `Scanning ${name} into ${D.current.name}`,
      [
        { id: 'extract', text: 'Vision / Text LLM + two-pass OCR extraction' },
        { id: 'ledger_db', text: `Save document into ${D.current.name} Stock Ledger DB` },
      ],
      'Sending scan to Vision LLM + OCR...'
    );
    prog.step('extract', 'run', undefined, 25);
    prog.trickle(72, ['Running OCR and Vision/Text LLM...', 'Parsing invoice date, supplier & line items...']);
  }
  await dBusy(async () => {
    let kind = 'invoice';
    let docDate = D.asOf || new Date().toISOString().slice(0, 10);
    let providerLabel = 'local_ocr';
    let extractedItems = 0;
    let hadWarn = false;
    const allowLlm = window.StockProofApp && typeof window.StockProofApp.getPrefs === 'function'
      ? Boolean(window.StockProofApp.getPrefs().allowLlm)
      : true;
    try {
      const scanRes = await dApi('POST', '/api/scans', { name, content: base64, allow_llm: allowLlm });
      if (prog) prog.stopTrickle();
      if (scanRes && scanRes.scan) {
        if (scanRes.scan.document_kind) kind = scanRes.scan.document_kind;
        if (scanRes.scan.document_date) docDate = scanRes.scan.document_date;
        providerLabel = `${scanRes.scan.provider}:${scanRes.scan.model}`;
        extractedItems = Number(scanRes.scan.item_count || 0);
      }
      if (extractedItems === 0 || providerLabel.startsWith('local_ocr')) {
        hadWarn = true;
        if (prog) prog.step('extract', 'warn', `Extracted ${extractedItems} item(s) via ${providerLabel}`, 76);
      } else if (prog) {
        const failedProvs = Array.isArray(scanRes?.failed_providers) && scanRes.failed_providers.length
          ? ` (failover from ${scanRes.failed_providers.join(', ')})`
          : '';
        prog.step('extract', 'ok', `Extracted ${extractedItems} item(s) via ${providerLabel}${failedProvs}`, 76);
      }
    } catch (err) {
      hadWarn = true;
      if (prog) {
        prog.stopTrickle();
        prog.step('extract', 'warn', `LLM/scan endpoint failed (${err?.message || 'error'}); saving with default invoice kind`, 76);
      }
    }
    if (prog) prog.step('ledger_db', 'run', `Saving "${name}" into ${D.current.name} Stock Ledger DB...`, 86, 'Saving to Stock Ledger DB...');
    try {
      const res = await dApi('POST', `/api/shops/${D.current.id}/documents`, {
        name,
        kind,
        content: base64,
        date: docDate,
      });
      await openShop(D.current.id);
      const msg = res.duplicate
        ? `Scanned "${name}" already exists in ${D.current.name} ledger (${res.document_date}).`
        : `Scanned via ${providerLabel} and saved "${name}" (${kind}, ${res.document_date}) into ${D.current.name} Stock Ledger DB.`;
      setDNotice(msg);
      if (prog) {
        prog.step('ledger_db', res.duplicate ? 'warn' : 'ok', msg, 100);
        prog.finish(
          res.duplicate || hadWarn ? 'warn' : 'ok',
          msg,
          res.duplicate ? 'Duplicate scan skipped' : 'Saved to Stock Ledger DB',
          msg
        );
      }
    } catch (err) {
      const errMsg = err?.message || 'Could not save scanned invoice to Stock Ledger database.';
      setDNotice(errMsg, true);
      if (prog) {
        prog.step('ledger_db', 'fail', `Could not save to Stock Ledger DB: ${errMsg}`);
        prog.finish('error', `Could not save to Stock Ledger DB: ${errMsg}`, 'Stock Ledger save failed', errMsg);
      }
      throw err;
    }
  });
};
initDashboard();
