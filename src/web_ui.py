"""
web_ui.py - Minimal terminal web interface for sandwich.
"""

WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sandwich</title>
<style>
* { box-sizing: border-box; }
html, body {
    margin: 0;
    padding: 0;
    height: 100%;
    background: #0c0c0c;
    color: #e4e4e4;
    font-family: ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    font-size: 14px;
    line-height: 1.45;
}
body {
    display: flex;
    flex-direction: column;
}
.bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 16px;
    border-bottom: 1px solid #242424;
    background: #111;
    color: #888;
    font-size: 12px;
    flex: 0 0 auto;
}
.bar a, .bar button {
    color: #bdbdbd;
    text-decoration: none;
    background: none;
    border: none;
    padding: 0;
    margin-left: 16px;
    font: inherit;
    cursor: pointer;
}
.bar a:hover, .bar button:hover {
    color: #fff;
    text-decoration: underline;
}
#term {
    flex: 1 1 auto;
    overflow-y: auto;
    padding: 16px;
    cursor: text;
}
.entry {
    margin: 0 0 12px 0;
    white-space: pre-wrap;
    word-break: break-word;
}
.cmd-echo { color: #9a9a9a; }
.stdout { color: #e4e4e4; }
.stderr { color: #f28b82; }
.muted { color: #7a7a7a; }
.prompt-form {
    display: flex;
    align-items: center;
    width: 100%;
    margin: 0;
}
.prompt-prefix {
    color: #7ee787;
    white-space: pre;
    flex: 0 0 auto;
    user-select: none;
}
#cmd-input {
    flex: 1 1 auto;
    background: transparent;
    border: none;
    outline: none;
    color: #fff;
    font: inherit;
    padding: 0;
    margin: 0;
    caret-color: #7ee787;
}
</style>
</head>
<body>
<div class="bar">
    <span>sandwich</span>
    <span>
        <button type="button" onclick="printHowto()">howto</button>
        <a href="/download/sandwich-cli.zip">download sandwich</a>
        <a href="https://github.com/jordan-lenchitz/sandwich" target="_blank" rel="noopener">source code (github)</a>
    </span>
</div>
<div id="term" onclick="focusInput(event)">
    <div id="log">
        <div class="entry muted">sandwich
commands: {{ subcommands|join(', ') }}
type "howto" for examples, "clear" to clear, or a command below</div>
        {% if command %}
        <div class="entry cmd-echo">$ sandwich.py {{ command }}</div>
        {% endif %}
        {% if stderr %}
        <div class="entry stderr">{{ stderr }}</div>
        {% endif %}
        {% if stdout %}
        <div class="entry stdout">{{ stdout }}</div>
        {% endif %}
    </div>
    <form id="prompt-form" class="prompt-form" method="post" action="/run">
        <span class="prompt-prefix">$ sandwich.py </span>
        <input id="cmd-input" name="command" type="text" value="" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" autofocus>
    </form>
</div>
<script>
const HOWTO_TEXT = {{ howto_text|tojson }};
const term = document.getElementById('term');
const logEl = document.getElementById('log');
const form = document.getElementById('prompt-form');
const input = document.getElementById('cmd-input');
const history = [];
let histIdx = 0;

function focusInput(e) {
    if (window.getSelection && window.getSelection().toString()) return;
    input.focus();
}

function appendLine(text, cls) {
    const div = document.createElement('div');
    div.className = 'entry ' + cls;
    div.textContent = text;
    logEl.appendChild(div);
    term.scrollTop = term.scrollHeight;
}

function printHowto() {
    appendLine('$ cat docs/howto.md', 'cmd-echo');
    appendLine(HOWTO_TEXT, 'stdout');
    input.focus();
}

async function runCmd(raw) {
    const trimmed = raw.trim();
    if (!trimmed) return;
    history.push(trimmed);
    histIdx = history.length;

    if (trimmed === 'clear' || trimmed === 'cls') {
        logEl.innerHTML = '';
        return;
    }
    if (trimmed === 'howto' || trimmed === 'help') {
        printHowto();
        return;
    }
    if (trimmed === 'download') {
        appendLine('$ download sandwich-cli.zip', 'cmd-echo');
        window.location.href = '/download/sandwich-cli.zip';
        return;
    }

    const cleaned = trimmed.replace(/^python(?:3(?:\.\d+)?)?\s+(?:src\/)?sandwich\.py\s+/, '');
    appendLine('$ sandwich.py ' + cleaned, 'cmd-echo');

    try {
        const resp = await fetch('/api/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ command: cleaned })
        });
        const data = await resp.json();
        if (data.stderr) appendLine(data.stderr.replace(/\n$/, ''), 'stderr');
        if (data.stdout) appendLine(data.stdout.replace(/\n$/, ''), 'stdout');
        const url = new URL(window.location.href);
        url.pathname = '/';
        url.searchParams.set('cmd', cleaned);
        window.history.replaceState({}, '', url);
    } catch (err) {
        appendLine('error: ' + err.message, 'stderr');
    }
}

form.addEventListener('submit', e => {
    e.preventDefault();
    const val = input.value;
    input.value = '';
    runCmd(val);
});

input.addEventListener('keydown', e => {
    if (e.key === 'ArrowUp') {
        if (histIdx > 0) {
            histIdx -= 1;
            input.value = history[histIdx];
        }
        e.preventDefault();
    } else if (e.key === 'ArrowDown') {
        if (histIdx < history.length - 1) {
            histIdx += 1;
            input.value = history[histIdx];
        } else {
            histIdx = history.length;
            input.value = '';
        }
        e.preventDefault();
    } else if (e.ctrlKey && e.key.toLowerCase() === 'l') {
        e.preventDefault();
        logEl.innerHTML = '';
    }
});

term.scrollTop = term.scrollHeight;
input.focus();
</script>
</body>
</html>
"""
