"""
web_ui.py - Plain, focused, black-on-white / white-on-black web interface for sandwich.
Zero external dependencies, zero audio APIs, self-hosted OpenDyslexic support.
"""

WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sandwich</title>
<style>
@font-face {
    font-family: "OpenDyslexic";
    src: url("/fonts/OpenDyslexic-Regular.woff") format("woff");
    font-weight: 400;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: "OpenDyslexic";
    src: url("/fonts/OpenDyslexic-Bold.woff") format("woff");
    font-weight: 700;
    font-style: normal;
    font-display: swap;
}

:root {
    --bg: #ffffff;
    --fg: #000000;
    --muted: #555555;
    --subtle: #f2f2f2;
    --hover: #e6e6e6;
    --line: #d4d4d4;
    --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    --font-mono: ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}

[data-theme="dark"] {
    --bg: #000000;
    --fg: #ffffff;
    --muted: #aaaaaa;
    --subtle: #181818;
    --hover: #262626;
    --line: #333333;
}

body.dyslexia-friendly {
    --font-sans: "OpenDyslexic", sans-serif;
    --font-mono: "OpenDyslexic", monospace;
    letter-spacing: 0.04em;
    word-spacing: 0.14em;
    line-height: 1.65;
}

* { box-sizing: border-box; }

html, body {
    margin: 0;
    padding: 0;
    min-height: 100%;
    background: var(--bg);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 16px;
    line-height: 1.5;
    -webkit-text-size-adjust: 100%;
    overflow-x: hidden;
}

a {
    color: var(--fg);
    text-decoration: underline;
}

header.topbar {
    background: var(--bg);
    padding: 16px 18px;
}

.topbar-inner {
    max-width: 920px;
    margin: 0 auto;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
}

.topbar-main {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex: 1 1 auto;
    min-width: 0;
}

.brand {
    font-family: var(--font-sans);
    font-size: 20px;
    font-weight: 700;
    color: var(--fg);
    background: none;
    border: none;
    padding: 4px 0;
    cursor: pointer;
    white-space: nowrap;
}

.controls-group {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
}

.top-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 36px;
    padding: 6px 11px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    white-space: nowrap;
}

.top-btn:hover {
    background: var(--hover);
}

.top-btn[aria-pressed="true"] {
    background: var(--fg);
    color: var(--bg);
}

.gh-link {
    font-size: 13px;
    white-space: nowrap;
    padding: 6px 0;
}

@media (max-width: 780px) {
    header.topbar {
        padding: 12px 14px;
    }
    .topbar-inner {
        flex-direction: column;
        align-items: stretch;
        gap: 8px;
    }
    .topbar-main {
        width: 100%;
    }
    .top-btn {
        font-size: 12px;
        padding: 6px 9px;
    }
    .gh-link {
        white-space: normal;
        text-align: left;
        font-size: 13px;
        padding: 4px 0;
    }
}

main {
    max-width: 760px;
    margin: 0 auto;
    padding: 36px 18px 64px;
}

@media (max-width: 560px) {
    main {
        padding: 20px 14px 56px;
    }
}

.hidden {
    display: none !important;
}

/* =========================================================================
   Home View: ONLY the question and big plain lowercase buttons
   ========================================================================= */
#home-view {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
}

#home-view h1 {
    font-size: clamp(24px, 5.5vw, 32px);
    font-weight: 700;
    margin: 0 0 28px;
    line-height: 1.25;
}

.home-grid {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
}

@media (max-width: 540px) {
    .home-grid {
        grid-template-columns: 1fr;
        gap: 12px;
    }
}

.home-btn {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    justify-content: center;
    gap: 6px;
    width: 100%;
    min-height: 108px;
    padding: 22px 22px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    text-align: left;
    font-family: var(--font-sans);
    cursor: pointer;
}

.home-btn:hover {
    background: var(--hover);
}

.home-btn .hb-title {
    font-size: 21px;
    font-weight: 700;
    line-height: 1.25;
}

.home-btn .hb-desc {
    font-size: 14px;
    color: var(--muted);
    line-height: 1.35;
}

@media (max-width: 540px) {
    .home-btn {
        min-height: 86px;
        padding: 18px;
    }
    .home-btn .hb-title {
        font-size: 20px;
    }
}

/* =========================================================================
   Activity View: Single focused tool, centered, plain
   ========================================================================= */
#activity-view {
    max-width: 680px;
    margin: 0 auto;
}

.activity-nav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 24px;
}

.back-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-height: 44px;
    padding: 8px 14px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 15px;
    font-weight: 600;
    cursor: pointer;
}

.back-btn:hover {
    background: var(--hover);
}

.section-block {
    margin-bottom: 28px;
}

.head-block {
    margin-bottom: 20px;
}

.head-block h2 {
    font-size: clamp(24px, 5vw, 28px);
    font-weight: 700;
    margin: 0 0 6px;
    line-height: 1.2;
}

.head-block p {
    margin: 0;
    color: var(--muted);
    font-size: 15px;
}

.controls {
    display: flex;
    flex-direction: column;
    gap: 18px;
}

.row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
    gap: 12px;
}

.field {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.field label {
    font-size: 14px;
    font-weight: 600;
    color: var(--fg);
}

input[type="text"], input[type="number"], select, textarea {
    width: 100%;
    min-height: 46px;
    padding: 10px 12px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 16px;
}

textarea {
    font-family: var(--font-mono);
    font-size: 14px;
    min-height: 88px;
    resize: vertical;
}

input:focus, select:focus, textarea:focus {
    outline: 2px solid var(--fg);
    outline-offset: -2px;
}

.pitch-pad {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 6px;
}

@media (max-width: 540px) {
    .pitch-pad {
        grid-template-columns: repeat(4, minmax(0, 1fr));
    }
}

.pitch-btn {
    min-height: 48px;
    padding: 10px 4px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-mono);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    text-align: center;
}

.pitch-btn:hover {
    background: var(--hover);
}

.pitch-btn.selected {
    background: var(--fg);
    color: var(--bg);
}

.chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}

.chip {
    min-height: 42px;
    padding: 8px 13px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-mono);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
}

.chip:hover {
    background: var(--hover);
}

.toggles {
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
}

.toggle-label {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    min-height: 40px;
    font-size: 15px;
    cursor: pointer;
}

.toggle-label input {
    width: 18px;
    height: 18px;
    accent-color: var(--fg);
}

.actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 4px;
}

.btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 48px;
    padding: 12px 20px;
    border: none;
    background: var(--subtle);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 16px;
    font-weight: 600;
    cursor: pointer;
}

.btn:hover {
    background: var(--hover);
}

.btn-primary {
    background: var(--fg);
    color: var(--bg);
    flex: 1 1 180px;
}

.btn-primary:hover {
    opacity: 0.85;
    background: var(--fg);
}

/* =========================================================================
   Results, Plain Link Download, Compact Scrollable JSON
   ========================================================================= */
#result-panel {
    padding-top: 20px;
    border-top: 1px solid var(--line);
}

