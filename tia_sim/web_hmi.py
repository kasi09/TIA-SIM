"""
Web HMI - Browser-based monitoring and control for the PLC simulator.

Provides:
  - Real-time variable monitor with WebSocket updates
  - Force/override variables from browser
  - Trend chart (Canvas-based)
  - Block info display
  - Start/Stop/Step controls
  - Scan cycle statistics

Uses Flask + flask-socketio with embedded HTML/CSS/JS.
"""

import json
import threading
import time
from typing import Any

from flask import Flask, jsonify, request
from flask_socketio import SocketIO


# ─── Embedded HTML ───────────────────────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>TIA-SIM | PLC Simulator</title>
<style>
:root {
    --bg: #0f0f1a;
    --bg2: #1a1a2e;
    --bg3: #222240;
    --text: #e0e0f0;
    --dim: #8888aa;
    --accent: #4fc3f7;
    --green: #66bb6a;
    --red: #ef5350;
    --yellow: #ffca28;
    --orange: #ffa726;
    --border: #333355;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace; background: var(--bg); color: var(--text); font-size: 13px; }

.header { background: var(--bg2); border-bottom: 2px solid var(--accent); padding: 8px 16px; display: flex; align-items: center; justify-content: space-between; }
.header h1 { font-size: 16px; color: var(--accent); }
.header .status { display: flex; gap: 12px; align-items: center; }
.badge { padding: 2px 10px; border-radius: 3px; font-size: 11px; font-weight: 700; }
.badge-run { background: var(--green); color: #000; }
.badge-stop { background: var(--red); color: #fff; }
.badge-step { background: var(--yellow); color: #000; }
.badge-error { background: var(--red); color: #fff; font-size: 10px; }

.controls { display: flex; gap: 6px; }
.btn { padding: 4px 14px; border: 1px solid var(--border); border-radius: 3px; background: var(--bg3); color: var(--text); cursor: pointer; font-family: inherit; font-size: 12px; }
.btn:hover { border-color: var(--accent); color: var(--accent); }
.btn-run { border-color: var(--green); color: var(--green); }
.btn-stop { border-color: var(--red); color: var(--red); }

.main { display: grid; grid-template-columns: 1fr 300px; grid-template-rows: auto 1fr; gap: 1px; background: var(--border); height: calc(100vh - 42px); }

.panel { background: var(--bg); padding: 8px; overflow: auto; }
.panel-title { color: var(--accent); font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; padding-bottom: 4px; border-bottom: 1px solid var(--border); }

.stats-bar { grid-column: 1 / -1; background: var(--bg2); padding: 6px 16px; display: flex; gap: 24px; font-size: 11px; }
.stat { color: var(--dim); }
.stat b { color: var(--accent); margin-left: 4px; }

/* Variable table */
.filter-input { width: 100%; padding: 4px 8px; background: var(--bg2); border: 1px solid var(--border); color: var(--text); font-family: inherit; font-size: 12px; margin-bottom: 6px; border-radius: 3px; }
.var-table { width: 100%; border-collapse: collapse; }
.var-table th { text-align: left; padding: 3px 6px; color: var(--dim); font-size: 10px; text-transform: uppercase; border-bottom: 1px solid var(--border); position: sticky; top: 0; background: var(--bg); }
.var-table td { padding: 3px 6px; border-bottom: 1px solid #1a1a2e; cursor: default; white-space: nowrap; }
.var-table tr:hover { background: var(--bg2); }
.var-table .val { color: var(--green); font-weight: 600; }
.var-table .val-bool-true { color: var(--green); }
.var-table .val-bool-false { color: var(--dim); }
.var-table .forced { color: var(--orange); font-weight: 700; }
.var-table .type { color: var(--dim); font-size: 11px; }
.force-icon { cursor: pointer; color: var(--dim); }
.force-icon:hover { color: var(--orange); }
.force-icon.active { color: var(--orange); }

/* Blocks panel */
.block-item { padding: 4px 6px; border-bottom: 1px solid var(--border); }
.block-type { display: inline-block; width: 20px; font-weight: 700; font-size: 10px; }
.block-type-fb { color: var(--accent); }
.block-type-fc { color: var(--green); }
.block-type-ob { color: #ce93d8; }
.block-type-db { color: var(--yellow); }
.block-type-type { color: var(--red); }
.block-name { color: var(--text); }
.block-vars { color: var(--dim); font-size: 11px; float: right; }

/* Trend */
.trend-panel { grid-column: 1 / -1; min-height: 150px; }
canvas { width: 100%; height: 120px; background: var(--bg2); border-radius: 3px; }

/* Import drop zone */
.import-drop {
    display: block; border: 2px dashed var(--border); border-radius: 6px;
    padding: 10px; text-align: center; font-size: 11px; color: var(--dim);
    cursor: pointer; transition: border-color 0.2s;
}
.import-drop:hover, .import-drop.drag-over { border-color: var(--accent); color: var(--accent); }

/* Error panel */
.error-list { max-height: 120px; overflow-y: auto; }
.error-item { padding: 4px 6px; border-left: 3px solid var(--red); margin-bottom: 3px; background: rgba(239,83,80,0.08); font-size: 11px; }
.error-item .err-loc { color: var(--accent); font-weight: 600; }
.error-item .err-msg { color: var(--text); }
.error-item .err-cycle { color: var(--dim); font-size: 10px; float: right; }

/* I/O panel */
.io-panel { margin-bottom: 8px; }
.io-section { margin-bottom: 6px; }
.io-section-title { font-size: 10px; color: var(--dim); text-transform: uppercase; margin-bottom: 3px; }
.io-row { display: flex; align-items: center; gap: 8px; padding: 2px 4px; font-size: 11px; }
.io-addr { color: var(--yellow); width: 60px; }
.toggle-switch { position: relative; width: 32px; height: 16px; background: var(--bg3); border-radius: 8px; cursor: pointer; border: 1px solid var(--border); flex-shrink: 0; }
.toggle-switch.on { background: var(--green); border-color: var(--green); }
.toggle-switch::after { content: ''; position: absolute; width: 12px; height: 12px; border-radius: 50%; background: var(--dim); top: 1px; left: 1px; transition: 0.15s; }
.toggle-switch.on::after { left: 17px; background: #fff; }
.led-circle { width: 12px; height: 12px; border-radius: 50%; background: var(--bg3); border: 1px solid var(--border); flex-shrink: 0; }
.led-circle.on { background: var(--green); border-color: var(--green); box-shadow: 0 0 6px var(--green); }
.io-slider { width: 100px; accent-color: var(--accent); }
.io-slider-val { color: var(--accent); width: 50px; text-align: right; }
.io-bar-track { width: 100px; height: 8px; background: var(--bg3); border-radius: 4px; overflow: hidden; }
.io-bar-fill { height: 100%; background: var(--accent); border-radius: 4px; transition: width 0.15s; }
.io-bar-val { color: var(--accent); width: 50px; text-align: right; font-size: 11px; }
.collapsible-title { cursor: pointer; user-select: none; }
.collapsible-title::before { content: '▸ '; }
.collapsible-title.open::before { content: '▾ '; }

/* Tab bar */
.tab-bar { display: flex; gap: 0; border-bottom: 1px solid var(--border); margin-bottom: 6px; }
.tab-btn { padding: 4px 14px; border: none; background: none; color: var(--dim); cursor: pointer; font-family: inherit; font-size: 11px; border-bottom: 2px solid transparent; }
.tab-btn.active { color: var(--accent); border-bottom-color: var(--accent); }
.tab-content { display: none; }
.tab-content.active { display: block; }

/* Source view */
.source-view { background: var(--bg2); border-radius: 3px; overflow: auto; max-height: 120px; font-size: 11px; line-height: 1.5; }
.source-view pre { margin: 0; padding: 4px; }
.source-line { display: flex; }
.source-linenum { color: var(--dim); width: 35px; text-align: right; padding-right: 8px; user-select: none; flex-shrink: 0; }
.source-code { white-space: pre; }
.source-line.active { background: rgba(79,195,247,0.15); }
.source-line.error { background: rgba(239,83,80,0.15); }
.scl-kw { color: #ce93d8; font-weight: 600; }
.scl-type { color: var(--accent); }
.scl-addr { color: var(--yellow); }
.scl-num { color: var(--orange); }
.scl-str { color: var(--green); }
.scl-cmt { color: var(--dim); font-style: italic; }

/* Debugger */
.badge-halted { background: #ff8800; color: #000; }
.bp-gutter { width: 14px; cursor: pointer; text-align: center; color: transparent; flex-shrink: 0; font-size: 9px; line-height: 1.5; user-select: none; }
.bp-gutter:hover { color: rgba(239,83,80,0.5); }
.bp-gutter.set { color: var(--red); }
.source-line.halted { background: rgba(255,136,0,0.2); }
.debug-bar { display: none; background: rgba(255,136,0,0.10); border-bottom: 1px solid #ff8800; padding: 4px 16px; font-size: 11px; align-items: center; gap: 12px; }
.debug-bar.show { display: flex; }
.dbg-loc { color: var(--orange); font-weight: 700; }
.call-stack { font-size: 11px; }
.call-frame { padding: 3px 6px; border-bottom: 1px solid var(--border); display: flex; gap: 8px; }
.call-frame.current { background: rgba(79,195,247,0.08); }
.call-frame .cf-block { color: var(--accent); }
.call-frame .cf-line { color: var(--dim); }

/* Signal generator */
.signal-row { display:flex; align-items:center; gap:6px; padding:3px 4px; border-bottom:1px solid var(--border); font-size:11px; }
.signal-addr { color:var(--yellow); min-width:60px; }
.signal-wave { color:var(--accent); min-width:44px; }
.signal-params { color:var(--dim); flex:1; font-size:10px; }
.signal-del { cursor:pointer; color:var(--dim); margin-left:auto; }
.signal-del:hover { color:var(--red); }
.sig-form { padding:4px 0; display:flex; flex-wrap:wrap; gap:4px; align-items:center; }
.sig-form select, .sig-form input[type=text], .sig-form input[type=number] { background:var(--bg2); border:1px solid var(--border); color:var(--text); font-family:inherit; font-size:11px; padding:2px 4px; border-radius:2px; }
.sig-form select { width:76px; }
.sig-form input[type=text] { width:64px; }
.sig-form input[type=number] { width:48px; }

/* Force dialog */
.modal-overlay { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.7); z-index: 100; align-items: center; justify-content: center; }
.modal-overlay.show { display: flex; }
.modal { background: var(--bg2); border: 1px solid var(--accent); border-radius: 6px; padding: 16px; min-width: 350px; }
.modal h3 { color: var(--accent); margin-bottom: 10px; font-size: 14px; }
.modal input { width: 100%; padding: 6px 8px; background: var(--bg); border: 1px solid var(--border); color: var(--text); font-family: inherit; font-size: 13px; margin: 4px 0 10px; border-radius: 3px; }
.modal .btn-group { display: flex; gap: 8px; justify-content: flex-end; }
</style>
</head>
<body>

<div class="header">
    <h1>TIA-SIM</h1>
    <div class="status">
        <span id="state-badge" class="badge badge-stop">STOP</span>
        <span id="error-badge" class="badge badge-error" style="display:none"></span>
        <span id="halted-badge" class="badge badge-halted" style="display:none">HALTED</span>
    </div>
    <div class="controls">
        <button class="btn btn-run" onclick="control('start')">&#9654; RUN</button>
        <button class="btn btn-stop" onclick="control('stop')">&#9632; STOP</button>
        <button class="btn" onclick="control('step')">&#9654;| STEP</button>
        <button class="btn" id="btn-dbg-resume" style="display:none;border-color:#ff8800;color:#ff8800" onclick="dbgResume()">&#9654; Resume</button>
        <button class="btn" id="btn-dbg-step" style="display:none;border-color:var(--yellow);color:var(--yellow)" onclick="dbgStep()">&#9654;| Step</button>
        <button class="btn" onclick="saveProject()" title="Save project JSON" style="border-color:var(--dim)">&#128427; Save</button>
        <button class="btn" onclick="loadProjectDialog()" title="Load project JSON" style="border-color:var(--dim)">&#128194; Load</button>
        <input type="file" id="proj-file" accept=".json" style="display:none" onchange="loadProjectFile(this)">
    </div>
</div>
<div class="debug-bar" id="debug-bar">
    <span>&#9632; HALTED at <span class="dbg-loc" id="dbg-location">—</span></span>
</div>

<div class="stats-bar">
    <span class="stat">Cycle:<b id="s-cycle">0</b></span>
    <span class="stat">Last:<b id="s-last">0</b>ms</span>
    <span class="stat">Min:<b id="s-min">0</b>ms</span>
    <span class="stat">Max:<b id="s-max">0</b>ms</span>
    <span class="stat">Avg:<b id="s-avg">0</b>ms</span>
    <span class="stat">Blocks:<b id="s-blocks">0</b></span>
    <span class="stat">Forces:<b id="s-forces">0</b></span>
</div>

<div class="main">
    <div class="panel" id="var-panel">
        <div class="panel-title">Variables</div>
        <input type="text" class="filter-input" id="var-filter" placeholder="Filter variables..." oninput="filterVars()">
        <table class="var-table">
            <thead><tr><th></th><th>Name</th><th>Value</th><th>Type</th></tr></thead>
            <tbody id="var-body"></tbody>
        </table>
    </div>

    <div class="panel">
        <div class="panel-title collapsible-title open" onclick="toggleCollapse(this,'io-content')">I/O Simulation</div>
        <div id="io-content" class="io-panel"></div>

        <div class="panel-title">Blocks</div>
        <div id="block-list"></div>

        <div class="panel-title" style="margin-top:12px">Trend Variables</div>
        <div id="trend-list" style="font-size:11px;color:var(--dim)">Click variable names to add trends</div>

        <div class="panel-title collapsible-title" onclick="toggleCollapse(this,'import-content')" style="margin-top:12px">TIA Import</div>
        <div id="import-content" style="display:none">
            <div style="padding:6px 0;font-size:11px;color:var(--dim)">
                XML (GlobalDB/FB) or CSV tag table
            </div>
            <label class="import-drop" id="import-drop" for="import-file">
                Drop .xml / .csv here or click
                <input type="file" id="import-file" accept=".xml,.csv" style="display:none" onchange="importFile(this)">
            </label>
            <div id="import-status" style="font-size:11px;margin-top:4px;color:var(--dim)"></div>
        </div>

        <div class="panel-title" style="margin-top:12px">Errors</div>
        <div id="error-list" class="error-list" style="font-size:11px;color:var(--dim)">No errors</div>

        <div class="panel-title collapsible-title" onclick="toggleCollapse(this,'sig-content')" style="margin-top:12px">Signal Generator</div>
        <div id="sig-content" style="display:none">
            <div id="sig-list" style="font-size:11px;color:var(--dim)">No signals</div>
            <div class="sig-form">
                <select id="sig-wave">
                    <option value="sine">Sine</option>
                    <option value="square">Square</option>
                    <option value="ramp">Ramp</option>
                    <option value="random">Random</option>
                </select>
                <input type="text" id="sig-addr" placeholder="%IW64" title="Address">
                <input type="number" id="sig-amp" placeholder="Amp" value="1" title="Amplitude" step="any">
                <input type="number" id="sig-off" placeholder="Off" value="0" title="Offset" step="any">
                <input type="number" id="sig-freq" placeholder="Hz" value="1" title="Frequency (Hz)" step="0.1" min="0.001">
                <button class="btn" onclick="addSignal()" style="font-size:10px;padding:2px 8px">+ Add</button>
            </div>
        </div>
    </div>

    <div class="panel trend-panel" style="grid-column:1/-1">
        <div class="tab-bar">
            <button class="tab-btn active" onclick="switchTab('trend')">Trend</button>
            <button class="tab-btn" onclick="switchTab('source')">SCL Source</button>
            <button class="tab-btn" onclick="switchTab('debug')">Debug</button>
        </div>
        <div id="tab-trend" class="tab-content active">
            <canvas id="trend-canvas"></canvas>
        </div>
        <div id="tab-source" class="tab-content">
            <div id="source-container" class="source-view"><pre>No source loaded</pre></div>
        </div>
        <div id="tab-debug" class="tab-content">
            <div style="display:flex;gap:12px;padding:4px 0;min-height:80px">
                <div style="flex:1;min-width:0">
                    <div class="panel-title" style="margin-bottom:4px">Call Stack</div>
                    <div id="call-stack" class="call-stack"><div style="color:var(--dim)">No active call</div></div>
                </div>
                <div style="flex:1;min-width:0">
                    <div class="panel-title" style="margin-bottom:4px">Breakpoints</div>
                    <div id="bp-list" style="font-size:11px;color:var(--dim)">No breakpoints set</div>
                </div>
            </div>
        </div>
    </div>
</div>

<div class="modal-overlay" id="force-modal">
    <div class="modal">
        <h3>Force Variable</h3>
        <label style="color:var(--dim);font-size:11px">Path</label>
        <input type="text" id="force-path" readonly>
        <label style="color:var(--dim);font-size:11px">Value</label>
        <input type="text" id="force-value" placeholder="Enter value..." autofocus>
        <div class="btn-group">
            <button class="btn" onclick="unforceVar()">Unforce</button>
            <button class="btn" style="border-color:var(--orange);color:var(--orange)" onclick="forceVar()">Force</button>
            <button class="btn" onclick="closeModal()">Cancel</button>
        </div>
    </div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.5/socket.io.min.js"></script>
<script>
const socket = io();
let allVars = {};
let trendVars = new Set();
let trendData = {};
const TREND_COLORS = ['#4fc3f7','#66bb6a','#ef5350','#ffca28','#ce93d8','#ffa726','#26c6da','#ff7043'];
let debugState = {halted: false, step_mode: 'run', call_stack: [], breakpoints: {}};
let sourceBlockRanges = {};

socket.on('update', (data) => {
    updateStatus(data.status);
    updateVars(data.variables);
    updateTrend(data.trends);
    if (data.io_state) renderIO(data.io_state);
    if (data.status && data.status.errors) updateErrors(data.status.errors);
    if (data.source_line !== undefined && sourceData) sourceData.current_line = data.source_line;
    if (data.debug) updateDebug(data.debug);
});

function updateStatus(s) {
    const badge = document.getElementById('state-badge');
    badge.textContent = s.state;
    badge.className = 'badge badge-' + s.state.toLowerCase();

    document.getElementById('s-cycle').textContent = s.stats.cycle_count;
    document.getElementById('s-last').textContent = s.stats.last_cycle_ms;
    document.getElementById('s-min').textContent = s.stats.min_cycle_ms;
    document.getElementById('s-max').textContent = s.stats.max_cycle_ms;
    document.getElementById('s-avg').textContent = s.stats.avg_cycle_ms;
    document.getElementById('s-blocks').textContent = s.blocks_loaded;
    document.getElementById('s-forces').textContent = s.forces_active;

    const eb = document.getElementById('error-badge');
    if (s.error_count > 0) {
        eb.style.display = '';
        eb.textContent = 'ERR: ' + s.error_count;
        eb.title = s.last_error;
    } else {
        eb.style.display = 'none';
    }
}

function updateVars(vars) {
    allVars = vars;
    renderVars();
}

function renderVars() {
    const filter = document.getElementById('var-filter').value.toLowerCase();
    const tbody = document.getElementById('var-body');
    let html = '';
    const paths = Object.keys(allVars).sort();
    for (const path of paths) {
        if (filter && !path.toLowerCase().includes(filter)) continue;
        const v = allVars[path];
        let valClass = 'val';
        let display = String(v.value);
        if (typeof v.value === 'boolean') {
            valClass = v.value ? 'val-bool-true' : 'val-bool-false';
            display = v.value ? 'TRUE' : 'FALSE';
        } else if (typeof v.value === 'number') {
            display = Number.isInteger(v.value) ? v.value : v.value.toFixed(3);
        }
        if (v.forced) valClass += ' forced';
        const forceClass = v.forced ? 'force-icon active' : 'force-icon';
        const trendClass = trendVars.has(path) ? 'color:var(--accent)' : '';
        html += `<tr>
            <td><span class="${forceClass}" onclick="openForce('${path}')" title="Force">&#9889;</span></td>
            <td style="${trendClass};cursor:pointer" onclick="toggleTrend('${path}')">${path}</td>
            <td class="${valClass}">${display}</td>
            <td class="type">${v.type}</td>
        </tr>`;
    }
    tbody.innerHTML = html;
}

function filterVars() { renderVars(); }

function control(action) {
    fetch('/api/control', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({action})});
}

function openForce(path) {
    document.getElementById('force-path').value = path;
    document.getElementById('force-value').value = allVars[path] ? String(allVars[path].value) : '';
    document.getElementById('force-modal').classList.add('show');
    setTimeout(() => document.getElementById('force-value').focus(), 100);
}

function closeModal() { document.getElementById('force-modal').classList.remove('show'); }

function forceVar() {
    const path = document.getElementById('force-path').value;
    let value = document.getElementById('force-value').value;
    // Try to parse value
    if (value === 'TRUE' || value === 'true') value = true;
    else if (value === 'FALSE' || value === 'false') value = false;
    else if (!isNaN(value) && value !== '') value = Number(value);
    fetch('/api/force', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({path, value})});
    closeModal();
}

function unforceVar() {
    const path = document.getElementById('force-path').value;
    fetch('/api/unforce', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({path})});
    closeModal();
}

function toggleTrend(path) {
    if (trendVars.has(path)) {
        trendVars.delete(path);
        fetch('/api/trend', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({path, action:'remove'})});
    } else {
        trendVars.add(path);
        fetch('/api/trend', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({path, action:'add'})});
    }
    updateTrendList();
    renderVars();
}

function updateTrendList() {
    const el = document.getElementById('trend-list');
    if (trendVars.size === 0) { el.innerHTML = 'Click variable names to add trends'; return; }
    let html = '';
    let i = 0;
    for (const v of trendVars) {
        html += `<div style="color:${TREND_COLORS[i%TREND_COLORS.length]}">${v} <span style="cursor:pointer;color:var(--dim)" onclick="toggleTrend('${v}')">✕</span></div>`;
        i++;
    }
    el.innerHTML = html;
}

function updateTrend(trends) {
    if (!trends) return;
    trendData = trends;
    drawTrend();
}

function drawTrend() {
    const canvas = document.getElementById('trend-canvas');
    const ctx = canvas.getContext('2d');
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * window.devicePixelRatio;
    canvas.height = rect.height * window.devicePixelRatio;
    ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
    const w = rect.width, h = rect.height;
    ctx.clearRect(0, 0, w, h);

    const vars = Object.keys(trendData);
    if (vars.length === 0) {
        ctx.fillStyle = '#555';
        ctx.font = '11px monospace';
        ctx.fillText('No trend variables selected', 10, h/2);
        return;
    }

    // Find global min/max
    let gMin = Infinity, gMax = -Infinity;
    for (const v of vars) {
        for (const val of trendData[v]) {
            if (val < gMin) gMin = val;
            if (val > gMax) gMax = val;
        }
    }
    if (gMin === gMax) { gMin -= 1; gMax += 1; }
    const margin = (gMax - gMin) * 0.1;
    gMin -= margin; gMax += margin;

    // Grid
    ctx.strokeStyle = '#333';
    ctx.lineWidth = 0.5;
    for (let i = 0; i <= 4; i++) {
        const y = 10 + (h-20) * i / 4;
        ctx.beginPath(); ctx.moveTo(40, y); ctx.lineTo(w-5, y); ctx.stroke();
        ctx.fillStyle = '#666'; ctx.font = '9px monospace';
        const val = gMax - (gMax - gMin) * i / 4;
        ctx.fillText(val.toFixed(1), 2, y + 3);
    }

    // Lines
    let ci = 0;
    for (const v of vars) {
        const data = trendData[v];
        if (!data || data.length < 2) { ci++; continue; }
        ctx.strokeStyle = TREND_COLORS[ci % TREND_COLORS.length];
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        for (let i = 0; i < data.length; i++) {
            const x = 40 + (w-45) * i / (data.length - 1);
            const y = 10 + (h-20) * (1 - (data[i] - gMin) / (gMax - gMin));
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.stroke();
        ci++;
    }
}

// ── I/O Panel ──
let ioConfig = null;

function loadIOConfig() {
    fetch('/api/io/config').then(r=>r.json()).then(cfg => {
        ioConfig = cfg;
        renderIO({});
    });
}

function renderIO(state) {
    if (!ioConfig) return;
    const el = document.getElementById('io-content');
    let html = '';
    const di = ioConfig.digital_inputs, ai = ioConfig.analog_inputs;
    const do_ = ioConfig.digital_outputs, ao = ioConfig.analog_outputs;
    if (di.length + ai.length + do_.length + ao.length === 0) {
        el.innerHTML = '<div style="color:var(--dim);font-size:11px">No I/O addresses found</div>';
        return;
    }
    if (di.length > 0) {
        html += '<div class="io-section"><div class="io-section-title">Digital Inputs</div>';
        for (const addr of di) {
            const on = !!state[addr];
            html += `<div class="io-row"><span class="io-addr">${addr}</span><div class="toggle-switch ${on?'on':''}" onclick="toggleIO('${addr}',${!on})"></div></div>`;
        }
        html += '</div>';
    }
    if (ai.length > 0) {
        html += '<div class="io-section"><div class="io-section-title">Analog Inputs</div>';
        for (const addr of ai) {
            const v = state[addr] || 0;
            html += `<div class="io-row"><span class="io-addr">${addr}</span><input type="range" class="io-slider" min="0" max="27648" value="${v}" oninput="setIO('${addr}',this.value)"><span class="io-slider-val">${v}</span></div>`;
        }
        html += '</div>';
    }
    if (do_.length > 0) {
        html += '<div class="io-section"><div class="io-section-title">Digital Outputs</div>';
        for (const addr of do_) {
            const on = !!state[addr];
            html += `<div class="io-row"><span class="io-addr">${addr}</span><div class="led-circle ${on?'on':''}"></div><span style="color:${on?'var(--green)':'var(--dim)'}">${on?'ON':'OFF'}</span></div>`;
        }
        html += '</div>';
    }
    if (ao.length > 0) {
        html += '<div class="io-section"><div class="io-section-title">Analog Outputs</div>';
        for (const addr of ao) {
            const v = state[addr] || 0;
            const pct = Math.min(100, Math.abs(v) / 27648 * 100);
            html += `<div class="io-row"><span class="io-addr">${addr}</span><div class="io-bar-track"><div class="io-bar-fill" style="width:${pct}%"></div></div><span class="io-bar-val">${v}</span></div>`;
        }
        html += '</div>';
    }
    el.innerHTML = html;
}

function toggleIO(addr, val) {
    fetch('/api/io', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({address:addr, value:val})});
}
function setIO(addr, val) {
    fetch('/api/io', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({address:addr, value:parseInt(val)})});
}

// ── Error Panel ──
function updateErrors(errors) {
    const el = document.getElementById('error-list');
    if (!errors || errors.length === 0) { el.innerHTML = '<div style="color:var(--dim)">No errors</div>'; return; }
    let html = '';
    for (const e of errors.reverse()) {
        const loc = e.block ? `${e.block}:${e.line}` : 'runtime';
        html += `<div class="error-item"><span class="err-cycle">Cycle ${e.cycle}</span><span class="err-loc">${loc}</span> <span class="err-msg">${e.message}</span></div>`;
    }
    el.innerHTML = html;
}

// ── Source View ──
let sourceData = null;

function loadSource() {
    fetch('/api/source').then(r=>r.json()).then(data => {
        sourceData = data;
        sourceBlockRanges = data.block_ranges || {};
        renderSource();
    });
}

function getBlockForLine(fname, lineNum) {
    const ranges = sourceBlockRanges[fname];
    if (!ranges) return null;
    let bestBlock = null, bestLine = -1;
    for (const [block, startLine] of Object.entries(ranges)) {
        if (startLine <= lineNum && startLine > bestLine) {
            bestBlock = block;
            bestLine = startLine;
        }
    }
    return bestBlock;
}

function renderSource() {
    if (!sourceData || !sourceData.files) return;
    const container = document.getElementById('source-container');
    const files = sourceData.files;
    const fnames = Object.keys(files);
    if (fnames.length === 0) { container.innerHTML = '<pre>No source loaded</pre>'; return; }
    const bps = debugState.breakpoints || {};
    const haltedBlock = (debugState.halted && debugState.call_stack.length > 0)
        ? debugState.call_stack[debugState.call_stack.length-1].block : null;
    const haltedLine = (debugState.halted && debugState.call_stack.length > 0)
        ? debugState.call_stack[debugState.call_stack.length-1].line : -1;
    let html = '';
    for (const fname of fnames) {
        html += `<div style="color:var(--accent);font-weight:700;padding:4px 4px 2px">${fname}</div>`;
        const lines = files[fname].split('\\n');
        html += '<pre>';
        for (let i = 0; i < lines.length; i++) {
            const ln = i + 1;
            const blockForLine = getBlockForLine(fname, ln);
            const isBp = blockForLine && (bps[blockForLine] || []).includes(ln);
            const isHalted = blockForLine && blockForLine === haltedBlock && ln === haltedLine;
            const isActive = !isHalted && (ln === sourceData.current_line);
            const isError = sourceData.error_lines && sourceData.error_lines.some(e => e.line === ln);
            let cls = 'source-line';
            if (isHalted) cls += ' halted';
            else if (isActive) cls += ' active';
            else if (isError) cls += ' error';
            const bpCls = isBp ? 'bp-gutter set' : 'bp-gutter';
            const bpClick = blockForLine ? `onclick="toggleBp('${blockForLine}',${ln})"` : '';
            html += `<div class="${cls}"><span class="${bpCls}" ${bpClick}>&#9679;</span><span class="source-linenum">${ln}</span><span class="source-code">${highlightSCL(escHtml(lines[i]))}</span></div>`;
        }
        html += '</pre>';
    }
    container.innerHTML = html;
    const scrollTarget = container.querySelector('.source-line.halted') ||
        (sourceData.current_line > 0 ? container.querySelector('.source-line.active') : null);
    if (scrollTarget) scrollTarget.scrollIntoView({block:'center',behavior:'smooth'});
}

// ── Debugger ──
function updateDebug(dbg) {
    debugState = dbg;
    const halted = dbg.halted;
    const hb = document.getElementById('halted-badge');
    if (hb) hb.style.display = halted ? '' : 'none';
    const r = document.getElementById('btn-dbg-resume');
    const s = document.getElementById('btn-dbg-step');
    if (r) r.style.display = halted ? '' : 'none';
    if (s) s.style.display = halted ? '' : 'none';
    const bar = document.getElementById('debug-bar');
    if (bar) bar.className = halted ? 'debug-bar show' : 'debug-bar';
    const loc = document.getElementById('dbg-location');
    if (loc && dbg.call_stack && dbg.call_stack.length > 0) {
        const top = dbg.call_stack[dbg.call_stack.length - 1];
        loc.textContent = top.block + ':' + top.line;
    }
    // Call Stack panel
    const cs = document.getElementById('call-stack');
    if (cs) {
        if (!dbg.call_stack || dbg.call_stack.length === 0) {
            cs.innerHTML = '<div style="color:var(--dim)">No active call</div>';
        } else {
            let html = '';
            for (let i = dbg.call_stack.length - 1; i >= 0; i--) {
                const f = dbg.call_stack[i];
                const isCur = (i === dbg.call_stack.length - 1);
                html += `<div class="call-frame${isCur ? ' current' : ''}"><span class="cf-block">${f.block}</span><span class="cf-line">line ${f.line}</span></div>`;
            }
            cs.innerHTML = html;
        }
    }
    // Breakpoints panel
    const bpl = document.getElementById('bp-list');
    if (bpl) {
        const all = [];
        for (const [block, lines] of Object.entries(dbg.breakpoints || {})) {
            for (const ln of lines) all.push({block, line: ln});
        }
        if (all.length === 0) {
            bpl.innerHTML = '<div style="color:var(--dim)">No breakpoints set</div>';
        } else {
            bpl.innerHTML = all.sort((a,b) => a.block.localeCompare(b.block) || a.line-b.line).map(bp =>
                `<div style="padding:2px 4px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:4px">` +
                `<span style="color:var(--red)">&#9679;</span>` +
                `<span style="color:var(--accent)">${bp.block}</span>` +
                `<span style="color:var(--dim)">:${bp.line}</span>` +
                `<span style="cursor:pointer;color:var(--dim);margin-left:auto" onclick="clearBp('${bp.block}',${bp.line})">&#10005;</span>` +
                `</div>`
            ).join('');
        }
    }
    if (sourceData && document.getElementById('tab-source').classList.contains('active')) {
        renderSource();
    }
}

function toggleBp(block, line) {
    const bps = debugState.breakpoints[block] || [];
    if (bps.includes(line)) {
        clearBp(block, line);
    } else {
        fetch('/api/debug/breakpoint', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({block, line})});
    }
}

function clearBp(block, line) {
    fetch('/api/debug/breakpoint', {method:'DELETE', headers:{'Content-Type':'application/json'}, body:JSON.stringify({block, line})});
}

function dbgResume() {
    fetch('/api/debug/resume', {method:'POST'});
}

function dbgStep() {
    fetch('/api/debug/step', {method:'POST'});
}

// ── Signal Generator ──
let signalList = [];

function loadSignals() {
    fetch('/api/signals').then(r=>r.json()).then(data => { signalList = data; renderSignals(); });
}

function renderSignals() {
    const el = document.getElementById('sig-list');
    if (!signalList || signalList.length === 0) {
        el.innerHTML = '<div style="color:var(--dim)">No signals</div>';
        return;
    }
    let html = '';
    signalList.forEach((s, i) => {
        html += `<div class="signal-row">` +
            `<span class="signal-addr">${s.address}</span>` +
            `<span class="signal-wave">${s.waveform}</span>` +
            `<span class="signal-params">${s.amplitude}@${s.frequency}Hz off:${s.offset}</span>` +
            `<span class="signal-del" onclick="removeSignal(${i})" title="Remove">&#10005;</span>` +
            `</div>`;
    });
    el.innerHTML = html;
}

function addSignal() {
    const addr = document.getElementById('sig-addr').value.trim() || '%IW64';
    const sig = {
        address: addr,
        waveform: document.getElementById('sig-wave').value,
        amplitude: parseFloat(document.getElementById('sig-amp').value) || 1.0,
        offset: parseFloat(document.getElementById('sig-off').value) || 0.0,
        frequency: parseFloat(document.getElementById('sig-freq').value) || 1.0,
        enabled: true
    };
    fetch('/api/signals', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(sig)})
        .then(r=>r.json()).then(data => { signalList = data; renderSignals(); });
}

function removeSignal(idx) {
    fetch('/api/signals/' + idx, {method:'DELETE'})
        .then(r=>r.json()).then(data => { signalList = data; renderSignals(); });
}

// ── Project Save / Load ──
function saveProject() {
    fetch('/api/project').then(r=>r.json()).then(data => {
        const blob = new Blob([JSON.stringify(data, null, 2)], {type:'application/json'});
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'tia-sim-project.json';
        a.click();
    });
}

function loadProjectDialog() {
    document.getElementById('proj-file').click();
}

function loadProjectFile(input) {
    const file = input.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = e => {
        try {
            const data = JSON.parse(e.target.result);
            fetch('/api/project', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)})
                .then(r=>r.json()).then(() => {
                    loadSignals();
                    // Reload trend vars from project
                    if (data.trend_vars) {
                        trendVars = new Set(data.trend_vars);
                        updateTrendList();
                        renderVars();
                    }
                });
        } catch(ex) { alert('Invalid project JSON: ' + ex); }
    };
    reader.readAsText(file);
    input.value = '';
}

