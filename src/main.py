"""
main.py - FastAPI web service for the sandwich music theory workbench.

- Zero audio APIs.
- Structured JSON endpoints for every music-theory engine module.
- Full CLI parity via /api/run, ?cmd= URLs, and docs/howto.md.
- Standalone pure-Python stdlib CLI ZIP bundle at /download/sandwich-cli.zip.
"""

import html
import io
import os
import re
import sys
import zipfile
from typing import Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from jinja2 import BaseLoader, Environment
from pydantic import BaseModel, Field

import melody_parser
import section_grid
import tritone_subs
from core import (
    KAPUSTIN_OP82_KEYS,
    KAPUSTIN_OP82_PICARDY_INDICES,
    RHYTHMS,
    SCALES,
    SHOSTAKOVICH_OP87_KEYS,
    analyze_key_sequence,
    detect_enharmonic_preference,
    detect_key,
    generate_voicing,
    harmonize,
    identify_chord,
    key_prefers_sharps,
    name_pitch,
    name_pitch_set,
    name_pitch_with_octave,
    name_voicing,
    negative_transform,
    negative_transform_midi,
    optimize_voice_leading,
    parse_key_string,
    parse_pitch_class,
    parse_vamp,
    rank_all_modulations,
    suggest_modulation,
)
from generator import generate_song
from sandwich import ALLOWED_SUBCOMMANDS, MAX_COMMAND_LENGTH, execute_command
from web_ui import WORKBENCH_HTML

app = FastAPI(
    title="sandwich — Music Theory Workbench",
    description="Pure-Python music theory toolkit for functional voice-leading, tritone substitutions, negative harmony, and recursive form.",
    version="3.0.0",
)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'"
    ),
}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    for header, value in SECURITY_HEADERS.items():
        response.headers.setdefault(header, value)
    return response


jinja_env = Environment(loader=BaseLoader(), autoescape=True)
_INDEX_TEMPLATE = jinja_env.from_string(WORKBENCH_HTML)

_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC_RE = re.compile(r"\*([^*]+)\*")


def _format_inline_md(text: str) -> str:
    """Escape HTML and render basic inline Markdown (**bold**, *italic*, `code`)."""
    escaped = html.escape(text)
    escaped = _CODE_RE.sub(r"<code>\1</code>", escaped)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC_RE.sub(r"<em>\1</em>", escaped)
    return escaped


def render_markdown_to_html(md_text: str) -> str:
    """Lightweight pure-Python Markdown renderer (preserved for API compatibility)."""
    if not md_text:
        return ""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("|") and stripped.endswith("|") and i + 1 < n:
            next_stripped = lines[i + 1].strip()
            if next_stripped.startswith("|") and "---" in next_stripped:
                headers = [c.strip() for c in stripped.strip("|").split("|")]
                out.append('<div class="table-wrap"><table class="data"><thead><tr>')
                for h in headers:
                    out.append(f"<th>{_format_inline_md(h)}</th>")
                out.append("</tr></thead><tbody>")
                i += 2
                while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                    cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    out.append("<tr>")
                    for c in cells:
                        out.append(f"<td>{_format_inline_md(c)}</td>")
                    out.append("</tr>")
                    i += 1
                out.append("</tbody></table></div>")
                continue
        if stripped.startswith("## "):
            out.append(f"<h3>{_format_inline_md(stripped[3:])}</h3>")
            i += 1
            continue
        if stripped.startswith("# "):
            out.append(f"<h2>{_format_inline_md(stripped[2:])}</h2>")
            i += 1
            continue
        if stripped.startswith("- "):
            out.append("<ul>")
            while i < n and lines[i].strip().startswith("- "):
                out.append(f"<li>{_format_inline_md(lines[i].strip()[2:])}</li>")
                i += 1
            out.append("</ul>")
            continue
        out.append(f"<p>{_format_inline_md(stripped)}</p>")
        i += 1
    return "\n".join(out)


def load_howto_text() -> str:
    """Read docs/howto.md directly as plain text for the web terminal and /api/howto."""
    repo_root = os.path.dirname(_THIS_DIR)
    howto_path = os.path.join(repo_root, "docs", "howto.md")
    if not os.path.isfile(howto_path):
        return "docs/howto.md not found."
    with open(howto_path, "r", encoding="utf-8") as f:
        return f.read().strip()