.error-box {
    padding: 12px 14px;
    background: var(--subtle);
    color: var(--fg);
    font-weight: 600;
    font-size: 15px;
}

.summary-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 18px;
    margin-bottom: 14px;
    font-size: 15px;
}

.summary-item strong {
    font-weight: 700;
}

.table-wrap {
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    margin: 10px 0 18px;
}

table.data {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-mono);
    font-size: 14px;
}

table.data th, table.data td {
    padding: 8px 10px 8px 0;
    text-align: left;
    border-bottom: 1px solid var(--line);
    white-space: nowrap;
}

table.data th {
    font-family: var(--font-sans);
    font-size: 13px;
    font-weight: 700;
    border-bottom: 2px solid var(--fg);
}

table.data td.num, table.data th.num {
    text-align: right;
    padding-right: 14px;
}

table.data td.wrap {
    white-space: normal;
    min-width: 180px;
}

.subhead {
    margin: 20px 0 8px;
    font-size: 16px;
    font-weight: 700;
}

.grid-strip {
    display: flex;
    width: 100%;
    gap: 4px;
    margin: 12px 0;
    overflow-x: auto;
}

.grid-block {
    padding: 10px 8px;
    background: var(--subtle);
    text-align: center;
    min-width: 54px;
}

.grid-block .gb-label {
    font-weight: 700;
    font-size: 16px;
}

.grid-block .gb-meta {
    font-size: 12px;
    color: var(--muted);
    font-family: var(--font-mono);
}

.neg-compare {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 14px;
    margin: 12px 0;
}

.neg-card {
    padding: 14px;
    background: var(--subtle);
}

.neg-card .nc-label {
    font-size: 13px;
    color: var(--muted);
    margin-bottom: 6px;
}

.neg-card .nc-notes {
    font-family: var(--font-mono);
    font-size: 17px;
    font-weight: 700;
}

.neg-card .nc-chord {
    font-size: 15px;
    margin-top: 6px;
}

pre.tree-box {
    margin: 8px 0 0;
    padding: 12px;
    background: var(--subtle);
    font-family: var(--font-mono);
    font-size: 13px;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-word;
}

.json-section {
    margin-top: 18px;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
}

.download-links {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 16px;
    align-items: center;
}

.notation-block {
    margin: 14px 0 18px;
}

.notation-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 8px;
}

.notation-wrap {
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    padding: 12px 10px;
    background: var(--subtle);
    color: var(--fg);
}

.notation-wrap svg {
    display: block;
    color: var(--fg);
}

.link-btn {
    background: none;
    border: none;
    padding: 0;
    margin: 0;
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 14px;
    text-decoration: underline;
    cursor: pointer;
}

details.json-toggle {
    width: 100%;
}

details.json-toggle summary {
    cursor: pointer;
    font-size: 14px;
    color: var(--fg);
    user-select: none;
}

pre.json-box {
    margin: 10px 0 0;
    padding: 12px;
    background: var(--subtle);
    font-family: var(--font-mono);
    font-size: 13px;
    line-height: 1.45;
    max-height: 290px;
    overflow-y: auto;
    overflow-x: auto;
    white-space: pre;
}
</style>
</head>
<body>
<header class="topbar">
    <div class="topbar-inner">
        <div class="topbar-main">
            <button type="button" class="brand" id="brand-home">sandwich</button>
            <div class="controls-group">
                <button type="button" class="top-btn" id="dyslexia-btn" aria-pressed="false">dyslexia-friendly</button>
                <button type="button" class="top-btn" id="theme-btn" aria-pressed="false">dark mode</button>
            </div>
        </div>
        <a class="gh-link" href="https://github.com/jordan-lenchitz/sandwich" target="_blank" rel="noopener">source code / download sandwich (github)</a>
    </div>
</header>

<main>
    {% if command or stdout or stderr %}
    <section class="section-block" id="server-output">
        {% if command %}<div class="subhead" style="margin-top:0">command: {{ command }}</div>{% endif %}
        {% if stderr %}<div class="error-box">{{ stderr }}</div>{% endif %}
        {% if stdout %}<pre class="tree-box">{{ stdout }}</pre>{% endif %}
    </section>
    {% endif %}

    <section id="home-view">
        <h1>what would you like to do?</h1>
        <div class="home-grid" id="tool-grid">
            <button type="button" class="home-btn" data-tool="subs">
                <span class="hb-title">tritone subs</span>
                <span class="hb-desc">find and rank chord substitutions</span>
            </button>
            <button type="button" class="home-btn" data-tool="key">
                <span class="hb-title">detect key</span>
                <span class="hb-desc">guess key or mode from notes</span>
            </button>
            <button type="button" class="home-btn" data-tool="generate">
                <span class="hb-title">generate song</span>
                <span class="hb-desc">expand a chord vamp into sections</span>
            </button>
            <button type="button" class="home-btn" data-tool="harmonize">
                <span class="hb-title">harmonize</span>
                <span class="hb-desc">suggest chords for a melody</span>
            </button>
            <button type="button" class="home-btn" data-tool="negative">
                <span class="hb-title">negative harmony</span>
                <span class="hb-desc">reflect notes across a key axis</span>
            </button>
            <button type="button" class="home-btn" data-tool="modulate">
                <span class="hb-title">modulate</span>
                <span class="hb-desc">voice leading between two keys</span>
            </button>
            <button type="button" class="home-btn" data-tool="grid">
                <span class="hb-title">section grid</span>
                <span class="hb-desc">recursive bar and time structure</span>
            </button>
            <button type="button" class="home-btn" data-tool="parse">
                <span class="hb-title">parse melody</span>
                <span class="hb-desc">read text, lilypond, or musicxml</span>
            </button>
        </div>
    </section>

    <section id="activity-view" class="hidden">
        <div class="activity-nav">
            <button type="button" class="back-btn" id="back-btn">&larr; back</button>
            <button type="button" class="btn" id="surprise-top-btn" style="min-height:44px;padding:8px 14px;font-size:15px;">surprise me</button>
        </div>
        <div class="section-block" id="workspace"></div>
        <div class="section-block hidden" id="result-panel"></div>
    </section>
</main>

<script>
const PITCHES = [
    { label: 'c', val: 'c' },
    { label: 'c#/db', val: 'db' },
    { label: 'd', val: 'd' },
    { label: 'eb', val: 'eb' },
    { label: 'e', val: 'e' },
    { label: 'f', val: 'f' },
    { label: 'f#/gb', val: 'f#' },
    { label: 'g', val: 'g' },
    { label: 'ab', val: 'ab' },
    { label: 'a', val: 'a' },
    { label: 'bb', val: 'bb' },
    { label: 'b', val: 'b' }
];

const QUALITIES = [
    ['7', 'dominant 7 (7)'],
    ['maj7', 'major 7 (maj7)'],
    ['m7', 'minor 7 (m7)'],
    ['m7b5', 'half-diminished (m7b5)'],
    ['dim7', 'diminished 7 (dim7)'],
    ['9', 'dominant 9 (9)'],
    ['7#11', 'lydian dominant (7#11)'],
    ['7b9', 'dominant b9 (7b9)'],
    ['mmaj7', 'minor major 7 (mmaj7)'],
    ['aug7', 'augmented 7 (aug7)'],
    ['7sus4', 'dominant 7sus4'],
    ['maj', 'major triad'],
    ['min', 'minor triad']
];