function escHtml(s) { return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }

function highlightSCL(line) {
    // Comments
    line = line.replace(/(\\/\\/.*)$/gm, '<span class="scl-cmt">$1</span>');
    // Strings
    line = line.replace(/('(?:[^'\\\\]|\\\\.)*')/g, '<span class="scl-str">$1</span>');
    // Addresses
    line = line.replace(/(%[IQM][BWD]?\\d+(?:\\.\\d+)?)/g, '<span class="scl-addr">$1</span>');
    // Numbers
    line = line.replace(/\\b(\\d+(?:\\.\\d+)?)\\b/g, '<span class="scl-num">$1</span>');
    // Keywords
    const kw = /\\b(FUNCTION_BLOCK|END_FUNCTION_BLOCK|FUNCTION|END_FUNCTION|ORGANIZATION_BLOCK|END_ORGANIZATION_BLOCK|DATA_BLOCK|END_DATA_BLOCK|TYPE|END_TYPE|STRUCT|END_STRUCT|VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT|VAR_TEMP|VAR|END_VAR|BEGIN|IF|THEN|ELSIF|ELSE|END_IF|CASE|OF|END_CASE|FOR|TO|BY|DO|END_FOR|WHILE|END_WHILE|REPEAT|UNTIL|END_REPEAT|RETURN|EXIT|CONTINUE|AND|OR|XOR|NOT|MOD|TRUE|FALSE|REGION|END_REGION)\\b/g;
    line = line.replace(kw, '<span class="scl-kw">$1</span>');
    // Types
    const types = /\\b(Bool|Byte|Int|UInt|DInt|UDInt|SInt|USInt|Word|DWord|Real|LReal|Time|String|Char|Array)\\b/gi;
    line = line.replace(types, '<span class="scl-type">$1</span>');
    return line;
}