def _render_page(command: str = "", stdout: str = "", stderr: str = "") -> str:
    return _INDEX_TEMPLATE.render(
        command=command,
        stdout=stdout,
        stderr=stderr,
        howto_text=load_howto_text(),
        subcommands=ALLOWED_SUBCOMMANDS,
    )


# =============================================================================
# Request Models
# =============================================================================

class CommandRequest(BaseModel):
    command: str = Field(..., max_length=MAX_COMMAND_LENGTH)


class ModulateRequest(BaseModel):
    from_key: str = Field(..., max_length=64)
    to_key: str = Field(..., max_length=64)
    picardy: bool = False
    harmonic_minor: bool = False
    all_24: bool = False


class CycleRequest(BaseModel):
    preset: Optional[str] = Field(default=None, max_length=32)
    keys: Optional[str] = Field(default=None, max_length=1500)
    picardy_at: Optional[str] = Field(default="", max_length=128)
    group_size: int = Field(default=4, ge=2, le=12)


class SubsRequest(BaseModel):
    pitches: Optional[str] = Field(default=None, max_length=256)
    root: Optional[str] = Field(default=None, max_length=16)
    quality: Optional[str] = Field(default=None, max_length=32)
    target: Optional[str] = Field(default=None, max_length=16)
    top: int = Field(default=10, ge=1, le=50)
    all_qualities: bool = False


class HarmonizeRequest(BaseModel):
    input: str = Field(..., max_length=4000)
    format: Optional[str] = Field(default="text", max_length=16)
    voicing: Optional[str] = Field(default="smooth", max_length=16)
    rhythm: str = Field(default="auto", max_length=16)
    sevenths: bool = False
    key: Optional[str] = Field(default=None, max_length=64)


class NegativeRequest(BaseModel):
    input: str = Field(..., max_length=2000)
    key: str = Field(..., max_length=64)


class GridRequest(BaseModel):
    length_sec: float
    tempo: float
    meter: str = Field(..., max_length=16)
    ostinato_bars: int = Field(default=4, ge=1, le=256)
    top: str = Field(..., max_length=64)
    sub: str = Field(default="", max_length=512)
    subsub: str = Field(default="", max_length=512)
    sub3: str = Field(default="", max_length=512)


class GenerateRequest(BaseModel):
    vamp: str = Field(..., max_length=1000)
    form: str = Field(default="ABACA", max_length=64)
    voicing: Optional[str] = Field(default=None, max_length=16)
    rhythm: Optional[str] = Field(default=None, max_length=32)
    seed: Optional[int] = None


class ParseRequest(BaseModel):
    input: str = Field(..., max_length=10000)
    format: Optional[str] = Field(default="text", max_length=16)


class KeyRequest(BaseModel):
    pitches: str = Field(..., max_length=2000)


# =============================================================================
# Web & Health Routes
# =============================================================================

@app.get("/healthz")
async def healthz():
    return {"status": "ok", "service": "sandwich-app", "version": "3.0.0"}


@app.get("/api/howto")
async def api_howto():
    return {"howto": load_howto_text()}


@app.get("/", response_class=HTMLResponse)
async def get_index(cmd: Optional[str] = Query(default=None)):
    if cmd:
        _, stdout, stderr = execute_command(cmd, allow_files=False)
        return _render_page(command=cmd, stdout=stdout, stderr=stderr)
    return _render_page()


@app.post("/run", response_class=HTMLResponse)
async def run_command_form(command: str = Form(default="")):
    if not command.strip():
        return _render_page(command="", stdout="", stderr="Error: Please enter a command.")
    _, stdout, stderr = execute_command(command, allow_files=False)
    return _render_page(command=command, stdout=stdout, stderr=stderr)


@app.post("/api/run", response_class=JSONResponse)
async def run_command_api(req: CommandRequest):
    code, stdout, stderr = execute_command(req.command, allow_files=False)
    combined = stdout
    if stderr:
        combined = f"{stdout}\n{stderr}".strip() if stdout else stderr.strip()
    return JSONResponse(
        status_code=200 if code == 0 else 400,
        content={
            "exit_code": code,
            "command": req.command,
            "stdout": stdout,
            "stderr": stderr,
            "rendered_html": render_markdown_to_html(stdout),
            "output": combined,
        },
    )


