# StockProof startup and handoff protocol

You are picking up engineering work on StockProof in `E:\Python\Paytm Devsemble Hackathon`.
StockProof reconstructs packaged-goods stock for a merchant preparing evidence after an incident. It has three stages on one evidence engine: stock ledger (M3), cover check (M4) and claim pack (M1). Work within the StockProof application, tests, submission files and vault. Check the active request against the hackathon scope before choosing work.

Follow this protocol in strict order before modifying a single line of code.

### STEP 1: MANDATORY FULL STARTUP READ (DO NOT SKIP)
Before proposing plans or writing code, read ALL of the following files in full:
1. `README.md` and `AGENTS.md`
2. `vault/00_PRD.md` (living PRD, acceptance criteria, pilot hypotheses)
3. `vault/04_ARCHITECTURE.md` (product shape, system design, milestones M1 to M7)
4. `vault/01_CONTEXT.md` (live engineering state, invariants, verification evidence)
5. `vault/02_TASKS.md` (task ledger with dependency chain and verification levels)
6. `vault/03_HANDOFF.md` (active handoff baton from the previous session or agent)
7. `vault/05_CONTRACTS.md` (wire formats, data shapes, API routes; overrides architecture where they differ)
8. `submission/event-brief.md` when changing submission materials; match the pitch and case study to the working prototype and official requirements

Also inspect the actual repository state left by previous sessions, agents, or tools:
- If Git metadata exists, run `git status --short` and `git log -n 10 --stat`. A checkout without Git metadata can still be audited by reading the files and running the checks.
- Identify the active Python environment. Prefer `.venv\Scripts\python.exe`.
- Run `.venv\Scripts\python.exe -m pytest -v` and `.venv\Scripts\python.exe -m ruff check stockproof tests scripts` to inspect current code, tests, lint status and task progress.

### STEP 2: PREVIOUS-WORK AUDIT (FINISH HALF-BAKED OR INCOMPLETE WORK FIRST)
Before starting ANY new task in the plan, session, batch, or wave, audit everything done so far:
1. Check every task marked with incomplete evidence in `vault/02_TASKS.md` and every module touched in the previous session.
2. Know the completion levels: unit (transform tested directly), wired (exercised by the HTTP route or CLI), verified (driven by the actual caller - browser, MCP tool, or end-to-end test with named evidence). Do not treat a unit-tested task as a finished feature.
3. Cross-check tasks against actual code in `stockproof/`, tests in `tests/`, config in `stockproof/__main__.py`, wiring in routes and browser JS, and the web UI in `stockproof/web/`.
4. Look specifically for half-baked or incomplete work:
   - Unfinished tasks or partial refactors
   - Placeholder comments (`TODO`, `FIXME`, `XXX`, `HACK`), stub bodies (`pass`, `...`, `NotImplementedError`), or mocked production logic
   - Unwired modules, missing route handlers, missing browser integrations, or missing exports
   - Failing tests, missing failure-path or edge-case tests, or ruff lint errors
   - Drift between actual code and `vault/01_CONTEXT.md`, `vault/02_TASKS.md`, or `vault/03_HANDOFF.md`
   - Handoff exceeding 1,200 tokens
   - Hygiene violations: em dashes, icons, emojis, AI slop
5. Verify amounts against the original evidence. Focus on missing opening counts, carton factors, returns that are credit notes only, duplicate sources, date boundaries, inferred SKU mappings, and stale manual overrides.

HARD RULE: If ANY prior feature, task, integration wire, test, or lint gate is half-baked or incomplete, COMPLETE AND VERIFY IT 100% END-TO-END FIRST. Do NOT move on to the next task, batch, or wave until all prior work is complete, clean, and passing all checks.

### STEP 3: PROCEED TO THE NEXT FEATURE, BATCH, OR WAVE
Once the audit confirms zero half-baked or incomplete work remains:
1. Select the next ready task whose dependencies are verified, or the task explicitly requested by the user. Read its requirement IDs and the data/API contracts in `vault/05_CONTRACTS.md`.
2. Read the exact PRD functional requirements, any ADRs in `vault/04_ARCHITECTURE.md`, and acceptance criteria for that feature before coding.
3. Build the ENTIRE feature end-to-end in full depth and detail:
   - Data models, config schemas, core logic, route handlers, browser wiring, exports, and error handling
   - Defensive handling for all boundary inputs, empty/invalid states, timeouts, bounded retries, concurrency/atomicity, clean teardown, and Windows UTF-8 / pathlib.Path safety
   - Comprehensive unit, integration, failure-path, and edge-case tests
   - Zero gaps, zero unhandled edge cases, zero surprises
4. The prototype uses a local server and synthetic material. External publication, real customer files and insurer integration are separate decisions. Preserve source identity, evidence rows and the distinction among counted stock, unverified rows and coverage. Confirm dependency APIs from current documentation and a real execution before citing behavior.

### STEP 4: NON-NEGOTIABLE CORE RULES
- NEVER leave any feature half-baked, stubbed, partially wired, or deferred.
- ZERO AI slop (no filler prose, generic boilerplate, fluff, or superficial scaffolding).
- ZERO em dashes anywhere in code, comments, docstrings, CLI output, UI copy, docs, commit messages, or vault files. Use commas, colons, semicolons, parentheses, or plain hyphens (`-`).
- ZERO icons or emojis anywhere in code, CLI output, logs, UI, docs, or commit messages.
- ZERO hallucinations: verify every API, model ID, CLI flag, package name, file path, and test result directly. Never claim "should work" without running and observing real command output.

### STEP 5: MANDATORY VERIFICATION AND ATOMIC HANDOFF GATE
Before marking any task done or ending your session:

1. Run the four checks:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check stockproof tests scripts
.\.venv\Scripts\python.exe scripts\check_stockproof.py
node --check stockproof/web/app.js
```

2. Run `scripts/verify_stockproof_browser.py` when changing the browser or API path. For changes to submission artifacts, use `--artifacts`, inspect the exported PDF page and representative video frames, and verify that the video shows the relevant current workflow.

3. Verify 100% test pass and 0 lint errors.

4. Mark a task done only at the verified level: an integration or end-to-end test drives the real caller (HTTP route, browser page, or end-to-end flow), and the evidence line names that test.

5. Synchronize `vault/01_CONTEXT.md`, `vault/02_TASKS.md`, and `vault/03_HANDOFF.md` with directly observed evidence. Keep the handoff under 1,200 tokens. Write concrete evidence, open issues and the next callable check.

6. If context or quota limits interrupt work mid-feature, leave exact remaining steps in `vault/03_HANDOFF.md` and NEVER mark the task done.

7. If a check cannot run, record the concrete blocker and remaining work in the handoff. Capture both success and failure results. State which pilot hypotheses remain unmeasured.