// ── Tabs ──
function switchTab(tab) {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    document.getElementById('tab-' + tab).classList.add('active');
    event.target.classList.add('active');
    if (tab === 'source') loadSource();
    if (tab === 'trend') drawTrend();
}

// ── Collapsible sections ──
function toggleCollapse(title, contentId) {
    title.classList.toggle('open');
    const el = document.getElementById(contentId);
    el.style.display = el.style.display === 'none' ? '' : 'none';
}

// ── TIA Import ──
function importFile(input) {
    const file = input.files[0];
    if (!file) return;
    const status = document.getElementById('import-status');
    status.textContent = 'Importing ' + file.name + '...';
    status.style.color = 'var(--accent)';
    const fd = new FormData();
    fd.append('file', file);
    fetch('/api/import/xml', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                const names = (data.block_info || []).map(b => b.name).join(', ');
                status.textContent = 'OK: ' + data.blocks + ' block(s) — ' + names;
                status.style.color = 'var(--green)';
            } else {
                status.textContent = 'Error: ' + data.error;
                status.style.color = 'var(--red)';
            }
            input.value = '';  // reset for re-upload
        })
        .catch(e => {
            status.textContent = 'Network error: ' + e;
            status.style.color = 'var(--red)';
            input.value = '';
        });
}