const MODES = [
    ['major', 'major'],
    ['minor', 'minor'],
    ['dorian', 'dorian'],
    ['phrygian', 'phrygian'],
    ['lydian', 'lydian'],
    ['mixolydian', 'mixolydian'],
    ['harmonic_minor', 'harmonic minor'],
    ['melodic_minor', 'melodic minor']
];

const VAMP_PRESETS = [
    { label: 'abmaj7 | dm7b5 | abmaj7 | dbmaj7', val: 'ab c eb g | ab c d f | ab c eb g | ab c db f' },
    { label: 'cmaj7 | am7 | dm7 | g7', val: 'c e g b | a c e g | d f a c | g b d f' },
    { label: 'dm7 | g7 | cmaj7 | a7', val: 'd f a c | g b d f | c e g b | a c# e g' },
    { label: 'fm7 | bb7 | ebmaj7 | abmaj7', val: 'f ab c eb | bb d f ab | eb g bb d | ab c eb g' },
    { label: 'em7 | a7 | dmaj7 | b7', val: 'e g b d | a c# e g | d f# a c# | b d# f# a' }
];

const MELODY_PRESETS = [
    { label: 'c major scale', val: 'c4q d4e e4e f4q g4q a4q b4q c5h', key: '' },
    { label: 'a harmonic minor', val: 'a4 b4 c5 d5 e5 f5 g#5 a5', key: '' },
    { label: 'chromatic turn to V', val: 'c4q e4q f#4q g4h', key: 'C major' },
    { label: 'arpeggio phrase', val: 'c4e e4e g4e c5e b4q g4q a4q g4h', key: 'C major' },
    { label: 'dorian riff', val: 'd4q f4e g4e a4q b4q c5q a4h', key: 'D dorian' }
];

const GRID_PRESETS = [
    { label: '4 min rondo (ABACABA)', length_sec: 240, tempo: 80, meter: '4/4', ostinato_bars: 4, top: 'ABACABA', sub: 'A=aaba,B=aabc,C=aabc' },
    { label: '3 min song form (ABACA)', length_sec: 180, tempo: 112, meter: '4/4', ostinato_bars: 4, top: 'ABACA', sub: 'A=aaba,B=ab,C=abc' },
    { label: '5 min jazz AABA', length_sec: 300, tempo: 128, meter: '4/4', ostinato_bars: 8, top: 'AABA', sub: 'A=abac,B=abcd' },
    { label: '2.5 min 5/4 odd meter', length_sec: 150, tempo: 100, meter: '5/4', ostinato_bars: 4, top: 'ABAB', sub: 'A=aab,B=abc' }
];

const homeView = document.getElementById('home-view');
const activityView = document.getElementById('activity-view');
const workspace = document.getElementById('workspace');
const resultPanel = document.getElementById('result-panel');
const toolGrid = document.getElementById('tool-grid');
const backBtn = document.getElementById('back-btn');
const brandHome = document.getElementById('brand-home');
const surpriseTopBtn = document.getElementById('surprise-top-btn');
const themeBtn = document.getElementById('theme-btn');
const dyslexiaBtn = document.getElementById('dyslexia-btn');

let activeToolName = 'result';
let lastResultJson = null;
let lastResultSvg = null;
let showNotationPref = true;
let currentSurpriseHandler = null;
let surpriseIdx = 0;

function nextPick(arr) {
    const item = arr[surpriseIdx % arr.length];
    surpriseIdx += 1;
    return item;
}

function esc(s) {
    return String(s == null ? '' : s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function optsHtml(pairs, selected) {
    return pairs.map(([v, lbl]) =>
        `<option value="${esc(v)}"${v === selected ? ' selected' : ''}>${esc(lbl)}</option>`
    ).join('');
}

function pitchOptsHtml(selected, includeNone) {
    let out = includeNone ? `<option value="">none (any)</option>` : '';
    for (const p of PITCHES) {
        out += `<option value="${esc(p.val)}"${p.val === selected ? ' selected' : ''}>${esc(p.label)}</option>`;
    }
    return out;
}

function renderTable(headers, rows, numCols = new Set(), wrapCols = new Set()) {
    const ths = headers.map((h, i) => `<th class="${numCols.has(i) ? 'num' : ''}">${esc(h)}</th>`).join('');
    const trs = rows.map(r => '<tr>' + r.map((c, i) => {
        const cls = [numCols.has(i) ? 'num' : '', wrapCols.has(i) ? 'wrap' : ''].filter(Boolean).join(' ');
        return `<td${cls ? ` class="${cls}"` : ''}>${esc(c)}</td>`;
    }).join('') + '</tr>').join('');
    return `<div class="table-wrap"><table class="data"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`;
}

function downloadLastJson() {
    if (lastResultJson == null) return;
    const blob = new Blob([JSON.stringify(lastResultJson, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `sandwich-${activeToolName}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function makeStandaloneSvg(inlineSvg) {
    if (!inlineSvg) return '';
    // Ensure downloaded SVG always renders with crisp black ink on white paper
    let out = inlineSvg.replace(/<svg\b([^>]*)>/, (match, attrs) => {
        if (/style="/.test(attrs)) {
            return `<svg${attrs.replace(/style="([^"]*)"/, 'style="$1;color:#000000"')}>`;
        }
        return `<svg${attrs} style="color:#000000">`;
    });
    if (!/<rect\s+width="100%"\s+height="100%"\s+fill="#ffffff"/.test(out)) {
        out = out.replace(/(<svg\b[^>]*>)/, '$1\n  <rect width="100%" height="100%" fill="#ffffff"/>');
    }
    return out;
}

function downloadLastSvg() {
    if (!lastResultSvg) return;
    const standalone = makeStandaloneSvg(lastResultSvg);
    const blob = new Blob([standalone], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `sandwich-${activeToolName}.svg`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function showResult(htmlBody, rawJson, svgMarkup) {
    const cleanJson = rawJson && typeof rawJson === 'object' ? { ...rawJson } : rawJson;
    if (cleanJson && typeof cleanJson === 'object' && 'svg' in cleanJson) {
        delete cleanJson.svg;
    }
    lastResultJson = cleanJson;
    lastResultSvg = svgMarkup || null;
    resultPanel.classList.remove('hidden');

    let notationHtml = '';
    if (lastResultSvg) {
        notationHtml = `
            <div class="notation-block">
                <div class="notation-bar">
                    <span class="subhead" style="margin:0;">keyboard notation</span>
                    <button type="button" class="link-btn" id="toggle-notation-btn">${showNotationPref ? 'hide notation' : 'show notation'}</button>
                </div>
                <div class="notation-wrap${showNotationPref ? '' : ' hidden'}" id="notation-wrap">${lastResultSvg}</div>
            </div>
        `;
    }

    const svgDownloadBtn = lastResultSvg
        ? '<button type="button" class="link-btn" id="download-svg-btn">download svg</button>'
        : '';

    resultPanel.innerHTML = notationHtml + htmlBody + `
        <div class="json-section">
            <div class="download-links">
                <button type="button" class="link-btn" id="download-json-btn">download json</button>
                ${svgDownloadBtn}
            </div>
            <details class="json-toggle">
                <summary>view json</summary>
                <pre class="json-box">${esc(JSON.stringify(cleanJson, null, 2))}</pre>
            </details>
        </div>
    `;
    document.getElementById('download-json-btn').addEventListener('click', downloadLastJson);
    if (lastResultSvg) {
        document.getElementById('download-svg-btn').addEventListener('click', downloadLastSvg);
        const toggleBtn = document.getElementById('toggle-notation-btn');
        const wrap = document.getElementById('notation-wrap');
        toggleBtn.addEventListener('click', () => {
            showNotationPref = !showNotationPref;
            wrap.classList.toggle('hidden', !showNotationPref);
            toggleBtn.textContent = showNotationPref ? 'hide notation' : 'show notation';
        });
    }
}

function showError(msg) {
    lastResultJson = null;
    lastResultSvg = null;
    resultPanel.classList.remove('hidden');
    resultPanel.innerHTML = `<div class="error-box">${esc(msg)}</div>`;
}

async function postJson(url, payload) {
    const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
        throw new Error(data.detail || data.stderr || 'request failed');
    }
    return data;
}

// =========================================================================
// Theme & Dyslexia-Friendly Preferences (default: black on white)
// =========================================================================
function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    const isDark = theme === 'dark';
    themeBtn.textContent = isDark ? 'light mode' : 'dark mode';
    themeBtn.setAttribute('aria-pressed', String(isDark));
    try { localStorage.setItem('sandwich-theme', theme); } catch (_) {}
}

function applyDyslexia(enabled) {
    document.body.classList.toggle('dyslexia-friendly', enabled);
    dyslexiaBtn.setAttribute('aria-pressed', String(enabled));
    try { localStorage.setItem('sandwich-dyslexia', enabled ? '1' : '0'); } catch (_) {}
}

(function initPrefs() {
    let savedTheme = null;
    let savedDys = null;
    try {
        savedTheme = localStorage.getItem('sandwich-theme');
        savedDys = localStorage.getItem('sandwich-dyslexia');
    } catch (_) {}
    applyTheme(savedTheme === 'dark' ? 'dark' : 'light');
    applyDyslexia(savedDys === '1');
})();

themeBtn.addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme') || 'light';
    applyTheme(cur === 'dark' ? 'light' : 'dark');
});

