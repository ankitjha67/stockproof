#!/usr/bin/env python3
"""
StockProof Finale Demo Orchestrator v2
=======================================
One-click synchronized slide presentation + live app demo.
No ADB needed - controls the app via embedded iframe + JavaScript.

Usage:
    python scripts/demo_orchestrator.py

Opens a presenter console at http://localhost:9090 that:
- Left panel: 12-slide deck (arrow keys to advance)
- Right panel: live StockProof app in an iframe
- Each slide auto-navigates the app to the matching feature
- Presenter notes and timer included

Requirements:
    - StockProof server running on port 8780
      Start with: python -m stockproof
"""

import json
import threading
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler

SERVER_PORT = 9090
APP_PORT = 8780

PRESENTER_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StockProof Presenter Console</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { background: #0A0E1A; color: #e0e0e0; font-family: 'Segoe UI', system-ui, sans-serif; height: 100vh; overflow: hidden; }

.presenter { display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 44px 1fr 56px; height: 100vh; }

/* Top bar */
.top-bar { grid-column: 1 / -1; background: #161B2E; padding: 0 20px; display: flex; align-items: center; gap: 16px; border-bottom: 1px solid #2a3050; }
.top-bar .logo { font-size: 16px; font-weight: 700; color: #42A5F5; }
.top-bar .slide-counter { font-size: 13px; color: #888; }
.top-bar .timer { font-size: 13px; color: #42A5F5; font-variant-numeric: tabular-nums; margin-left: auto; }
.top-bar .mode-toggle { background: #2a3050; color: #ccc; border: none; padding: 4px 12px; border-radius: 4px; font-size: 12px; cursor: pointer; }
.top-bar .mode-toggle:hover { background: #3a4060; }
.top-bar .mode-toggle.active { background: #42A5F5; color: #0A0E1A; }

/* Slide area */
.slide-area { display: flex; flex-direction: column; overflow: hidden; }
.slide-frame { flex: 1; background: #111528; margin: 16px; border-radius: 10px; padding: 36px 44px; overflow-y: auto; box-shadow: 0 4px 20px rgba(0,0,0,0.3); border: 1px solid #2a3050; }
.slide-frame h1 { font-size: 26px; font-weight: 700; color: #fff; margin-bottom: 18px; border-bottom: 3px solid #42A5F5; padding-bottom: 10px; }
.notes-strip { background: #161B2E; margin: 0 16px 0; padding: 10px 16px; border-radius: 8px 8px 0 0; font-size: 12px; color: #aaa; line-height: 1.5; max-height: 60px; overflow-y: auto; border: 1px solid #2a3050; border-bottom: none; }
.notes-strip b { color: #42A5F5; }

/* Right panel: live cast app display */
.right-panel { display: flex; flex-direction: column; border-left: 1px solid #2a3050; background: #080c18; align-items: center; justify-content: center; padding: 16px; }
.app-frame-wrap { flex: 1; position: relative; overflow: hidden; width: 100%; max-width: 420px; border-radius: 24px; border: 3px solid #2a3050; box-shadow: 0 8px 40px rgba(66,165,245,0.15), 0 0 0 1px rgba(66,165,245,0.1); background: #0A0E1A; }
.app-frame-wrap iframe { width: 100%; height: 100%; border: none; background: #0A0E1A; border-radius: 21px; }
.app-label { position: absolute; top: 10px; left: 50%; transform: translateX(-50%); background: rgba(66,165,245,0.9); color: #fff; font-size: 10px; padding: 3px 14px; border-radius: 12px; pointer-events: none; text-transform: uppercase; letter-spacing: 2px; font-weight: 700; z-index: 2; }
.cast-status { text-align: center; margin-top: 10px; font-size: 11px; color: #42A5F5; letter-spacing: 1px; }
.cast-status .dot-live { display: inline-block; width: 8px; height: 8px; background: #EF5350; border-radius: 50%; margin-right: 6px; animation: pulse-live 1.5s infinite; }
@keyframes pulse-live { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }
.action-strip { background: #161B2E; padding: 8px 12px; border-top: 1px solid #2a3050; display: flex; gap: 6px; flex-wrap: wrap; align-items: center; min-height: 36px; width: 100%; border-radius: 0 0 12px 12px; }
.action-chip { font-size: 11px; padding: 3px 10px; border-radius: 12px; font-family: 'Cascadia Code', monospace; }
.action-chip.pending { background: #2a3050; color: #888; }
.action-chip.running { background: #33421a; color: #FFB300; }
.action-chip.done { background: #1a3320; color: #66BB6A; }

/* Bottom bar */
.bottom-bar { grid-column: 1 / -1; background: #161B2E; padding: 0 20px; display: flex; align-items: center; justify-content: center; gap: 12px; border-top: 1px solid #2a3050; }
.nav-btn { background: #42A5F5; color: #fff; border: none; padding: 8px 24px; border-radius: 5px; font-size: 13px; font-weight: 600; cursor: pointer; }
.nav-btn:hover { background: #64B5F6; }
.nav-btn:disabled { background: #333; color: #666; cursor: default; }
.nav-btn.prev { background: #2a3050; }
.nav-btn.prev:hover { background: #3a4060; }
.slide-dots { display: flex; gap: 5px; }
.dot { width: 9px; height: 9px; border-radius: 50%; background: #333; cursor: pointer; transition: all 0.15s; }
.dot.active { background: #42A5F5; transform: scale(1.3); }
.dot:hover { background: #555; }

/* Slide content styles */
.big-title { font-size: 48px; font-weight: 800; color: #fff; text-align: center; margin: 16px 0; }
.big-title .accent { color: #42A5F5; }
.subtitle { font-size: 18px; color: #42A5F5; text-align: center; margin: 10px 0; }
.event-line, .team-line { font-size: 13px; color: #888; text-align: center; margin: 3px 0; }
.slide-bullets { list-style: none; padding: 0; }
.slide-bullets li { padding: 6px 0 6px 18px; font-size: 14px; line-height: 1.5; position: relative; color: #d0d0d0; }
.slide-bullets li::before { content: '\25CF'; color: #42A5F5; position: absolute; left: 0; }
.callout-box { background: #1a2040; border-left: 4px solid #42A5F5; padding: 12px 16px; margin-top: 16px; border-radius: 0 8px 8px 0; font-size: 14px; color: #42A5F5; font-weight: 600; }
.three-cards { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; margin: 16px 0; }
.card { background: #1a2040; border-radius: 8px; padding: 16px; text-align: center; border: 1px solid #2a3050; }
.card-num { font-size: 24px; font-weight: 800; color: #42A5F5; }
.card-title { font-size: 14px; font-weight: 700; color: #fff; margin: 6px 0; }
.card-desc { font-size: 11px; color: #aaa; }
.slide-note { text-align: center; font-size: 12px; color: #888; margin-top: 12px; font-style: italic; }
.pipeline { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 3px; margin: 16px 0; }
.pipe-step { background: #42A5F5; color: #0A0E1A; padding: 6px 10px; border-radius: 5px; font-size: 11px; font-weight: 700; }
.pipe-arrow { color: #42A5F5; font-size: 16px; }
.formula { text-align: center; font-family: 'Cascadia Code', monospace; color: #42A5F5; font-size: 12px; margin: 12px 0; padding: 8px; background: #1a2040; border-radius: 5px; }
.tech-table { width: 100%; border-collapse: collapse; margin: 10px 0; }
.tech-table th { background: #283060; color: #42A5F5; padding: 6px 10px; text-align: left; font-size: 11px; }
.tech-table td { padding: 5px 10px; border-bottom: 1px solid #1a2040; font-size: 12px; }
.tech-table td:first-child { color: #42A5F5; font-weight: 600; }
.ring-providers { background: #1a2040; border-radius: 8px; padding: 16px; text-align: center; font-size: 13px; color: #42A5F5; line-height: 2; margin: 12px 0; border: 1px dashed #42A5F5; }
.lang-grid { background: #1a2040; border-radius: 8px; padding: 16px; text-align: center; font-size: 14px; color: #42A5F5; line-height: 2; margin: 12px 0; }
.four-boxes { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 12px 0; }
.pbox { background: #1a2040; border-radius: 8px; padding: 12px; font-size: 12px; line-height: 1.5; border: 1px solid #2a3050; }
.pbox b { color: #42A5F5; font-size: 13px; }
.trace-chain { background: #1a2040; border-radius: 8px; padding: 16px; font-family: 'Cascadia Code', monospace; font-size: 12px; color: #42A5F5; line-height: 1.7; margin: 12px 0; white-space: pre; }
.revenue-model { background: #1a2040; border-radius: 8px; padding: 12px; margin-top: 12px; font-size: 13px; }
.metrics { display: flex; gap: 16px; justify-content: center; margin: 12px 0; font-size: 14px; font-weight: 700; }
.kill { color: #EF5350; } .success { color: #66BB6A; }
.close-quote { font-size: 18px; font-style: italic; color: #999; text-align: center; margin: 16px 0; padding: 16px; border-left: 4px solid #42A5F5; background: #1a2040; border-radius: 0 8px 8px 0; }
.close-bullets { list-style: none; padding: 0; margin: 16px 0; }
.close-bullets li { padding: 5px 0 5px 18px; font-size: 14px; position: relative; color: #d0d0d0; }
.close-bullets li::before { content: '\2713'; color: #66BB6A; position: absolute; left: 0; font-weight: 700; }
.big-ask { text-align: center; background: #42A5F5; color: #0A0E1A; padding: 14px 28px; border-radius: 8px; font-size: 18px; font-weight: 700; margin: 16px auto; display: inline-block; }
.team-footer { text-align: center; font-size: 11px; color: #666; margin-top: 12px; }

/* Fullscreen mode hides right panel */
body.fullscreen-slides .right-panel { display: none; }
body.fullscreen-slides .presenter { grid-template-columns: 1fr; }

/* Cast mode: app takes 60%, slides compact */
body.cast-mode .presenter { grid-template-columns: 2fr 3fr; }
body.cast-mode .slide-frame { padding: 20px 24px; }
body.cast-mode .slide-frame h1 { font-size: 20px; }
body.cast-mode .notes-strip { display: none; }

/* App-only mode: just the live app fullscreen */
body.app-only .slide-area { display: none; }
body.app-only .notes-strip { display: none; }
body.app-only .presenter { grid-template-columns: 1fr; }
body.app-only .right-panel { max-width: none; }
body.app-only .app-frame-wrap { max-width: 100%; border-radius: 0; border: none; box-shadow: none; }
body.app-only .app-frame-wrap iframe { border-radius: 0; }
</style>
</head>
<body>
<div class="presenter">
    <div class="top-bar">
        <span class="logo">StockProof Presenter</span>
        <span class="slide-counter" id="counter">Slide 1 / 13</span>
        <button class="mode-toggle active" id="toggle-app" onclick="setMode('split')">Split View</button>
        <button class="mode-toggle" id="toggle-cast" onclick="setMode('cast')">Cast Mode</button>
        <button class="mode-toggle" id="toggle-fs" onclick="setMode('slides')">Slides Only</button>
        <button class="mode-toggle" id="toggle-ao" onclick="setMode('apponly')">App Only</button>
        <span class="timer" id="timer">00:00</span>
    </div>

    <div class="slide-area">
        <div class="slide-frame">
            <h1 id="slide-title"></h1>
            <div id="slide-content"></div>
        </div>
        <div class="notes-strip" id="notes"><b>Notes:</b> </div>
    </div>

    <div class="right-panel" id="right-panel">
        <div class="app-frame-wrap">
            <iframe id="app-iframe" src="http://localhost:__APP_PORT__/"></iframe>
            <div class="app-label">Live Demo</div>
        </div>
        <div class="cast-status"><span class="dot-live"></span>LIVE - Synced to all devices</div>
        <div class="action-strip" id="actions"></div>
    </div>

    <div class="bottom-bar">
        <button class="nav-btn prev" id="btn-prev" onclick="go(-1)">&larr; Prev</button>
        <div class="slide-dots" id="dots"></div>
        <button class="nav-btn" id="btn-next" onclick="go(1)">Next &rarr;</button>
    </div>
</div>

<script>
const APP_PORT = __APP_PORT__;
const SLIDES = __SLIDES_JSON__;
let current = 0;
let startTime = null;

// --- App control via iframe ---
function getAppWindow() {
    const iframe = document.getElementById('app-iframe');
    return iframe ? iframe.contentWindow : null;
}

function appNavigate(view) {
    const iframe = document.getElementById('app-iframe');
    if (!iframe) return;
    // Navigate by changing the iframe src with a hash
    // But better: use postMessage or direct JS if same-origin
    try {
        const doc = iframe.contentDocument || iframe.contentWindow.document;
        // Click the nav tab for this view
        const tab = doc.querySelector('[data-view="' + view + '"]');
        if (tab) { tab.click(); return; }
    } catch(e) {
        // Cross-origin fallback: reload with hash
    }
    // Fallback: set iframe src
    iframe.src = 'http://localhost:' + APP_PORT + '/?v=' + view + '#' + view;
}

function appClickButton(selector) {
    try {
        const iframe = document.getElementById('app-iframe');
        const doc = iframe.contentDocument || iframe.contentWindow.document;
        const btn = doc.querySelector(selector);
        if (btn) btn.click();
    } catch(e) { console.warn('appClickButton failed:', e); }
}

function appChangeLang(langCode) {
    try {
        const iframe = document.getElementById('app-iframe');
        const doc = iframe.contentDocument || iframe.contentWindow.document;
        const sel = doc.querySelector('#lang-select');
        if (sel) {
            sel.value = langCode;
            sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
    } catch(e) { console.warn('appChangeLang failed:', e); }
}

// --- Server-side demo command (syncs ALL clients including phone) ---
function sendDemoCommand(cmd) {
    fetch('http://localhost:' + APP_PORT + '/api/demo-command', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(cmd)
    }).catch(() => {});
}

// --- Demo action executors ---
const ACTIONS = {
    launch_app: () => {
        sendDemoCommand({view: 'all', action: null});
        const iframe = document.getElementById('app-iframe');
        iframe.src = 'http://localhost:' + APP_PORT + '/';
    },
    show_overview: () => { sendDemoCommand({view: 'all', action: null}); appNavigate('all'); },
    show_claim: () => { sendDemoCommand({view: 'claim', action: null}); appNavigate('claim'); },
    show_vault: () => { sendDemoCommand({view: 'vault', action: null}); appNavigate('vault'); },
    show_scans: () => { sendDemoCommand({view: 'scans', action: null}); appNavigate('scans'); setTimeout(() => appClickButton('#ai-engine-pill'), 800); },
    show_scans_ai_status: () => { sendDemoCommand({view: 'scans', action: null}); appNavigate('scans'); setTimeout(() => appClickButton('#ai-engine-pill'), 800); },
    show_ledger: () => { sendDemoCommand({view: 'ledger', action: null}); appNavigate('ledger'); },
    show_history: () => { sendDemoCommand({view: 'history', action: null}); appNavigate('history'); },
    show_privacy: () => { sendDemoCommand({view: 'privacy', action: null}); appNavigate('privacy'); },
    load_sample: () => { sendDemoCommand({action: 'load_sample'}); setTimeout(() => appClickButton('#cmd-sample-case'), 500); },
    test_ai_models: () => { sendDemoCommand({action: 'test_ai_models'}); setTimeout(() => appClickButton('#cmd-probe-ai'), 500); },
    demo_hindi: () => { sendDemoCommand({lang: 'hi-IN', action: null}); appChangeLang('hi-IN'); },
    demo_tamil: () => { sendDemoCommand({lang: 'ta-IN', action: null}); setTimeout(() => appChangeLang('ta-IN'), 2500); },
    demo_english: () => { sendDemoCommand({lang: 'en-IN', action: null}); appChangeLang('en-IN'); },
};

// --- Slide rendering ---
function render() {
    const s = SLIDES[current];
    document.getElementById('slide-title').textContent = s.title;
    document.getElementById('slide-content').innerHTML = s.content;
    document.getElementById('counter').textContent = 'Slide ' + s.id + ' / ' + SLIDES.length;
    document.getElementById('notes').innerHTML = '<b>Notes:</b> ' + s.notes;

    // Action chips
    const actEl = document.getElementById('actions');
    actEl.innerHTML = s.actions.map(a =>
        '<span class="action-chip pending" id="act-' + a + '">' + a.replace(/_/g, ' ') + '</span>'
    ).join('');

    // Dots
    document.getElementById('dots').innerHTML = SLIDES.map((_, i) =>
        '<div class="dot ' + (i === current ? 'active' : '') + '" onclick="goTo(' + i + ')"></div>'
    ).join('');

    document.getElementById('btn-prev').disabled = current === 0;
    document.getElementById('btn-next').disabled = current === SLIDES.length - 1;

    // Execute demo actions with staggered timing
    runActions(s.actions);
}

async function runActions(actions) {
    for (const a of actions) {
        const el = document.getElementById('act-' + a);
        if (el) el.className = 'action-chip running';
        const fn = ACTIONS[a];
        if (fn) {
            try { fn(); } catch(e) { console.warn(a, e); }
        }
        await new Promise(r => setTimeout(r, 600));
        if (el) el.className = 'action-chip done';
    }
}

function go(delta) {
    const next = current + delta;
    if (next >= 0 && next < SLIDES.length) { current = next; render(); }
}
function goTo(i) { current = i; render(); }

// Mode switching
function setMode(mode) {
    document.body.classList.remove('fullscreen-slides', 'cast-mode', 'app-only');
    if (mode === 'slides') document.body.classList.add('fullscreen-slides');
    else if (mode === 'cast') document.body.classList.add('cast-mode');
    else if (mode === 'apponly') document.body.classList.add('app-only');
    document.querySelectorAll('.mode-toggle').forEach(b => b.classList.remove('active'));
    const id = {split:'toggle-app', cast:'toggle-cast', slides:'toggle-fs', apponly:'toggle-ao'}[mode];
    if (id) document.getElementById(id).classList.add('active');
}

// Keyboard
document.addEventListener('keydown', e => {
    if (e.key === 'ArrowRight' || e.key === ' ' || e.key === 'PageDown') { e.preventDefault(); go(1); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(-1); }
    else if (e.key === 'Home') { e.preventDefault(); goTo(0); }
    else if (e.key === 'End') { e.preventDefault(); goTo(SLIDES.length - 1); }
    else if (e.key === 'f' || e.key === 'F') {
        if (!document.fullscreenElement) document.documentElement.requestFullscreen();
        else document.exitFullscreen();
    }
    else if (e.key === '1') { setMode('split'); }
    else if (e.key === '2') { setMode('cast'); }
    else if (e.key === '3') { setMode('slides'); }
    else if (e.key === '4') { setMode('apponly'); }
});

// Timer
function updateTimer() {
    if (!startTime) startTime = Date.now();
    const elapsed = Math.floor((Date.now() - startTime) / 1000);
    const m = String(Math.floor(elapsed / 60)).padStart(2, '0');
    const s = String(elapsed % 60).padStart(2, '0');
    document.getElementById('timer').textContent = m + ':' + s;
}
setInterval(updateTimer, 1000);

render();
</script>
</body>
</html>"""

# Slide definitions
SLIDES = [
    {
        "id": 1, "title": "StockProof",
        "content": "<div class='big-title'>Stock<span class='accent'>Proof</span></div><div class='subtitle'>AI-Powered Stock Evidence for India's 63M+ MSMEs</div><div class='event-line'>Paytm Build for India AI Hackathon - Finale, Gurugram</div><div class='team-line'>Team: Ankit Kumar</div>",
        "notes": "Open with energy. 'Every year, millions of Indian shopkeepers lose twice...'",
        "actions": ["launch_app", "demo_english"],
    },
    {
        "id": 2, "title": "When Disaster Strikes, Merchants Lose Twice",
        "content": "<ul class='slide-bullets'><li>63M+ MSMEs, most with no digital stock records</li><li>When fire, flood, or theft strikes - no evidence to claim insurance</li><li>Handwritten registers destroyed along with stock</li><li>Insurers reject or underpay due to no verifiable proof</li><li>Recovery takes months - many shops never reopen</li></ul><div class='callout-box'>Only 5% of MSME stock insurance claims are fully settled due to lack of verifiable documentation</div>",
        "notes": "Let this sink in. Pause after the stat. The audience should feel the problem.",
        "actions": ["show_overview"],
    },
    {
        "id": 3, "title": "Three Stages, One Evidence Engine",
        "content": "<div class='three-cards'><div class='card'><div class='card-num'>1</div><div class='card-title'>Stock Ledger</div><div class='card-desc'>Scan invoices, build a live digital inventory with AI extraction</div></div><div class='card'><div class='card-num'>2</div><div class='card-title'>Cover Check</div><div class='card-desc'>Compare stock value against insurance policy - are you covered?</div></div><div class='card'><div class='card-num'>3</div><div class='card-title'>Claim Pack</div><div class='card-desc'>One-tap sealed evidence bundle for the surveyor</div></div></div><div class='slide-note'>AI is the core - not a feature bolted on</div>",
        "notes": "DEMO: Show the app overview with three stages visible. Point to the live app on the right.",
        "actions": ["show_overview", "load_sample"],
    },
    {
        "id": 4, "title": "From Camera to Sealed Evidence",
        "content": "<div class='pipeline'><div class='pipe-step'>Camera</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>OCR</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>AI Extract</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>Catalog</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>Reconcile</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>SHA-256</div><div class='pipe-arrow'>&#x2192;</div><div class='pipe-step'>Export</div></div><div class='formula'>Balance = Opening + Purchased - Sold - Returned</div><ul class='slide-bullets'><li>Works fully offline - no cloud dependency for core pipeline</li><li>RapidOCR + ZBar QR dual pipeline</li><li>Every number traces to source document, page, line</li></ul>",
        "notes": "DEMO: App navigates to Scans and AI. Show the scan pipeline and OCR capabilities.",
        "actions": ["show_scans"],
    },
    {
        "id": 5, "title": "Tech Stack - Built for India",
        "content": "<table class='tech-table'><tr><th>Layer</th><th>Technology</th></tr><tr><td>Backend</td><td>Python 3.11, FastAPI, SQLite</td></tr><tr><td>Frontend</td><td>Vanilla JS, CSS Grid, Web Speech API</td></tr><tr><td>AI/ML</td><td>16-provider fallback ring</td></tr><tr><td>OCR</td><td>RapidOCR + ZBar QR (offline)</td></tr><tr><td>NLP/RAG</td><td>BM25 + char-trigram TF-IDF</td></tr><tr><td>Voice</td><td>Web Speech + Android RecognizerIntent</td></tr><tr><td>Mobile</td><td>Android WebView + Camera2 API</td></tr><tr><td>Evidence</td><td>SHA-256 seal chain</td></tr><tr><td>Privacy</td><td>DPDP Act 2023 compliant</td></tr><tr><td>Testing</td><td>pytest + eval harness</td></tr></table>",
        "notes": "Quick slide. Don't linger. 'Every layer chosen for offline-first India.'",
        "actions": ["show_scans_ai_status"],
    },
    {
        "id": 6, "title": "16-Provider AI Fallback Ring",
        "content": "<div class='ring-providers'>NVIDIA NIM - Local Grounded - Groq - Gemini - OpenRouter - Together AI - Fireworks - Mistral - OpenAI - HuggingFace - Anthropic - xAI - SambaNova - Cerebras - DeepSeek - GitHub Models</div><ul class='slide-bullets'><li>Ultra-low latency: NVIDIA NIM nemotron-3.5-bolt</li><li>Deterministic offline fallback always available</li><li>Zero-retention headers on all external calls</li><li>Automatic failover - merchant never sees an error</li></ul>",
        "notes": "DEMO: App shows AI engine status. Tap 'Test AI models' to show live provider probing.",
        "actions": ["show_scans", "test_ai_models"],
    },
    {
        "id": 7, "title": "13 Indian Languages",
        "content": "<div class='lang-grid'>English - Hindi - Bengali - Telugu - Marathi - Tamil - Gujarati - Kannada - Malayalam - Punjabi - Odia - Assamese - Urdu (RTL)</div><ul class='slide-bullets'><li>Complete UI translation via data-i18n system</li><li>Voice input in native language</li><li>Cross-script RAG query expansion</li><li>Android native TTS and RecognizerIntent</li></ul>",
        "notes": "DEMO: Watch the app switch to Hindi, then Tamil. All buttons, labels, filters translate live.",
        "actions": ["demo_hindi", "demo_tamil"],
    },
    {
        "id": 8, "title": "Privacy and DPDP Act 2023",
        "content": "<div class='four-boxes'><div class='pbox'><b>Local-First</b><br>All processing on 127.0.0.1<br>SQLite vault on device</div><div class='pbox'><b>Consent-Gated</b><br>Cloud LLM off by default<br>Merchant controls data</div><div class='pbox'><b>PII Redaction</b><br>Names, Aadhaar stripped<br>Zero-retention headers</div><div class='pbox'><b>Right to Erasure</b><br>PRAGMA secure_delete=ON<br>Complete destruction</div></div>",
        "notes": "DEMO: App shows Privacy and DPDP center. Point to consent toggle and erasure controls.",
        "actions": ["demo_english", "show_privacy"],
    },
    {
        "id": 9, "title": "Evidence Integrity",
        "content": "<div class='trace-chain'>Final Stock Balance\n  --> Reconciliation Formula\n      --> Individual Line Items\n          --> Source Document, Page, Line\n              --> SHA-256 Hash of Original</div><ul class='slide-bullets'><li>Click any number - trace to exact invoice and line</li><li>Duplicate invoice detection</li><li>Unit conversion with pack-size matching</li><li>Needs Review flags - AI abstains rather than guessing</li></ul>",
        "notes": "DEMO: App shows Claim Pack. Tap a line item to show source tracing and seal chain.",
        "actions": ["show_claim"],
    },
    {
        "id": 10, "title": "Why Paytm Wins Here",
        "content": "<table class='tech-table'><tr><th>Paytm Asset</th><th>StockProof Use</th></tr><tr><td>1.64 Cr+ merchants</td><td>Distribution: trust already exists</td></tr><tr><td>Paytm Insurance</td><td>Native policy lifecycle integration</td></tr><tr><td>UPI transaction data</td><td>Purchase corroboration</td></tr><tr><td>Paytm for Business</td><td>Existing merchant touchpoint</td></tr></table><div class='revenue-model'><b>Revenue:</b> SaaS per shop/month + Claim pack fee + Free cover check drives insurance sales</div>",
        "notes": "No demo needed. This is the business slide. Speak with conviction about Paytm fit.",
        "actions": ["show_overview"],
    },
    {
        "id": 11, "title": "Scalability and White-Label Revenue",
        "content": "<div class='four-boxes'><div class='pbox'><b>White-Label SaaS</b><br>Paytm-branded StockProof<br>Per-shop subscription<br>INR 99-299/month/shop</div><div class='pbox'><b>AI Chat as Service</b><br>Chatbot stores all interactions<br>RAG-powered stock queries<br>Voice-first for Bharat merchants</div><div class='pbox'><b>Insurance Integration</b><br>Claim pack fee per filing<br>Surveyor portal licensing<br>Underwriter API access</div><div class='pbox'><b>Platform Scale</b><br>Multi-tenant SQLite sharding<br>CDN-served static + API backend<br>Kubernetes horizontal scaling</div></div><ul class='slide-bullets'><li>1.64 Cr merchants x INR 199/mo = INR 3,200 Cr ARR at 1% penetration</li><li>AI chat history becomes merchant intelligence - inventory trends, seasonal patterns</li><li>White-label: insurers, banks, NBFCs can embed StockProof in their apps</li><li>Data moat: SHA-256 sealed evidence creates network effects - surveyors prefer verified data</li></ul>",
        "notes": "Revenue math: even 0.1% of Paytm merchants = 16,400 shops = INR 3.3 Cr ARR. Chat history is the data flywheel. White-label to other insurance providers is the expansion play.",
        "actions": ["show_history"],
    },
    {
        "id": 12, "title": "45-Day Pilot",
        "content": "<table class='tech-table'><tr><th>Phase</th><th>Days</th><th>Action</th></tr><tr><td>Setup</td><td>1-5</td><td>20 kirana shops in one Gurugram pin code</td></tr><tr><td>Calibration</td><td>6-15</td><td>Real invoices, tune OCR accuracy</td></tr><tr><td>Steady State</td><td>16-40</td><td>Weekly uploads, track accuracy</td></tr><tr><td>Evaluation</td><td>41-45</td><td>Measure traceability percentage</td></tr></table><div class='metrics'><span class='kill'>Kill: &lt;60% traceability</span><span class='success'>Success: &gt;80% traceability</span></div>",
        "notes": "Be direct. 'Give us 20 shops and 45 days. We'll prove it or kill it.'",
        "actions": ["show_ledger"],
    },
    {
        "id": 13, "title": "India's Shopkeepers Deserve Better",
        "content": "<div class='close-quote'>\"Once to the disaster. And again to the paperwork.\"</div><ul class='close-bullets'><li>Evidence that exists BEFORE the incident</li><li>In their own language (13 Indian languages)</li><li>AI that never depends on one provider</li><li>Sealed so a surveyor can trust it</li><li>Built for India's privacy law</li></ul><div class='big-ask'>Our Ask: Pilot StockProof with Paytm Insurance</div><div class='team-footer'>Team: Ankit Kumar | github.com/jhaankit/paytm-hackathon-stockproof</div>",
        "notes": "End strong. Pause after the quote. Then the ask. Then stop talking and wait for questions.",
        "actions": ["show_overview", "demo_english"],
    },
]


class PresenterHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            slides_json = json.dumps(SLIDES)
            html = PRESENTER_HTML.replace("__SLIDES_JSON__", slides_json).replace("__APP_PORT__", str(APP_PORT))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        pass


def main():
    print(f"""
    =============================================
     StockProof Finale Presenter v2
     http://localhost:{SERVER_PORT}
    =============================================
    Controls:
      Arrow keys / Space  = Next/Prev slide
      F                   = Toggle fullscreen
      D                   = Toggle app panel
      Home / End          = First / Last slide
    """)

    # Check StockProof server
    try:
        import urllib.request
        urllib.request.urlopen(f"http://localhost:{APP_PORT}/", timeout=2)
        print(f"  [ok] StockProof server on port {APP_PORT}")
    except Exception:
        print(f"  [warn] StockProof server not on port {APP_PORT}")
        print(f"         Start: python -m stockproof")
    print()

    server = HTTPServer(("127.0.0.1", SERVER_PORT), PresenterHandler)
    threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{SERVER_PORT}")).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    main()