// Drag & drop support for import zone
document.addEventListener('DOMContentLoaded', () => {
    const drop = document.getElementById('import-drop');
    if (!drop) return;
    drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('drag-over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('drag-over'));
    drop.addEventListener('drop', e => {
        e.preventDefault();
        drop.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (!file) return;
        const fakeInput = { files: [file] };
        importFile(fakeInput);
    });
});

// Load blocks on start
fetch('/api/blocks').then(r=>r.json()).then(blocks => {
    const el = document.getElementById('block-list');
    let html = '';
    for (const b of blocks) {
        const cls = 'block-type-' + b.type.toLowerCase().replace('decl','');
        const typeName = b.type.replace('Decl','').replace('FunctionBlock','FB').replace('Function','FC').replace('OrgBlock','OB').replace('DataBlock','DB').replace('Type','UDT');
        html += `<div class="block-item"><span class="block-type ${cls}">${typeName}</span> <span class="block-name">${b.name}</span><span class="block-vars">${b.variables} vars</span></div>`;
    }
    el.innerHTML = html;
});

// Load I/O config and signals on start
loadIOConfig();
loadSignals();

// Handle Enter in force dialog
document.getElementById('force-value').addEventListener('keydown', e => { if (e.key === 'Enter') forceVar(); if (e.key === 'Escape') closeModal(); });
</script>
</body>
</html>"""


# ─── Flask App ───────────────────────────────────────────────────────────────

def create_app(runtime) -> tuple:
    """Create Flask app and SocketIO instance.

    Args:
        runtime: PlcRuntime instance

    Returns:
        (app, socketio) tuple
    """
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'tia-sim-2024'
    socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

    # ── Routes ───────────────────────────────────────────────────────────

    @app.route('/')
    def index():
        return DASHBOARD_HTML

    @app.route('/api/status')
    def api_status():
        return jsonify(runtime.get_status())

    @app.route('/api/variables')
    def api_variables():
        return jsonify(runtime.get_all_variables())

    @app.route('/api/blocks')
    def api_blocks():
        return jsonify(runtime.get_block_info())

    @app.route('/api/control', methods=['POST'])
    def api_control():
        data = request.get_json()
        action = data.get('action', '')

        if action == 'start':
            runtime.start()
        elif action == 'stop':
            runtime.stop()
        elif action == 'step':
            runtime.single_step()

        return jsonify({"ok": True, "state": runtime.state})

    @app.route('/api/force', methods=['POST'])
    def api_force():
        data = request.get_json()
        path = data.get('path', '')
        value = data.get('value')

        if path:
            runtime.write_var(path, value, force=True)

        return jsonify({"ok": True})

    @app.route('/api/unforce', methods=['POST'])
    def api_unforce():
        data = request.get_json()
        path = data.get('path', '')

        if path:
            runtime.unforce_var(path)

        return jsonify({"ok": True})

    @app.route('/api/trend', methods=['POST'])
    def api_trend():
        data = request.get_json()
        path = data.get('path', '')
        action = data.get('action', 'add')

        if action == 'add' and path:
            runtime.trend_vars.add(path)
        elif action == 'remove' and path:
            runtime.trend_vars.discard(path)
            runtime.trend_data.pop(path, None)

        return jsonify({"ok": True})

    @app.route('/api/load', methods=['POST'])
    def api_load():
        data = request.get_json()
        filepath = data.get('filepath', '')
        try:
            count = runtime.load_scl(filepath)
            return jsonify({"ok": True, "blocks": count})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.route('/api/io/config')
    def api_io_config():
        return jsonify(runtime.get_io_config())

    @app.route('/api/io', methods=['POST'])
    def api_io():
        data = request.get_json()
        addr = data.get('address', '')
        value = data.get('value')
        if addr:
            runtime.memory.write_address(addr, value)
        return jsonify({"ok": True})

    @app.route('/api/source')
    def api_source():
        return jsonify(runtime.get_source_info())

    @app.route('/api/import/xml', methods=['POST'])
    def api_import_xml():
        """Import TIA Portal XML upload (multipart) or file path (JSON)."""
        import tempfile, os
        # Multipart file upload
        if 'file' in request.files:
            f = request.files['file']
            suffix = ".xml" if f.filename.lower().endswith(".xml") else ".csv"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                f.save(tmp.name)
                tmp_path = tmp.name
            try:
                if suffix == ".xml":
                    n = runtime.load_xml(tmp_path)
                else:
                    n = runtime.load_csv_tags(tmp_path)
                return jsonify({"ok": True, "blocks": n,
                                "block_info": runtime.get_block_info()})
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 400
            finally:
                os.unlink(tmp_path)
        # JSON body with file path
        data = request.get_json(silent=True) or {}
        path = data.get("path", "")
        if not path:
            return jsonify({"ok": False, "error": "No file or path provided"}), 400
        try:
            if path.lower().endswith(".csv"):
                n = runtime.load_csv_tags(path)
            else:
                n = runtime.load_xml(path)
            return jsonify({"ok": True, "blocks": n,
                            "block_info": runtime.get_block_info()})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.route('/api/debug/breakpoint', methods=['POST'])
    def api_debug_set_bp():
        data = request.get_json()
        runtime.set_breakpoint(data.get('block', ''), int(data.get('line', 0)))
        return jsonify({"ok": True})

    @app.route('/api/debug/breakpoint', methods=['DELETE'])
    def api_debug_clear_bp():
        data = request.get_json()
        runtime.clear_breakpoint(data.get('block', ''), int(data.get('line', 0)))
        return jsonify({"ok": True})

    @app.route('/api/debug/resume', methods=['POST'])
    def api_debug_resume():
        runtime.debug_resume()
        return jsonify({"ok": True})

    @app.route('/api/debug/step', methods=['POST'])
    def api_debug_step():
        runtime.debug_step()
        return jsonify({"ok": True})

    @app.route('/api/signals', methods=['GET'])
    def api_signals_get():
        return jsonify(runtime.get_signals())

    @app.route('/api/signals', methods=['POST'])
    def api_signals_add():
        data = request.get_json()
        from .plc_runtime import SignalConfig
        cfg = SignalConfig()
        for k in ("address", "waveform", "amplitude", "offset", "frequency", "enabled"):
            if k in data:
                setattr(cfg, k, data[k])
        runtime.add_signal(cfg)
        return jsonify(runtime.get_signals())

    @app.route('/api/signals/<int:idx>', methods=['DELETE'])
    def api_signals_remove(idx):
        runtime.remove_signal(idx)
        return jsonify(runtime.get_signals())

    @app.route('/api/project', methods=['GET'])
    def api_project_get():
        return jsonify(runtime.save_project())

    @app.route('/api/project', methods=['POST'])
    def api_project_post():
        data = request.get_json()
        runtime.load_project(data)
        return jsonify({"ok": True})

    @app.route('/api/import/describe', methods=['POST'])
    def api_import_describe():
        """Preview what an XML contains without loading it."""
        import tempfile, os
        if 'file' in request.files:
            f = request.files['file']
            with tempfile.NamedTemporaryFile(delete=False, suffix=".xml") as tmp:
                f.save(tmp.name)
                tmp_path = tmp.name
            try:
                from .tia_xml_import import describe_xml
                info = describe_xml(tmp_path)
                return jsonify({"ok": True, "blocks": info})
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 400
            finally:
                os.unlink(tmp_path)
        return jsonify({"ok": False, "error": "No file provided"}), 400

    # ── WebSocket Updates ────────────────────────────────────────────────

    def emit_updates():
        """Background thread: emit periodic updates to all clients."""
        while True:
            try:
                trends = {}
                for var_path, data in runtime.trend_data.items():
                    trends[var_path] = list(data)

                socketio.emit('update', {
                    'status': runtime.get_status(),
                    'variables': runtime.get_all_variables(),
                    'trends': trends,
                    'io_state': runtime.get_io_state(),
                    'source_line': runtime.current_line,
                    'debug': runtime.get_debug_state(),
                })
            except Exception:
                pass
            socketio.sleep(0.2)  # 200ms update interval

    socketio.start_background_task(emit_updates)

    return app, socketio