dyslexiaBtn.addEventListener('click', () => {
    applyDyslexia(!document.body.classList.contains('dyslexia-friendly'));
});

// =========================================================================
// Navigation: Home <-> Focused Activity
// =========================================================================
function showHome(pushState) {
    activityView.classList.add('hidden');
    resultPanel.classList.add('hidden');
    homeView.classList.remove('hidden');
    currentSurpriseHandler = null;
    lastResultJson = null;
    window.scrollTo(0, 0);
    if (pushState) {
        window.history.pushState({ tool: null }, '', '/');
    }
}

function openTool(tool, pushState) {
    activeToolName = tool;
    homeView.classList.add('hidden');
    activityView.classList.remove('hidden');
    resultPanel.classList.add('hidden');
    resultPanel.innerHTML = '';
    lastResultJson = null;
    renderTool(tool);
    window.scrollTo(0, 0);
    if (pushState) {
        window.history.pushState({ tool }, '', '#' + tool);
    }
}

backBtn.addEventListener('click', () => showHome(true));
brandHome.addEventListener('click', () => showHome(true));
surpriseTopBtn.addEventListener('click', () => {
    if (currentSurpriseHandler) currentSurpriseHandler();
});

window.addEventListener('popstate', () => {
    const hash = (window.location.hash || '').replace(/^#/, '');
    const valid = ['subs', 'key', 'generate', 'harmonize', 'negative', 'modulate', 'grid', 'parse'];
    if (valid.includes(hash)) {
        openTool(hash, false);
    } else {
        showHome(false);
    }
});

// =========================================================================
// Tool Renderers
// =========================================================================
function renderTool(tool) {
    if (tool === 'key') renderKeyTool();
    else if (tool === 'subs') renderSubsTool();
    else if (tool === 'generate') renderGenerateTool();
    else if (tool === 'harmonize') renderHarmonizeTool();
    else if (tool === 'negative') renderNegativeTool();
    else if (tool === 'modulate') renderModulateTool();
    else if (tool === 'grid') renderGridTool();
    else if (tool === 'parse') renderParseTool();
}

function renderKeyTool() {
    let selected = new Set(['a', 'b', 'c', 'd', 'e', 'f#', 'g#']);
    workspace.innerHTML = `
        <div class="head-block">
            <h2>detect key</h2>
            <p>tap notes to build a collection, then detect likely keys and modes.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label>tap notes</label>
                <div class="pitch-pad" id="key-pad"></div>
            </div>
            <div class="field">
                <label for="key-text">selected notes</label>
                <input type="text" id="key-text" value="a b c d e f# g#">
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">detect key</button>
                <button type="button" class="btn" id="btn-clear">clear</button>
            </div>
        </div>
    `;
    const pad = document.getElementById('key-pad');
    const txt = document.getElementById('key-text');

    function syncPad() {
        pad.innerHTML = PITCHES.map(p =>
            `<button type="button" class="pitch-btn${selected.has(p.val) ? ' selected' : ''}" data-val="${p.val}">${p.label}</button>`
        ).join('');
        pad.querySelectorAll('.pitch-btn').forEach(b => {
            b.addEventListener('click', () => {
                const v = b.dataset.val;
                if (selected.has(v)) selected.delete(v); else selected.add(v);
                txt.value = Array.from(selected).join(' ');
                syncPad();
            });
        });
    }
    syncPad();

    async function run() {
        try {
            const data = await postJson('/api/key', { pitches: txt.value });
            const top = data.candidates[0];
            const rows = data.candidates.slice(0, 10).map(c => [
                c.name, c.score.toFixed(3), (c.correlation >= 0 ? '+' : '') + c.correlation.toFixed(2),
                Math.round(c.in_scale_ratio * 100) + '%'
            ]);
            const summary = top ? `<div class="summary-row"><span class="summary-item"><strong>top match:</strong> ${esc(top.name)}</span><span class="summary-item"><strong>fit:</strong> ${Math.round(top.in_scale_ratio * 100)}%</span></div>` : '';
            showResult(summary + renderTable(['key / scale', 'score', 'correlation', 'in-scale fit'], rows, new Set([1, 2, 3])), data);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    document.getElementById('btn-clear').addEventListener('click', () => { selected.clear(); txt.value = ''; syncPad(); });
    currentSurpriseHandler = () => {
        const presets = [
            ['a', 'b', 'c', 'd', 'e', 'f#', 'g#'],
            ['c', 'd', 'e', 'f', 'g', 'a', 'b'],
            ['d', 'e', 'f', 'g', 'a', 'b', 'c'],
            ['eb', 'f', 'g', 'a', 'bb', 'c', 'd'],
            ['bb', 'db', 'eb', 'e', 'f', 'ab'],
            ['d', 'e', 'f', 'g', 'a', 'bb', 'c#']
        ];
        const pick = nextPick(presets);
        selected = new Set(pick);
        txt.value = pick.join(' ');
        syncPad();
        run();
    };
}

function renderSubsTool() {
    let rootVal = 'g';
    workspace.innerHTML = `
        <div class="head-block">
            <h2>tritone subs</h2>
            <p>pick a root, chord quality, and optional resolution target.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label>chord root</label>
                <div class="pitch-pad" id="subs-pad"></div>
            </div>
            <div class="row">
                <div class="field">
                    <label for="subs-quality">quality</label>
                    <select id="subs-quality">${optsHtml(QUALITIES, '7')}</select>
                </div>
                <div class="field">
                    <label for="subs-target">resolves to</label>
                    <select id="subs-target">${pitchOptsHtml('c', true)}</select>
                </div>
                <div class="field">
                    <label for="subs-top">results</label>
                    <select id="subs-top">
                        <option value="5">top 5</option>
                        <option value="10" selected>top 10</option>
                        <option value="15">top 15</option>
                    </select>
                </div>
            </div>
            <div class="toggles">
                <label class="toggle-label"><input type="checkbox" id="subs-all"> include all qualities</label>
            </div>
            <div class="field">
                <label for="subs-pitches">or custom pitches (optional)</label>
                <input type="text" id="subs-pitches" placeholder="e.g. g b d f">
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">find substitutions</button>
            </div>
        </div>
    `;
    const pad = document.getElementById('subs-pad');
    const qSel = document.getElementById('subs-quality');
    const tSel = document.getElementById('subs-target');
    const topSel = document.getElementById('subs-top');
    const allChk = document.getElementById('subs-all');
    const pTxt = document.getElementById('subs-pitches');

    function syncPad() {
        pad.innerHTML = PITCHES.map(p =>
            `<button type="button" class="pitch-btn${p.val === rootVal ? ' selected' : ''}" data-val="${p.val}">${p.label}</button>`
        ).join('');
        pad.querySelectorAll('.pitch-btn').forEach(b => {
            b.addEventListener('click', () => {
                rootVal = b.dataset.val;
                pTxt.value = '';
                syncPad();
            });
        });
    }
    syncPad();

    async function run() {
        try {
            const payload = {
                target: tSel.value || null,
                top: parseInt(topSel.value, 10),
                all_qualities: allChk.checked,
                include_svg: true
            };
            if (pTxt.value.trim()) {
                payload.pitches = pTxt.value.trim();
            } else {
                payload.root = rootVal;
                payload.quality = qSel.value;
            }
            const data = await postJson('/api/subs', payload);
            let html = `<div class="summary-row">
                <span class="summary-item"><strong>input:</strong> ${esc(data.original.symbol)} (${esc(data.original.spelling)})</span>
            </div>`;
            if (data.ii_v_pair) {
                html += `<div class="summary-row">
                    <span class="summary-item"><strong>related ii-V:</strong> ${esc(data.ii_v_pair.original_ii_v)} &rArr; ${esc(data.ii_v_pair.tritone_ii_v)}</span>
                </div>`;
            }
            const rows = data.candidates.map(c => [
                c.label, c.spelling, String(c.common_tones), (c.notes || []).join('; ')
            ]);
            html += renderTable(['candidate', 'pitches', 'common', 'notes'], rows, new Set([2]), new Set([3]));
            showResult(html, data, data.svg);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const presets = [
            { root: 'g', q: '7', target: 'c', all: false },
            { root: 'ab', q: 'maj7', target: '', all: true },
            { root: 'd', q: '7', target: 'g', all: false },
            { root: 'f#', q: '7#11', target: 'b', all: false },
            { root: 'b', q: 'm7b5', target: 'e', all: false },
            { root: 'c', q: 'dim7', target: 'db', all: true }
        ];
        const pick = nextPick(presets);
        rootVal = pick.root;
        qSel.value = pick.q;
        tSel.value = pick.target;
        allChk.checked = pick.all;
        pTxt.value = '';
        syncPad();
        run();
    };
}

function renderGenerateTool() {
    workspace.innerHTML = `
        <div class="head-block">
            <h2>generate song</h2>
            <p>expand a chord vamp into contrasting song sections.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label for="gen-preset">starter vamp</label>
                <select id="gen-preset">
                    ${VAMP_PRESETS.map((p, i) => `<option value="${i}">${esc(p.label)}</option>`).join('')}
                </select>
            </div>
            <div class="field">
                <label for="gen-vamp">vamp chords (separated by |)</label>
                <input type="text" id="gen-vamp" value="${esc(VAMP_PRESETS[0].val)}">
            </div>
            <div class="row">
                <div class="field">
                    <label for="gen-form">song form</label>
                    <select id="gen-form">
                        <option value="ABACA" selected>ABACA</option>
                        <option value="ABAB">ABAB</option>
                        <option value="AABA">AABA</option>
                        <option value="ABA">ABA</option>
                        <option value="ABACABA">ABACABA</option>
                    </select>
                </div>
                <div class="field">
                    <label for="gen-voicing">voicing</label>
                    <select id="gen-voicing">
                        <option value="smooth" selected>smooth voice leading</option>
                        <option value="drop2">drop 2</option>
                        <option value="drop3">drop 3</option>
                        <option value="closed">closed</option>
                        <option value="">none</option>
                    </select>
                </div>
                <div class="field">
                    <label for="gen-seed">seed (optional)</label>
                    <input type="number" id="gen-seed" placeholder="random">
                </div>
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">generate song</button>
            </div>
        </div>
    `;
    const presetSel = document.getElementById('gen-preset');
    const vampInp = document.getElementById('gen-vamp');
    const formSel = document.getElementById('gen-form');
    const voicingSel = document.getElementById('gen-voicing');
    const seedInp = document.getElementById('gen-seed');

    presetSel.addEventListener('change', () => {
        vampInp.value = VAMP_PRESETS[parseInt(presetSel.value, 10)].val;
    });

    async function run() {
        try {
            const seedVal = seedInp.value.trim() ? parseInt(seedInp.value, 10) : null;
            const data = await postJson('/api/generate', {
                vamp: vampInp.value,
                form: formSel.value,
                voicing: voicingSel.value || null,
                seed: seedVal,
                include_svg: true
            });
            let html = `<div class="summary-row">
                <span class="summary-item"><strong>form:</strong> ${esc(data.form)}</span>
                ${data.seed != null ? `<span class="summary-item"><strong>seed:</strong> ${esc(data.seed)}</span>` : ''}
            </div>`;
            for (const sec of data.sections) {
                const hasVoicing = sec.bars.some(b => b.voicing_name);
                const headers = hasVoicing ? ['bar', 'chord', 'pitches', 'voicing'] : ['bar', 'chord', 'pitches'];
                const rows = sec.bars.map(b => hasVoicing
                    ? [String(b.bar), b.symbol, b.spelling, b.voicing_name || '']
                    : [String(b.bar), b.symbol, b.spelling]
                );
                html += `<div class="subhead">section ${esc(sec.section)} (${esc(sec.rules.join(', '))})</div>`;
                html += renderTable(headers, rows, new Set([0]));
            }
            showResult(html, data, data.svg);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const idx = surpriseIdx % VAMP_PRESETS.length;
        const forms = ['ABACA', 'AABA', 'ABAB', 'ABACABA', 'ABA'];
        const voicings = ['smooth', 'drop2', 'closed', 'drop3'];
        presetSel.value = String(idx);
        vampInp.value = VAMP_PRESETS[idx].val;
        formSel.value = forms[surpriseIdx % forms.length];
        voicingSel.value = voicings[surpriseIdx % voicings.length];
        seedInp.value = '';
        surpriseIdx += 1;
        run();
    };
}

function renderHarmonizeTool() {
    const quickNotes = ['c4', 'd4', 'e4', 'f4', 'f#4', 'g4', 'g#4', 'a4', 'bb4', 'b4', 'c5'];
    workspace.innerHTML = `
        <div class="head-block">
            <h2>harmonize</h2>
            <p>tap notes or choose a starter melody for functional harmonization.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label for="harm-preset">starter melody</label>
                <select id="harm-preset">
                    ${MELODY_PRESETS.map((p, i) => `<option value="${i}">${esc(p.label)}</option>`).join('')}
                </select>
            </div>
            <div class="field">
                <label>tap to add notes</label>
                <div class="chip-row" id="harm-chips">
                    ${quickNotes.map(n => `<button type="button" class="chip" data-note="${n}">${n}</button>`).join('')}
                    <button type="button" class="chip" id="harm-back">undo</button>
                    <button type="button" class="chip" id="harm-clear">clear</button>
                </div>
            </div>
            <div class="field">
                <label for="harm-input">melody</label>
                <input type="text" id="harm-input" value="${esc(MELODY_PRESETS[0].val)}">
            </div>
            <div class="row">
                <div class="field">
                    <label for="harm-key">key override</label>
                    <select id="harm-key">
                        <option value="">auto detect</option>
                        <option value="C major">c major</option>
                        <option value="G major">g major</option>
                        <option value="F major">f major</option>
                        <option value="D major">d major</option>
                        <option value="Bb major">bb major</option>
                        <option value="A minor">a minor</option>
                        <option value="D minor">d minor</option>
                        <option value="E minor">e minor</option>
                        <option value="D dorian">d dorian</option>
                    </select>
                </div>
            </div>
            <div class="toggles">
                <label class="toggle-label"><input type="checkbox" id="harm-sevenths"> include 7th chords</label>
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">harmonize</button>
            </div>
        </div>
    `;
    const presetSel = document.getElementById('harm-preset');
    const inp = document.getElementById('harm-input');
    const keySel = document.getElementById('harm-key');
    const sevChk = document.getElementById('harm-sevenths');

    presetSel.addEventListener('change', () => {
        const p = MELODY_PRESETS[parseInt(presetSel.value, 10)];
        inp.value = p.val;
        keySel.value = p.key;
    });
    document.querySelectorAll('#harm-chips [data-note]').forEach(b => {
        b.addEventListener('click', () => {
            inp.value = (inp.value.trim() ? inp.value.trim() + ' ' : '') + b.dataset.note;
        });
    });
    document.getElementById('harm-back').addEventListener('click', () => {
        const parts = inp.value.trim().split(/\s+/).filter(Boolean);
        parts.pop();
        inp.value = parts.join(' ');
    });
    document.getElementById('harm-clear').addEventListener('click', () => { inp.value = ''; });

    async function run() {
        try {
            const data = await postJson('/api/harmonize', {
                input: inp.value,
                format: 'text',
                sevenths: sevChk.checked,
                key: keySel.value || null
            });
            const headers = ['start', 'note', 'chord', 'roman'];
            const rows = data.events.map(e => [
                e.start.toFixed(2), e.melody_note, e.chord, e.roman
            ]);
            const html = `<div class="summary-row"><span class="summary-item"><strong>key:</strong> ${esc(data.key)}</span></div>` +
                renderTable(headers, rows, new Set([0]));
            showResult(html, data);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const idx = surpriseIdx % MELODY_PRESETS.length;
        const p = MELODY_PRESETS[idx];
        presetSel.value = String(idx);
        inp.value = p.val;
        keySel.value = p.key;
        sevChk.checked = (surpriseIdx % 2 === 1);
        surpriseIdx += 1;
        run();
    };
}

function renderNegativeTool() {
    workspace.innerHTML = `
        <div class="head-block">
            <h2>negative harmony</h2>
            <p>reflect a chord or melody across a key's tonic-dominant axis.</p>
        </div>
        <div class="controls">
            <div class="row">
                <div class="field">
                    <label for="neg-root">key root</label>
                    <select id="neg-root">${pitchOptsHtml('c', false)}</select>
                </div>
                <div class="field">
                    <label for="neg-mode">mode</label>
                    <select id="neg-mode">
                        <option value="major" selected>major</option>
                        <option value="minor">minor</option>
                    </select>
                </div>
            </div>
            <div class="field">
                <label>tap to add notes</label>
                <div class="pitch-pad" id="neg-pad"></div>
            </div>
            <div class="field">
                <label for="neg-input">pitches or melody</label>
                <input type="text" id="neg-input" value="g4 b4 d5 f5">
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">reflect</button>
                <button type="button" class="btn" id="btn-clear">clear</button>
            </div>
        </div>
    `;
    const pad = document.getElementById('neg-pad');
    const rootSel = document.getElementById('neg-root');
    const modeSel = document.getElementById('neg-mode');
    const inp = document.getElementById('neg-input');

    pad.innerHTML = PITCHES.map(p =>
        `<button type="button" class="pitch-btn" data-val="${p.val}">${p.label}</button>`
    ).join('');
    pad.querySelectorAll('.pitch-btn').forEach(b => {
        b.addEventListener('click', () => {
            inp.value = (inp.value.trim() ? inp.value.trim() + ' ' : '') + b.dataset.val + '4';
        });
    });

    async function run() {
        try {
            const data = await postJson('/api/negative', {
                input: inp.value,
                key: rootSel.value + ' ' + modeSel.value,
                include_svg: true
            });
            const html = `
                <div class="summary-row">
                    <span class="summary-item"><strong>key:</strong> ${esc(data.key)}</span>
                    <span class="summary-item"><strong>axis:</strong> ${esc(data.axis)}</span>
                </div>
                <div class="neg-compare">
                    <div class="neg-card">
                        <div class="nc-label">original</div>
                        <div class="nc-notes">${esc(data.original.tokens.join(' '))}</div>
                        ${data.original.chord ? `<div class="nc-chord">${esc(data.original.chord)}</div>` : ''}
                    </div>
                    <div class="neg-card">
                        <div class="nc-label">negative reflection</div>
                        <div class="nc-notes">${esc(data.negative.tokens.join(' '))}</div>
                        ${data.negative.chord ? `<div class="nc-chord">${esc(data.negative.chord)}</div>` : ''}
                    </div>
                </div>
            `;
            showResult(html, data, data.svg);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    document.getElementById('btn-clear').addEventListener('click', () => { inp.value = ''; });
    currentSurpriseHandler = () => {
        const presets = [
            { root: 'c', mode: 'major', input: 'g4 b4 d5 f5' },
            { root: 'c', mode: 'major', input: 'c4 e4 g4 b4' },
            { root: 'c', mode: 'major', input: 'c4 d4 e4 f4 g4 a4 b4 c5' },
            { root: 'eb', mode: 'major', input: 'bb4 d5 f5 ab5' },
            { root: 'a', mode: 'minor', input: 'e4 g#4 b4 d5' }
        ];
        const pick = nextPick(presets);
        rootSel.value = pick.root;
        modeSel.value = pick.mode;
        inp.value = pick.input;
        run();
    };
}

function renderModulateTool() {
    workspace.innerHTML = `
        <div class="head-block">
            <h2>modulate</h2>
            <p>inspect pivot chords, tritone-sub approaches, and common-tone voice leading.</p>
        </div>
        <div class="controls">
            <div class="row">
                <div class="field">
                    <label for="mod-r1">from root</label>
                    <select id="mod-r1">${pitchOptsHtml('c', false)}</select>
                </div>
                <div class="field">
                    <label for="mod-m1">from scale</label>
                    <select id="mod-m1">${optsHtml(MODES, 'major')}</select>
                </div>
                <div class="field">
                    <label for="mod-r2">to root</label>
                    <select id="mod-r2">${pitchOptsHtml('ab', false)}</select>
                </div>
                <div class="field">
                    <label for="mod-m2">to scale</label>
                    <select id="mod-m2">${optsHtml(MODES, 'minor')}</select>
                </div>
            </div>
            <div class="toggles">
                <label class="toggle-label"><input type="checkbox" id="mod-hm"> harmonic minor (#7)</label>
                <label class="toggle-label"><input type="checkbox" id="mod-pic"> picardy third (#3)</label>
                <label class="toggle-label"><input type="checkbox" id="mod-all24"> rank all 24 keys</label>
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">analyze modulation</button>
            </div>
        </div>
    `;
    const r1 = document.getElementById('mod-r1');
    const m1 = document.getElementById('mod-m1');
    const r2 = document.getElementById('mod-r2');
    const m2 = document.getElementById('mod-m2');
    const hm = document.getElementById('mod-hm');
    const pic = document.getElementById('mod-pic');
    const all24 = document.getElementById('mod-all24');

    async function run() {
        try {
            const data = await postJson('/api/modulate', {
                from_key: r1.value + ' ' + m1.value,
                to_key: r2.value + ' ' + m2.value,
                harmonic_minor: hm.checked,
                picardy: pic.checked,
                all_24: all24.checked
            });
            const plrLabel = data.plr ? `; ${data.plr.label}` : '';
            const cleanSmoothness = plrLabel && data.smoothness.endsWith(plrLabel)
                ? data.smoothness.slice(0, -plrLabel.length)
                : data.smoothness;
            let html = `<div class="summary-row">
                <span class="summary-item"><strong>${esc(data.start_key)} &rarr; ${esc(data.end_key)}</strong></span>
                <span class="summary-item">smoothness: ${data.smoothness_score.toFixed(2)}</span>
                <span class="summary-item">common tones: ${data.common_tone_count}</span>
                ${data.plr ? `<span class="summary-item">PLR: ${esc(data.plr.label)}</span>` : ''}
            </div>
            <p style="margin:0 0 12px;color:var(--muted);font-size:14px;">${esc(cleanSmoothness)}</p>
            <div class="summary-row">
                <span class="summary-item"><strong>V7:</strong> ${esc(data.target_v7.name)} (${esc(data.target_v7.spelling)})</span>
                <span class="summary-item"><strong>tritone sub bII7:</strong> ${esc(data.tritone_sub_v7.name)} (${esc(data.tritone_sub_v7.spelling)})</span>
                ${data.dim7_pivot ? `<span class="summary-item"><strong>vii&deg;7 pivot:</strong> ${esc(data.dim7_pivot.start_name)} == ${esc(data.dim7_pivot.end_name)}</span>` : ''}
            </div>`;

            if (data.pivots && data.pivots.length) {
                html += '<div class="subhead">pivot chords</div>' +
                    renderTable(['chord', 'in start key', 'in target key'], data.pivots.map(p => [p.name, p.roman_start, p.roman_end]));
            }
            const cts = (data.common_tones || []).map(c => [
                c.pitch, `^${c.degree_start} -> ^${c.degree_end}`, c.func_start, c.func_end, c.shift
            ]).concat((data.extra_common_tones || []).map(c => [
                `${c.pitch} (${c.source})`, `^${c.degree_start} -> ^${c.degree_end}`, c.func_start, c.func_end, c.shift
            ]));
            if (cts.length) {
                html += '<div class="subhead">common-tone functional voice leading</div>' +
                    renderTable(['pitch', 'degree', 'start function', 'target function', 'shift'], cts);
            }
            if (data.all_24_ranking) {
                html += '<div class="subhead">all 24 targets (least to most smooth)</div>' +
                    renderTable(
                        ['rank', 'target', 'common', 'preserved', 'PLR', 'score'],
                        data.all_24_ranking.map((row, idx) => [
                            String(idx + 1), row.target, String(row.common_tones),
                            String(row.primary_preserved), row.plr_word, row.smoothness_score.toFixed(2)
                        ]),
                        new Set([0, 2, 3, 5])
                    );
            }
            showResult(html, data);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const presets = [
            { r1: 'c', m1: 'major', r2: 'ab', m2: 'minor', hm: false, pic: false },
            { r1: 'bb', m1: 'minor', r2: 'g', m2: 'major', hm: true, pic: false },
            { r1: 'c', m1: 'major', r2: 'a', m2: 'minor', hm: false, pic: false },
            { r1: 'g', m1: 'minor', r2: 'e', m2: 'major', hm: true, pic: true },
            { r1: 'eb', m1: 'major', r2: 'b', m2: 'major', hm: false, pic: false }
        ];
        const pick = nextPick(presets);
        r1.value = pick.r1; m1.value = pick.m1;
        r2.value = pick.r2; m2.value = pick.m2;
        hm.checked = pick.hm; pic.checked = pick.pic;
        run();
    };
}

function renderGridTool() {
    workspace.innerHTML = `
        <div class="head-block">
            <h2>section grid</h2>
            <p>build a balanced recursive song structure with bar counts and timestamps.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label for="grid-preset">preset</label>
                <select id="grid-preset">
                    ${GRID_PRESETS.map((p, i) => `<option value="${i}">${esc(p.label)}</option>`).join('')}
                </select>
            </div>
            <div class="row">
                <div class="field">
                    <label for="grid-len">length (sec)</label>
                    <input type="number" id="grid-len" value="240" min="10" max="36000">
                </div>
                <div class="field">
                    <label for="grid-tempo">tempo (bpm)</label>
                    <input type="number" id="grid-tempo" value="80" min="20" max="400">
                </div>
                <div class="field">
                    <label for="grid-meter">meter</label>
                    <select id="grid-meter">
                        <option value="4/4" selected>4/4</option>
                        <option value="3/4">3/4</option>
                        <option value="5/4">5/4</option>
                        <option value="6/8">6/8</option>
                        <option value="7/8">7/8</option>
                        <option value="2/4">2/4</option>
                    </select>
                </div>
                <div class="field">
                    <label for="grid-ost">ostinato bars</label>
                    <select id="grid-ost">
                        <option value="2">2 bars</option>
                        <option value="4" selected>4 bars</option>
                        <option value="8">8 bars</option>
                        <option value="16">16 bars</option>
                    </select>
                </div>
            </div>
            <div class="row">
                <div class="field">
                    <label for="grid-top">top form</label>
                    <input type="text" id="grid-top" value="ABACABA">
                </div>
                <div class="field">
                    <label for="grid-sub">sub-sections</label>
                    <input type="text" id="grid-sub" value="A=aaba,B=aabc,C=aabc">
                </div>
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">build grid</button>
            </div>
        </div>
    `;
    const presetSel = document.getElementById('grid-preset');
    const lenInp = document.getElementById('grid-len');
    const tempoInp = document.getElementById('grid-tempo');
    const meterSel = document.getElementById('grid-meter');
    const ostSel = document.getElementById('grid-ost');
    const topInp = document.getElementById('grid-top');
    const subInp = document.getElementById('grid-sub');

    function applyPreset(p) {
        lenInp.value = String(p.length_sec);
        tempoInp.value = String(p.tempo);
        meterSel.value = p.meter;
        ostSel.value = String(p.ostinato_bars);
        topInp.value = p.top;
        subInp.value = p.sub;
    }
    presetSel.addEventListener('change', () => applyPreset(GRID_PRESETS[parseInt(presetSel.value, 10)]));

    async function run() {
        try {
            const data = await postJson('/api/grid', {
                length_sec: parseFloat(lenInp.value),
                tempo: parseFloat(tempoInp.value),
                meter: meterSel.value,
                ostinato_bars: parseInt(ostSel.value, 10),
                top: topInp.value,
                sub: subInp.value
            });
            const strip = '<div class="grid-strip">' + data.top_sections.map(s =>
                `<div class="grid-block" style="flex:${Math.max(1, s.bar_count)}">
                    <div class="gb-label">${esc(s.label)}</div>
                    <div class="gb-meta">${s.bar_count}b</div>
                    <div class="gb-meta">${esc(s.start_time)}</div>
                </div>`
            ).join('') + '</div>';
            const html = `
                <div class="summary-row">
                    <span class="summary-item"><strong>actual:</strong> ${data.actual_bars} bars (${esc(data.actual_duration)})</span>
                    <span class="summary-item"><strong>target:</strong> ${data.target_bars} bars (${esc(data.target_duration)})</span>
                    <span class="summary-item"><strong>delta:</strong> ${data.delta_bars >= 0 ? '+' : ''}${data.delta_bars} bars</span>
                </div>
                ${strip}
                <div class="subhead">recursive tree</div>
                <pre class="tree-box">${esc(data.tree_lines.join('\n'))}</pre>
                <div class="subhead">leaf breakdown</div>
                ${renderTable(
                    ['leaf path', 'bars', 'time'],
                    data.leaves.map(l => [l.path, `${l.start_bar} to ${l.end_bar}`, `${l.start_time} to ${l.end_time}`])
                )}
            `;
            showResult(html, data);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const idx = surpriseIdx % GRID_PRESETS.length;
        presetSel.value = String(idx);
        applyPreset(GRID_PRESETS[idx]);
        surpriseIdx += 1;
        run();
    };
}

function renderParseTool() {
    const samples = {
        text: 'c4q d4e e4e | f4q. g4e a4h',
        lilypond: "\\relative c' { \\key d \\major \\time 4/4 d4 e fis g | <a cis e>2 d2 }",
        musicxml: '<score-partwise><part id="P1"><measure><attributes><divisions>1</divisions></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note><note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration></note><note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration></note></measure></part></score-partwise>'
    };
    workspace.innerHTML = `
        <div class="head-block">
            <h2>parse melody</h2>
            <p>read normalized notes, timing, and likely keys from text, lilypond, or musicxml.</p>
        </div>
        <div class="controls">
            <div class="field">
                <label for="parse-fmt">format</label>
                <select id="parse-fmt">
                    <option value="text" selected>plain text</option>
                    <option value="lilypond">lilypond</option>
                    <option value="musicxml">musicxml</option>
                </select>
            </div>
            <div class="field">
                <label for="parse-input">melody input</label>
                <textarea id="parse-input">${esc(samples.text)}</textarea>
            </div>
            <div class="actions">
                <button type="button" class="btn btn-primary" id="btn-run">parse</button>
            </div>
        </div>
    `;
    const fmtSel = document.getElementById('parse-fmt');
    const inp = document.getElementById('parse-input');

    fmtSel.addEventListener('change', () => { inp.value = samples[fmtSel.value] || ''; });

    async function run() {
        try {
            const data = await postJson('/api/parse', { input: inp.value, format: fmtSel.value });
            const topKey = data.key_candidates && data.key_candidates[0] ? data.key_candidates[0].name : null;
            let html = `<div class="summary-row">
                <span class="summary-item"><strong>notes:</strong> ${data.note_count}</span>
                <span class="summary-item"><strong>duration:</strong> ${data.total_duration.toFixed(2)} q</span>
                ${topKey ? `<span class="summary-item"><strong>likely key:</strong> ${esc(topKey)}</span>` : ''}
            </div>`;
            html += renderTable(
                ['#', 'pitch', 'octave', 'start (q)', 'duration', 'pc'],
                data.notes.map((n, i) => [
                    String(i), n.name, n.octave == null ? '-' : String(n.octave),
                    n.start.toFixed(3), n.duration.toFixed(3), String(n.pc)
                ]),
                new Set([0, 2, 3, 4, 5])
            );
            showResult(html, data);
        } catch (e) { showError(e.message); }
    }

    document.getElementById('btn-run').addEventListener('click', run);
    currentSurpriseHandler = () => {
        const fmts = ['text', 'lilypond', 'musicxml'];
        const f = nextPick(fmts);
        fmtSel.value = f;
        inp.value = samples[f];
        run();
    };
}

// =========================================================================
// Wire up home tool buttons & deep links
// =========================================================================
toolGrid.querySelectorAll('.home-btn').forEach(btn => {
    btn.addEventListener('click', () => openTool(btn.dataset.tool, true));
});

const initialHash = (window.location.hash || '').replace(/^#/, '');
if (['subs', 'key', 'generate', 'harmonize', 'negative', 'modulate', 'grid', 'parse'].includes(initialHash)) {
    openTool(initialHash, false);
} else {
    showHome(false);
}
</script>
</body>
</html>
"""