@app.get("/download/sandwich-cli.zip")
async def download_cli_bundle():
    """
    Build a lightweight in-memory ZIP archive containing the standalone zero-dependency
    CLI toolkit so anyone on Windows, macOS, or Linux can unzip and run:
        python3 sandwich.py <command>
    """
    repo_root = os.path.dirname(_THIS_DIR)
    cli_files = [
        ("sandwich/sandwich.py", os.path.join(repo_root, "sandwich.py")),
        ("sandwich/readme.md", os.path.join(repo_root, "readme.md")),
        ("sandwich/docs/howto.md", os.path.join(repo_root, "docs", "howto.md")),
        ("sandwich/LICENSE", os.path.join(repo_root, "LICENSE")),
        ("sandwich/src/core.py", os.path.join(_THIS_DIR, "core.py")),
        ("sandwich/src/tritone_subs.py", os.path.join(_THIS_DIR, "tritone_subs.py")),
        ("sandwich/src/generator.py", os.path.join(_THIS_DIR, "generator.py")),
        ("sandwich/src/melody_parser.py", os.path.join(_THIS_DIR, "melody_parser.py")),
        ("sandwich/src/section_grid.py", os.path.join(_THIS_DIR, "section_grid.py")),
        ("sandwich/src/sandwich.py", os.path.join(_THIS_DIR, "sandwich.py")),
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, full_path in cli_files:
            if os.path.isfile(full_path):
                zf.write(full_path, arcname=arcname)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="sandwich-cli.zip"'},
    )


# =============================================================================
# Structured Domain API Endpoints
# =============================================================================

@app.post("/api/modulate")
async def api_modulate(req: ModulateRequest):
    try:
        k1 = parse_key_string(req.from_key)
        k2 = parse_key_string(req.to_key)
        res = suggest_modulation(
            k1,
            k2,
            picardy_third=req.picardy,
            include_harmonic_minor=req.harmonic_minor,
        )
        start_pcs = sorted((k1["root"] + iv) % 12 for iv in SCALES[k1["scale"]])
        end_pcs = sorted((k2["root"] + iv) % 12 for iv in SCALES[k2["scale"]])
        payload = {
            **res,
            "start_root": k1["root"],
            "start_scale": k1["scale"],
            "end_root": k2["root"],
            "end_scale": k2["scale"],
            "start_pcs": start_pcs,
            "end_pcs": end_pcs,
            "target_v7": {**res["target_v7"], "pcs": sorted(res["target_v7"]["pcs"])},
            "tritone_sub_v7": {**res["tritone_sub_v7"], "pcs": sorted(res["tritone_sub_v7"]["pcs"])},
            "dim7_pivot": (
                {**res["dim7_pivot"], "pcs": sorted(res["dim7_pivot"]["pcs"])}
                if res.get("dim7_pivot")
                else None
            ),
        }
        if req.all_24:
            payload["all_24_ranking"] = rank_all_modulations(k1)
        return payload
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cycle")
async def api_cycle(req: CycleRequest):
    try:
        picardy_indices: set[int] = set()
        if req.preset == "kapustin":
            key_list = list(KAPUSTIN_OP82_KEYS)
            picardy_indices = set(KAPUSTIN_OP82_PICARDY_INDICES)
            title = "Kapustin Op. 82 (24 Preludes & Fugues)"
        elif req.preset == "shostakovich":
            key_list = list(SHOSTAKOVICH_OP87_KEYS)
            title = "Shostakovich Op. 87 (24 Preludes & Fugues)"
        elif req.keys:
            key_list = [k.strip() for k in req.keys.split(",") if k.strip()]
            title = f"Custom Sequence ({len(key_list)} keys)"
        else:
            key_list = list(KAPUSTIN_OP82_KEYS)
            picardy_indices = set(KAPUSTIN_OP82_PICARDY_INDICES)
            title = "Kapustin Op. 82 (24 Preludes & Fugues)"

        if req.picardy_at and req.picardy_at.strip():
            picardy_indices = set()
            for tok in req.picardy_at.split(","):
                tok = tok.strip()
                if tok:
                    idx1 = int(tok)
                    if idx1 < 1 or idx1 >= len(key_list):
                        raise ValueError(f"Picardy index out of range: {idx1}")
                    picardy_indices.add(idx1 - 1)

        data = analyze_key_sequence(key_list, picardy_indices=picardy_indices, group_size=req.group_size)
        for tr in data["transitions"]:
            if tr.get("dim7_pivot"):
                tr["dim7_pivot"] = {**tr["dim7_pivot"], "pcs": sorted(tr["dim7_pivot"]["pcs"])}
        return {"title": title, **data}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/subs")
