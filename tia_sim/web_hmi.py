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
    </div>
    <div class="controls">
        <button class="btn btn-run" onclick="control('start')">&#9654; RUN</button>
        <button class="btn btn-stop" onclick="control('stop')">&#9632; STOP</button>
        <button class="btn" onclick="control('step')">&#9654;| STEP</button>
    </div>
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
        <div class="panel-title">Blocks</div>
        <div id="block-list"></div>
        <div class="panel-title" style="margin-top:12px">Trend Variables</div>
        <div id="trend-list" style="font-size:11px;color:var(--dim)">Click variable names to add trends</div>
    </div>

    <div class="panel trend-panel" style="grid-column:1/-1">
        <div class="panel-title">Trend</div>
        <canvas id="trend-canvas"></canvas>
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

socket.on('update', (data) => {
    updateStatus(data.status);
    updateVars(data.variables);
    updateTrend(data.trends);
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
                })
            except Exception:
                pass
            socketio.sleep(0.2)  # 200ms update interval

    socketio.start_background_task(emit_updates)

    return app, socketio
