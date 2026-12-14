const select = (selector) => document.querySelector(selector);
const report = select('#report');
const analyze = select('#analyze');
const resultPane = select('#result');
const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2, minimumFractionDigits: 0 });
const amount = (paise) => paise === null ? '—' : rupees.format(paise / 100);
const note = (text, className = 'empty') => element('p', text, className);
const emptyResult = () => note('Analyze a report to see the issue, ledger evidence and next step.', 'empty-result');

let revision = 0;
let toastTimer;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function badge(text, style = text.toLowerCase()) {
  return element('span', text, `badge ${style}`);
}

async function api(path, body) {
  const options = body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed.');
  return data;
}

function toast(text) {
  const node = select('#toast');
  node.hidden = false;
  node.textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 4500);
}

function table(headers, rows, label) {
  const scroll = element('div', undefined, 'table-scroll');
  const grid = element('table');
  grid.setAttribute('aria-label', label);
  const header = grid.createTHead().insertRow();
  for (const title of headers) {
    const cell = element('th', title);
    cell.scope = 'col';
    header.append(cell);
  }
  const body = grid.createTBody();
  for (const entry of rows) {
    const row = body.insertRow();
    for (const value of entry) row.insertCell().append(value);
  }
  scroll.append(grid);
  return scroll;
}

async function loadCases() {
  const cases = await api('/api/cases');
  select('#nav-count').textContent = cases.length;
  select('#case-log').replaceChildren(cases.length ? table(
    ['Case', 'Reported issue', 'Triage outcome', 'Amount', 'Status'],
    cases.map((item) => [element('span', item.id, 'mono'), item.title, item.outcome, amount(item.amount), badge(item.state)]),
    'Saved cases and queued reviews',
  ) : note('Saved case notes and queued reviews appear here.'));
}

function fact(label, value) {
  const term = element('div', undefined, 'fact');
  term.append(element('dt', label), element('dd', value));
  return term;
}

function showResult(data, input) {
  const positive = data.outcome === 'received';
  const heading = element('div', undefined, `outcome ${positive ? 'positive' : 'review'}`);
  const marker = element('span', positive ? '✓' : '!', 'outcome-marker');
  marker.setAttribute('aria-hidden', 'true');
  const outcomeBody = element('div');
  outcomeBody.append(element('small', 'RECOMMENDED OUTCOME'), element('h3', data.title));
  heading.append(marker, outcomeBody);

  const facts = element('dl', undefined, 'facts');
  facts.append(fact('Reported issue', data.intent_label), fact('Amount in report', amount(data.fields.amount)));

  const evidence = element('section', undefined, 'evidence');
  const evidenceHeader = element('div', undefined, 'section-title');
  const matchLabels = { reference: 'Exact reference', candidate: 'Unverified candidates', conflict: 'Check details', none: 'No match' };
  evidenceHeader.append(element('h3', 'Ledger evidence'), badge(matchLabels[data.match_type], data.match_type));
  evidence.append(evidenceHeader);
  if (data.matches.length) {
    const matches = data.matches.map((item) => [element('span', item.reference, 'mono'), item.time, amount(item.amount), badge(item.status)]);
    evidence.append(table(['UPI reference', 'Time IST', 'Amount', 'Status'], matches, 'Ledger evidence from the demo data'));
  } else {
    evidence.append(note('No matching transaction was found in this merchant’s demo ledger.'));
  }

  const next = element('div', undefined, 'next');
  next.append(element('h3', 'Next step'), element('p', data.guidance));
  const actions = element('div', undefined, 'actions');
  const save = element('button', data.action, 'secondary');
  save.type = 'button';
  save.addEventListener('click', async () => {
    save.disabled = true;
    try {
      const response = await api('/api/cases', { report: input });
      save.textContent = response.case.state === 'Logged' ? 'Case note saved' : 'Review queued';
      toast(response.created ? `${response.case.state} · ${response.case.id}` : `Already saved · ${response.case.id}`);
      await loadCases();
    } catch (error) {
      toast(error.message);
      save.disabled = false;
    }
  });
  actions.append(save);
  const local = element('small', 'Demo actions stay on this device.');
  actions.append(local);
  resultPane.replaceChildren(heading, facts, evidence, next, actions);
}

function updateDraft() {
  const input = report.value;
  select('#report-count').textContent = `${input.length} / 600`;
  for (const sample of select('#samples').children) sample.setAttribute('aria-pressed', sample.dataset.report === input);
}

async function runTriage() {
  const input = report.value.trim();
  const current = ++revision;
  analyze.disabled = true;
  resultPane.replaceChildren(note('Checking the report and ledger…', 'empty-result'));
  try {
    const response = await api('/api/triage', { report: input });
    if (revision === current) showResult(response, input);
  } catch (error) {
    if (revision === current) resultPane.replaceChildren(note(error.message, 'empty-result error'));
  } finally {
    if (revision === current) analyze.disabled = false;
  }
}

select('#triage-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runTriage();
});

report.addEventListener('input', () => {
  revision += 1;
  analyze.disabled = false;
  resultPane.replaceChildren(emptyResult());
  updateDraft();
});

async function start() {
  try {
    const [demo] = await Promise.all([api('/api/demo'), loadCases()]);
    select('#shop').textContent = demo.shop;
    const date = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });
    select('#ledger-date').textContent = `Demo ledger · ${date.format(new Date(demo.date))}`;
    select('#ledger-count').textContent = `${demo.ledger.length} entries`;
    select('#ledger-body').append(table(
      ['UPI reference', 'Time IST', 'Amount', 'Status', 'Counter'],
      demo.ledger.map((item) => [element('span', item.reference, 'mono'), item.time, amount(item.amount), badge(item.status), item.counter]),
      'Synthetic merchant ledger',
    ));
    for (const scenario of demo.scenarios) {
      const button = element('button', scenario.label, 'sample');
      button.type = 'button';
      button.dataset.report = scenario.report;
      button.addEventListener('click', () => {
        report.value = scenario.report;
        updateDraft();
        runTriage();
      });
      select('#samples').append(button);
    }
    if (!report.value) {
      report.value = demo.scenarios[0].report;
      updateDraft();
      await runTriage();
    } else {
      updateDraft();
    }
  } catch (error) {
    resultPane.replaceChildren(note(error.message, 'empty-result error'));
  }
}

start();