async def api_subs(req: SubsRequest):
    try:
        target_root = parse_pitch_class(req.target) if req.target else None
        if req.root and req.quality:
            r = parse_pitch_class(req.root)
            pcs = set(tritone_subs.chord_pitches(r, req.quality))
            prefer_sharps = "#" in req.root or "x" in req.root.lower()
            analysis = tritone_subs.analyze_tritone_subs(
                pcs,
                orig_root=r,
                all_qualities=req.all_qualities,
                target_root=target_root,
                prefer_sharps=prefer_sharps,
                top_n=req.top,
            )
        elif req.pitches:
            toks = [t for t in req.pitches.replace(",", " ").split() if t.strip()]
            pcs = set(tritone_subs.parse_pitches(req.pitches))
            pref = detect_enharmonic_preference(toks)
            analysis = tritone_subs.analyze_tritone_subs(
                pcs,
                all_qualities=req.all_qualities,
                target_root=target_root,
                prefer_sharps=bool(pref) if pref is not None else False,
                top_n=req.top,
            )
        else:
            raise ValueError("Provide either pitches or root + quality")

        return {
            **analysis,
            "candidates": [{k: v for k, v in c.items() if k != "pcs"} for c in analysis["candidates"]],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/harmonize")
async def api_harmonize(req: HarmonizeRequest):
    try:
        if req.voicing not in (None, "", "closed", "drop2", "drop3", "smooth"):
            raise ValueError(f"Invalid voicing style: {req.voicing!r}")
        if req.rhythm not in ("auto", "note", "beat", "half", "bar"):
            raise ValueError(f"Invalid harmonic rhythm: {req.rhythm!r}")
        fmt = req.format if req.format in ("text", "lilypond", "musicxml") else "text"
        notes = melody_parser.load_melody(req.input, fmt=fmt, allow_files=False)
        if not notes:
            raise ValueError("No notes found in melody input")
        voicing = req.voicing or None
        events = harmonize(
            notes,
            voicing_style=voicing,
            harmonic_rhythm=req.rhythm,
            include_sevenths=req.sevenths,
            key=req.key or None,
        )
        return {
            "key": events[0]["key"] if events else "unknown",
            "harmonic_rhythm": req.rhythm,
            "voicing": voicing,
            "events": [{**e, "pcs": sorted(e["pcs"])} for e in events],
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/negative")
async def api_negative(req: NegativeRequest):
    try:
        key_info = parse_key_string(req.key)
        root = key_info["root"]
        prefer_sharps = key_prefers_sharps(root, key_info["scale"], key_info.get("root_name"))
        notes = melody_parser.parse_text(req.input)
        if not notes:
            raise ValueError("No pitches found in input")
        pcs = [n["pc"] for n in notes]
        neg_pcs = negative_transform(pcs, root)
        has_oct = any(n["octave"] is not None for n in notes)

        orig_tokens, neg_tokens = [], []
        if has_oct:
            midis = [n["pc"] + 12 * ((n["octave"] if n["octave"] is not None else 4) + 1) for n in notes]
            neg_midis = negative_transform_midi(midis, root)
            for n, nm, npc in zip(notes, neg_midis, neg_pcs, strict=True):
                if n["octave"] is not None:
                    orig_tokens.append(f"{n['name']}{n['octave']}")
                    neg_tokens.append(name_pitch_with_octave(nm, prefer_sharps=prefer_sharps))
                else:
                    orig_tokens.append(n["name"])
                    neg_tokens.append(name_pitch(npc, prefer_sharps=prefer_sharps))
        else:
            for n, npc in zip(notes, neg_pcs, strict=True):
                orig_tokens.append(n["name"])
                neg_tokens.append(name_pitch(npc, prefer_sharps=prefer_sharps))

        u_orig, u_neg = set(pcs), set(neg_pcs)
        axis_low = name_pitch((root + 3) % 12, prefer_sharps=False)
        axis_high = name_pitch((root + 4) % 12, prefer_sharps=prefer_sharps)

        return {
            "key": key_info["name"],
            "root": root,
            "axis": f"{axis_low} | {axis_high}",
            "original": {
                "tokens": orig_tokens,
                "pcs": pcs,
                "chord": identify_chord(u_orig, prefer_sharps=prefer_sharps)["symbol"] if 2 <= len(u_orig) <= 5 else None,
            },
            "negative": {
                "tokens": neg_tokens,
                "pcs": neg_pcs,
                "chord": identify_chord(u_neg, prefer_sharps=prefer_sharps)["symbol"] if 2 <= len(u_neg) <= 5 else None,
            },
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/grid")
async def api_grid(req: GridRequest):
    try:
        return section_grid.build_grid_data(
            length_sec=req.length_sec,
            tempo=req.tempo,
            meter=req.meter,
            top=req.top,
            ostinato_bars=req.ostinato_bars,
            sub=req.sub,
            subsub=req.subsub,
            sub3=req.sub3,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/generate")
async def api_generate(req: GenerateRequest):
    try:
        if req.voicing not in (None, "", "closed", "drop2", "drop3", "smooth"):
            raise ValueError(f"Invalid voicing style: {req.voicing!r}")
        if req.rhythm not in (None, "") and req.rhythm not in RHYTHMS:
            raise ValueError(f"Invalid rhythm pattern: {req.rhythm!r}")
        vamp_pcs = parse_vamp(req.vamp)
        raw_tokens = [t for t in req.vamp.replace("|", " ").replace(",", " ").split() if t.strip()]
        pref = detect_enharmonic_preference(raw_tokens)
        prefer_sharps = bool(pref) if pref is not None else False
        song = generate_song(vamp_pcs, req.form, seed=req.seed)

        voicing_style = req.voicing or None
        rhythm_name = req.rhythm or None
        prev_voicing: list[int] = []
        sections = []
        for entry in song:
            bars = []
            for idx, chord_pcs in enumerate(entry["vamp"]):
                info = identify_chord(chord_pcs, prefer_sharps=prefer_sharps)
                if voicing_style == "smooth":
                    v = optimize_voice_leading(prev_voicing, chord_pcs, root=info["root"])
                elif voicing_style:
                    v = generate_voicing(chord_pcs, style=voicing_style, root=info["root"])
                else:
                    v = None
                if v:
                    prev_voicing = v
                bars.append({
                    "bar": idx + 1,
                    "symbol": info["symbol"],
                    "spelling": info.get("spelling") or name_pitch_set(chord_pcs, prefer_sharps=prefer_sharps),
                    "pcs": sorted(chord_pcs),
                    "voicing": v,
                    "voicing_name": name_voicing(v, prefer_sharps=prefer_sharps) if v else None,
                    "rhythm": RHYTHMS[rhythm_name] if rhythm_name else None,
                })
            sections.append({"section": entry["section"], "rules": entry["rules"], "bars": bars})
        return {"form": req.form.upper(), "sections": sections}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/parse")
async def api_parse(req: ParseRequest):
    try:
        fmt = req.format if req.format in ("text", "lilypond", "musicxml") else "text"
        notes = melody_parser.load_melody(req.input, fmt=fmt, allow_files=False)
        total_dur = max((n["start"] + n["duration"] for n in notes), default=0.0)
        pcs = [n["pc"] for n in notes]
        weights = [n["duration"] for n in notes]
        key_cands = detect_key(pcs, weights=weights)[:10] if pcs else []
        return {
            "note_count": len(notes),
            "total_duration": total_dur,
            "notes": notes,
            "key_candidates": key_cands,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/key")
async def api_key(req: KeyRequest):
    try:
        toks = [t for t in req.pitches.replace(",", " ").split() if t.strip()]
        if not toks:
            raise ValueError("No pitches provided")
        pcs = [parse_pitch_class(t) for t in toks]
        pref = detect_enharmonic_preference(toks)
        return {"pitches": pcs, "candidates": detect_key(pcs, prefer_sharps_hint=pref)[:12]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
