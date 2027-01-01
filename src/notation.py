"""
notation.py - Pure Python stdlib keyboard grand-staff SVG notation renderer.

Zero external dependencies, CSP-safe inline SVG, zero audio APIs.
Supports:
- Diatonic staff placement (never raw MIDI) with automatic ledger lines
- Hand-crafted embedded SVG path glyphs (treble clef, bass clef, brace,
  sharp, flat, natural, double-sharp, double-flat, whole, tilted half-note, filled noteheads)
- Gould stem-direction and seconds-side collision avoidance + right-to-left accidental packing
- Keyboard LH/RH grand-staff splitting, off-tonic slash-chord pedals, guide-tone highlighting
- Variable 1-or-2 chords per bar (whole notes vs stemmed half notes)
- Theme-aware inline rendering (currentColor, transparent background) and
  standalone black-on-white export for CLI / file downloads.
"""

from __future__ import annotations

import html
import math
from typing import Any, Optional

from core import (
    QUALITIES,
    chord_spelling_map,
    detect_enharmonic_preference,
    format_pitch_display,
    infer_root,
    key_prefers_sharps,
    name_pitch,
    negative_transform_midi,
    parse_pitch_class,
    spell_chord,
    spell_midi_pitch,
    spelled_to_midi,
    voice_keyboard_bar,
)

# Staff geometry constants (1 staff space = 10 px; 5-line staff = 40 px)
SP = 10.0
HALF_SP = SP / 2.0
STAFF_HEIGHT = 4.0 * SP          # 40 px
INTER_STAFF_GAP = 6.2 * SP       # 62 px between treble bottom (E4) and bass top (A3)

# Diatonic step indices: step = octave * 7 + LETTER_IDX[letter]  (C4 = 28)
_LETTER_IDX: dict[str, int] = {"c": 0, "d": 1, "e": 2, "f": 3, "g": 4, "a": 5, "b": 6}
_TREBLE_TOP_STEP = 38   # F5 (top line of treble staff)
_TREBLE_MID_STEP = 34   # B4 (middle line of treble staff)
_TREBLE_BOT_STEP = 30   # E4 (bottom line of treble staff)
_BASS_TOP_STEP = 26     # A3 (top line of bass staff)
_BASS_MID_STEP = 22     # D3 (middle line of bass staff)
_BASS_BOT_STEP = 18     # G2 (bottom line of bass staff)

# Layout constants
_LEFT_MARGIN = 26.0
_RIGHT_MARGIN = 18.0
_CLEF_AREA_W = 50.0
_BARS_PER_SYSTEM = 4
_BAR_WIDTH_4 = 166.0
_BAR_WIDTH_4_SPLIT = 204.0
_BAR_WIDTH_2 = 280.0
_NOTEHEAD_RX = 6.1
_NOTEHEAD_RY = 4.3
_HALF_RX = 5.9
_HALF_RY = 4.0
_STEM_LENGTH = 34.0
_SECONDS_SHIFT_WHOLE = 12.6
_SECONDS_SHIFT_HALF = 11.2
_ACC_COL_STEP_X = 10.2
_ACC_BASE_GAP_X = 7.8


def format_chord_symbol_display(symbol: str) -> str:
    """Capitalize chord root (and optional slash bass) for standard sheet-music engraving."""
    s = (symbol or "").strip()
    if not s:
        return ""
    if s.lower() == "n.c.":
        return "N.C."
    if "/" in s:
        upper, bass = s.split("/", 1)
        return f"{format_chord_symbol_display(upper)}/{format_pitch_display(bass)}"
    return format_pitch_display(s)


def parse_spelled_note(token: str) -> tuple[str, str, int, int]:
    """
    Parse a spelled pitch with octave (e.g. 'ab3', 'c#4', 'cb4', 'fx4', 'bbb3', 'c-1')
    into (letter, accidental, octave, diatonic_step).
    Accidental is normalized to one of '', '#', 'b', 'x', 'bb'.
    """
    raw = token.strip().lower()
    if not raw or raw[0] not in _LETTER_IDX:
        raise ValueError(f"Invalid spelled note token: {token!r}")
    letter = raw[0]
    i = 1
    while i < len(raw) and raw[i] in ("#", "b", "x"):
        i += 1
    acc = raw[1:i]
    if acc == "##":
        acc = "x"
    if acc not in ("", "#", "b", "x", "bb"):
        raise ValueError(f"Unsupported accidental in note token: {token!r}")
    oct_str = raw[i:]
    if not oct_str:
        raise ValueError(f"Missing octave in note token: {token!r}")
    octave = int(oct_str)
    step = octave * 7 + _LETTER_IDX[letter]
    return letter, acc, octave, step


def _step_to_y(step: int, staff_top: float, clef: str) -> float:
    top_step = _TREBLE_TOP_STEP if clef == "treble" else _BASS_TOP_STEP
    return staff_top + (top_step - step) * HALF_SP


def _spell_pc_for_chord(
    pc: int,
    spell_map: dict[int, str],
    prefer_sharps: bool = False,
) -> str:
    return spell_map.get(pc % 12) or name_pitch(pc % 12, prefer_sharps=prefer_sharps)


def _midis_to_staff_notes(
    midis: list[int],
    spell_map: dict[int, str],
    prefer_sharps: bool = False,
    bass_override: Optional[tuple[int, str]] = None,
    highlight_pcs: Optional[set[int]] = None,
) -> list[dict[str, Any]]:
    """Convert exact MIDI notes into spelled diatonic staff-note dicts with ZERO pitch mutation."""
    hl = {p % 12 for p in (highlight_pcs or set())}
    out: list[dict[str, Any]] = []
    for m in sorted(midis):
        pc = m % 12
        if bass_override is not None and pc == bass_override[0] % 12:
            sp = bass_override[1].lower()
        else:
            sp = _spell_pc_for_chord(pc, spell_map, prefer_sharps)
        tok = spell_midi_pitch(m, sp)
        _, acc, _, step = parse_spelled_note(tok)
        out.append({
            "token": tok,
            "step": step,
            "acc": acc,
            "midi": m,
            "pc": pc,
            "highlight": pc in hl,
        })
    return out


def _engrave_keyboard_chord(
    pcs: set[int],
    root_pc: int,
    spelling: Optional[str] = None,
    lh_midis: Optional[list[int]] = None,
    rh_midis: Optional[list[int]] = None,
    prev_rh: Optional[list[int]] = None,
    style: str = "smooth",
    bass_pc: Optional[int] = None,
    bass_name: Optional[str] = None,
    prefer_sharps: bool = False,
    highlight_pcs: Optional[set[int]] = None,
    center_rh: Optional[float] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[int]]:
    """
    Build (treble_notes, bass_notes, rh_midis) from Option A keyboard LH/RH voicings
    with ZERO per-bar octave cliffs and ZERO doublings on 4+ note chords (triads double root).
    """
    spell_map = chord_spelling_map(spelling)
    actual_bass_pc = (bass_pc % 12) if bass_pc is not None else (root_pc % 12)
    bass_override = (actual_bass_pc, bass_name) if bass_name else None

    if lh_midis is not None and rh_midis is not None:
        lh = list(lh_midis)
        rh = list(rh_midis)
    else:
        lh, rh = voice_keyboard_bar(
            pcs=pcs,
            root=root_pc,
            bass_pc=actual_bass_pc,
            prev_rh=prev_rh,
            style=style,
            center_rh=center_rh,
        )

    treble_notes = _midis_to_staff_notes(rh, spell_map, prefer_sharps=prefer_sharps, highlight_pcs=highlight_pcs)
    bass_notes = _midis_to_staff_notes(
        lh, spell_map, prefer_sharps=prefer_sharps, bass_override=bass_override, highlight_pcs=highlight_pcs
    )
    return treble_notes, bass_notes, rh


# =============================================================================
# Embedded SVG Path Glyphs (all currentColor, transparent hollow interiors)
# =============================================================================

def _svg_treble_clef(x: float, staff_top: float) -> str:
    """Render a calligraphic G-clef centered vertically on the G4 line (staff_top + 30)."""
    y = staff_top
    d = (
        f"M {x + 1.0:.1f} {y + 33.5:.1f} "
        f"C {x - 4.2:.1f} {y + 31.8:.1f}, {x - 4.8:.1f} {y + 24.5:.1f}, {x + 0.8:.1f} {y + 22.8:.1f} "
        f"C {x + 6.8:.1f} {y + 21.0:.1f}, {x + 9.6:.1f} {y + 27.6:.1f}, {x + 7.2:.1f} {y + 34.4:.1f} "
        f"C {x + 4.4:.1f} {y + 41.2:.1f}, {x - 5.2:.1f} {y + 41.2:.1f}, {x - 8.4:.1f} {y + 33.2:.1f} "
        f"C {x - 11.4:.1f} {y + 25.4:.1f}, {x - 5.6:.1f} {y + 15.8:.1f}, {x + 1.8:.1f} {y + 7.6:.1f} "
        f"C {x + 6.8:.1f} {y + 1.8:.1f}, {x + 7.6:.1f} {y - 7.5:.1f}, {x + 3.4:.1f} {y - 13.8:.1f} "
        f"C {x + 0.8:.1f} {y - 17.2:.1f}, {x - 3.0:.1f} {y - 13.2:.1f}, {x - 1.6:.1f} {y - 5.0:.1f} "
        f"L {x + 2.8:.1f} {y + 46.2:.1f} "
        f"C {x + 3.2:.1f} {y + 51.6:.1f}, {x - 2.6:.1f} {y + 53.4:.1f}, {x - 4.8:.1f} {y + 49.4:.1f}"
    )
    return (
        f'<g class="clef-treble">'
        f'<path d="{d}" fill="none" stroke="currentColor" stroke-width="2.1" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="{x - 4.6:.1f}" cy="{y + 48.2:.1f}" r="2.4" fill="currentColor"/>'
        f'</g>'
    )


def _svg_bass_clef(x: float, staff_top: float) -> str:
    """Render an F-clef anchored squarely on the F3 line (staff_top + 10)."""
    y = staff_top
    arch = (
        f"M {x - 6.2:.1f} {y + 10.2:.1f} "
        f"C {x - 6.8:.1f} {y + 2.4:.1f}, {x + 1.4:.1f} {y - 0.8:.1f}, {x + 6.6:.1f} {y + 3.2:.1f} "
        f"C {x + 11.4:.1f} {y + 7.2:.1f}, {x + 10.8:.1f} {y + 18.0:.1f}, {x + 4.4:.1f} {y + 25.8:.1f} "
        f"C {x + 0.2:.1f} {y + 30.8:.1f}, {x - 4.6:.1f} {y + 33.8:.1f}, {x - 8.4:.1f} {y + 35.8:.1f}"
    )
    return (
        f'<g class="clef-bass">'
        f'<circle cx="{x - 5.2:.1f}" cy="{y + 10.2:.1f}" r="3.4" fill="currentColor"/>'
        f'<path d="{arch}" fill="none" stroke="currentColor" stroke-width="2.7" '
        f'stroke-linecap="round"/>'
        f'<circle cx="{x + 13.6:.1f}" cy="{y + 5.0:.1f}" r="1.9" fill="currentColor"/>'
        f'<circle cx="{x + 13.6:.1f}" cy="{y + 15.0:.1f}" r="1.9" fill="currentColor"/>'
        f'</g>'
    )


def _svg_brace(x_right: float, y_top: float, y_bot: float) -> str:
    """Render a symmetric grand-staff curly brace connecting treble and bass staves."""
    y_mid = 0.5 * (y_top + y_bot)
    h = y_bot - y_top
    q = h * 0.24
    xr = x_right
    xl = x_right - 10.5
    d = (
        f"M {xr:.1f} {y_top:.1f} "
        f"C {xr - 11.0:.1f} {y_top + q * 0.35:.1f}, {xr - 1.2:.1f} {y_mid - q * 0.55:.1f}, {xl:.1f} {y_mid:.1f} "
        f"C {xr - 1.2:.1f} {y_mid + q * 0.55:.1f}, {xr - 11.0:.1f} {y_bot - q * 0.35:.1f}, {xr:.1f} {y_bot:.1f} "
        f"C {xr - 7.4:.1f} {y_bot - q * 0.45:.1f}, {xr + 1.4:.1f} {y_mid + q * 0.45:.1f}, {xl + 2.4:.1f} {y_mid:.1f} "
        f"C {xr + 1.4:.1f} {y_mid - q * 0.45:.1f}, {xr - 7.4:.1f} {y_top + q * 0.45:.1f}, {xr:.1f} {y_top:.1f} Z"
    )
    return f'<path class="brace" d="{d}" fill="currentColor"/>'


def _svg_whole_notehead(cx: float, cy: float) -> str:
    """
    Render a classic hollow whole-note oval using fill-rule="evenodd" so its interior
    is genuinely transparent in both light mode and dark mode.
    """
    rx, ry = _NOTEHEAD_RX, _NOTEHEAD_RY
    outer = (
        f"M {cx - rx:.2f} {cy:.2f} "
        f"A {rx:.2f} {ry:.2f} 0 1 0 {cx + rx:.2f} {cy:.2f} "
        f"A {rx:.2f} {ry:.2f} 0 1 0 {cx - rx:.2f} {cy:.2f} Z"
    )
    irx, iry = 2.6, 3.2
    ang = math.radians(-26.0)
    dx, dy = irx * math.cos(ang), irx * math.sin(ang)
    inner = (
        f"M {cx - dx:.2f} {cy - dy:.2f} "
        f"A {irx:.2f} {iry:.2f} -26 1 1 {cx + dx:.2f} {cy + dy:.2f} "
        f"A {irx:.2f} {iry:.2f} -26 1 1 {cx - dx:.2f} {cy - dy:.2f} Z"
    )
    return f'<path class="notehead-whole" d="{outer} {inner}" fill="currentColor" fill-rule="evenodd"/>'


def _svg_half_notehead(cx: float, cy: float) -> str:
    """
    Render a classic tilted hollow half-note (minim) oval using fill-rule="evenodd"
    so its slanted cutout stays transparent in light and dark mode.
    """
    ang_deg = -20.0
    ang = math.radians(ang_deg)
    ca, sa = math.cos(ang), math.sin(ang)
    rx, ry = _HALF_RX, _HALF_RY
    ox, oy = rx * ca, rx * sa
    outer = (
        f"M {cx - ox:.2f} {cy - oy:.2f} "
        f"A {rx:.2f} {ry:.2f} {ang_deg:.0f} 1 0 {cx + ox:.2f} {cy + oy:.2f} "
        f"A {rx:.2f} {ry:.2f} {ang_deg:.0f} 1 0 {cx - ox:.2f} {cy - oy:.2f} Z"
    )
    irx, iry = 3.9, 1.55
    ix, iy = irx * ca, irx * sa
    inner = (
        f"M {cx - ix:.2f} {cy - iy:.2f} "
        f"A {irx:.2f} {iry:.2f} {ang_deg:.0f} 1 1 {cx + ix:.2f} {cy + iy:.2f} "
        f"A {irx:.2f} {iry:.2f} {ang_deg:.0f} 1 1 {cx - ix:.2f} {cy - iy:.2f} Z"
    )
    return f'<path class="notehead-half" d="{outer} {inner}" fill="currentColor" fill-rule="evenodd"/>'


def _svg_filled_notehead(cx: float, cy: float) -> str:
    """Render a classic tilted solid notehead (for highlighted guide tones / sequential notes)."""
    return (
        f'<ellipse class="notehead-filled" cx="{cx:.2f}" cy="{cy:.2f}" '
        f'rx="5.7" ry="4.0" transform="rotate(-20 {cx:.2f} {cy:.2f})" fill="currentColor"/>'
    )


def _svg_single_flat(ax: float, ay: float) -> str:
    """Render a single flat symbol centered on ay."""
    stem = f"M {ax - 2.4:.1f} {ay - 12.0:.1f} L {ax - 2.4:.1f} {ay + 4.8:.1f}"
    belly = (
        f"M {ax - 2.4:.1f} {ay - 0.6:.1f} "
        f"C {ax + 2.6:.1f} {ay - 4.4:.1f}, {ax + 4.6:.1f} {ay + 1.0:.1f}, {ax - 2.4:.1f} {ay + 4.8:.1f}"
    )
    return (
        f'<g class="acc-flat">'
        f'<path d="{stem}" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/>'
        f'<path d="{belly}" fill="none" stroke="currentColor" stroke-width="1.75" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'</g>'
    )


def _svg_accidental(acc: str, ax: float, ay: float) -> str:
    """Render '#', 'b', 'n', 'x', or 'bb' accidental centered at (ax, ay)."""
    if not acc:
        return ""
    if acc == "#":
        return (
            f'<g class="acc-sharp">'
            f'<line x1="{ax - 2.0:.1f}" y1="{ay - 8.2:.1f}" x2="{ax - 2.0:.1f}" y2="{ay + 8.6:.1f}" '
            f'stroke="currentColor" stroke-width="1.25"/>'
            f'<line x1="{ax + 2.0:.1f}" y1="{ay - 8.8:.1f}" x2="{ax + 2.0:.1f}" y2="{ay + 8.0:.1f}" '
            f'stroke="currentColor" stroke-width="1.25"/>'
            f'<line x1="{ax - 4.5:.1f}" y1="{ay - 1.5:.1f}" x2="{ax + 4.5:.1f}" y2="{ay - 4.0:.1f}" '
            f'stroke="currentColor" stroke-width="2.2"/>'
            f'<line x1="{ax - 4.5:.1f}" y1="{ay + 4.0:.1f}" x2="{ax + 4.5:.1f}" y2="{ay + 1.5:.1f}" '
            f'stroke="currentColor" stroke-width="2.2"/>'
            f'</g>'
        )
    if acc == "b":
        return _svg_single_flat(ax, ay)
    if acc == "bb":
        return (
            f'<g class="acc-dbl-flat">'
            f'{_svg_single_flat(ax - 3.3, ay)}'
            f'{_svg_single_flat(ax + 2.8, ay)}'
            f'</g>'
        )
    if acc == "x":
        return (
            f'<g class="acc-dbl-sharp">'
            f'<line x1="{ax - 4.0:.1f}" y1="{ay - 4.0:.1f}" x2="{ax + 4.0:.1f}" y2="{ay + 4.0:.1f}" '
            f'stroke="currentColor" stroke-width="1.6"/>'
            f'<line x1="{ax - 4.0:.1f}" y1="{ay + 4.0:.1f}" x2="{ax + 4.0:.1f}" y2="{ay - 4.0:.1f}" '
            f'stroke="currentColor" stroke-width="1.6"/>'
            f'<rect x="{ax - 4.8:.1f}" y="{ay - 4.8:.1f}" width="2.4" height="2.4" fill="currentColor"/>'
            f'<rect x="{ax + 2.4:.1f}" y="{ay - 4.8:.1f}" width="2.4" height="2.4" fill="currentColor"/>'
            f'<rect x="{ax - 4.8:.1f}" y="{ay + 2.4:.1f}" width="2.4" height="2.4" fill="currentColor"/>'
            f'<rect x="{ax + 2.4:.1f}" y="{ay + 2.4:.1f}" width="2.4" height="2.4" fill="currentColor"/>'
            f'</g>'
        )
    if acc == "n":
        return (
            f'<g class="acc-natural">'
            f'<line x1="{ax - 2.2:.1f}" y1="{ay - 9.0:.1f}" x2="{ax - 2.2:.1f}" y2="{ay + 3.8:.1f}" '
            f'stroke="currentColor" stroke-width="1.25"/>'
            f'<line x1="{ax + 2.2:.1f}" y1="{ay - 3.8:.1f}" x2="{ax + 2.2:.1f}" y2="{ay + 9.0:.1f}" '
            f'stroke="currentColor" stroke-width="1.25"/>'
            f'<line x1="{ax - 2.2:.1f}" y1="{ay - 2.2:.1f}" x2="{ax + 2.2:.1f}" y2="{ay - 3.8:.1f}" '
            f'stroke="currentColor" stroke-width="2.1"/>'
            f'<line x1="{ax - 2.2:.1f}" y1="{ay + 3.8:.1f}" x2="{ax + 2.2:.1f}" y2="{ay + 2.2:.1f}" '
            f'stroke="currentColor" stroke-width="2.1"/>'
            f'</g>'
        )
    return ""


# =============================================================================
# Core Staff Engraving (Gould Stems, Collision Avoidance, Ledger Lines)
# =============================================================================

def _gould_stem_down(notes: list[dict[str, Any]], clef: str) -> bool:
    """
    Determine stem direction per Gould (Behind Bars):
    compare farthest notehead from the middle staff line (B4=34 treble, D3=22 bass).
    Ties (on the middle line) default to stem down.
    """
    mid = _TREBLE_MID_STEP if clef == "treble" else _BASS_MID_STEP
    min_step = min(n["step"] for n in notes)
    max_step = max(n["step"] for n in notes)
    return (max_step - mid) >= (mid - min_step)


def _layout_chord_in_staff(
    notes: list[dict[str, Any]],
    clef: str,
    duration: int = 4,
) -> tuple[list[dict[str, Any]], list[tuple[dict[str, Any], float]], float, float, bool]:
    """
    Compute relative x-offsets for all noteheads and accidentals in a chord stack,
    plus exact (left_extent, right_extent) from x_center so bars never clip accidentals
    into adjacent barlines or across beat slots.
    """
    if not notes:
        return [], [], 0.0, 0.0, False

    is_half = duration == 2
    stem_down = _gould_stem_down(notes, clef) if is_half else False
    sorted_notes = sorted(notes, key=lambda n: (n["step"], n.get("midi", 0)))
    shift_dx = (-_SECONDS_SHIFT_HALF if stem_down else _SECONDS_SHIFT_HALF) if is_half else _SECONDS_SHIFT_WHOLE
    rx_cur = _HALF_RX if is_half else _NOTEHEAD_RX

    placed: list[dict[str, Any]] = []
    if is_half and stem_down:
        rev_notes = list(reversed(sorted_notes))
        prev_step: Optional[int] = None
        prev_shifted = False
        temp_placed: list[dict[str, Any]] = []
        for n in rev_notes:
            step = n["step"]
            shifted = (prev_step is not None) and (prev_step - step <= 1) and (not prev_shifted)
            dx = shift_dx if shifted else 0.0
            temp_placed.append({**n, "dx": dx, "shifted": shifted})
            prev_step = step
            prev_shifted = shifted
        placed = list(reversed(temp_placed))
    else:
        prev_step = None
        prev_shifted = False
        for n in sorted_notes:
            step = n["step"]
            shifted = (prev_step is not None) and (step - prev_step <= 1) and (not prev_shifted)
            dx = shift_dx if shifted else 0.0
            placed.append({**n, "dx": dx, "shifted": shifted})
            prev_step = step
            prev_shifted = shifted

    min_dx = min(p["dx"] for p in placed)
    max_dx = max(p["dx"] for p in placed)
    left_ext = abs(min(0.0, min_dx)) + rx_cur + 4.0
    right_ext = max(0.0, max_dx) + rx_cur + 4.0

    # Pack accidentals right-to-left safely clear of the leftmost notehead
    acc_placements: list[tuple[dict[str, Any], float]] = []
    acc_notes = sorted([p for p in placed if p.get("acc")], key=lambda p: (-p["step"], p["dx"]))
    if acc_notes:
        col_occupied: list[list[int]] = []
        base_acc_dx = min_dx - rx_cur - _ACC_BASE_GAP_X
        for p in acc_notes:
            step = p["step"]
            col_idx = 0
            while True:
                if col_idx >= len(col_occupied):
                    col_occupied.append([step])
                    break
                if all(abs(step - other) > 5 for other in col_occupied[col_idx]):
                    col_occupied[col_idx].append(step)
                    break
                col_idx += 1
            extra_w = 2.5 if p["acc"] == "bb" else 0.0
            acc_dx = base_acc_dx - (col_idx * _ACC_COL_STEP_X) - extra_w
            acc_placements.append((p, acc_dx))
            acc_half_w = 6.5 if p["acc"] == "bb" else 4.8
            left_ext = max(left_ext, (-acc_dx) + acc_half_w)

    return placed, acc_placements, left_ext, right_ext, stem_down


def _event_horizontal_extents(ev: dict[str, Any]) -> tuple[float, float]:
    """Return exact (left_extent, right_extent) across both treble and bass staves for an event."""
    dur = int(ev.get("duration", 4))
    _, _, tl, tr, _ = _layout_chord_in_staff(ev.get("treble", []), "treble", duration=dur)
    _, _, bl, br, _ = _layout_chord_in_staff(ev.get("bass", []), "bass", duration=dur)
    return max(tl, bl, 10.0), max(tr, br, 10.0)


def _draw_chord_in_staff(
    notes: list[dict[str, Any]],
    x_center: float,
    staff_top: float,
    clef: str,
    duration: int = 4,
) -> list[str]:
    """
    Engrave a simultaneous chord stack on a single staff (treble or bass) with:
    - Whole notes (duration == 4) or Gould-stemmed half notes (duration == 2)
    - Gould seconds-side offset (right when stem up / whole, left when stem down)
    - Right-to-left accidental column packing (vertical clearance > 5 diatonic steps)
    - Automatic ledger lines spanning shifted noteheads cleanly.
    """
    if not notes:
        return []
    elems: list[str] = []
    is_half = duration == 2
    rx_cur = _HALF_RX if is_half else _NOTEHEAD_RX

    rel_placed, acc_placements, _, _, stem_down = _layout_chord_in_staff(notes, clef, duration=duration)
    placed = [
        {**p, "x": x_center + p["dx"], "y": _step_to_y(p["step"], staff_top, clef)}
        for p in rel_placed
    ]

    # 1. Ledger lines (extended if a chord spans both normal and shifted columns)
    top_line = _TREBLE_TOP_STEP if clef == "treble" else _BASS_TOP_STEP
    bot_line = _TREBLE_BOT_STEP if clef == "treble" else _BASS_BOT_STEP

    ledger_spans: dict[int, tuple[float, float]] = {}
    for p in placed:
        st = p["step"]
        px = p["x"]
        lx1 = px - (rx_cur + 4.0)
        lx2 = px + (rx_cur + 4.0)
        if st < bot_line:
            cur = bot_line - 2
            while cur >= st:
                prev_span = ledger_spans.get(cur)
                ledger_spans[cur] = (
                    min(prev_span[0], lx1) if prev_span else lx1,
                    max(prev_span[1], lx2) if prev_span else lx2,
                )
                cur -= 2
        elif st > top_line:
            cur = top_line + 2
            while cur <= st:
                prev_span = ledger_spans.get(cur)
                ledger_spans[cur] = (
                    min(prev_span[0], lx1) if prev_span else lx1,
                    max(prev_span[1], lx2) if prev_span else lx2,
                )
                cur += 2

    for l_step, (lx1, lx2) in sorted(ledger_spans.items()):
        ly = _step_to_y(l_step, staff_top, clef)
        elems.append(
            f'<line class="ledger" x1="{lx1:.1f}" y1="{ly:.1f}" x2="{lx2:.1f}" y2="{ly:.1f}" '
            f'stroke="currentColor" stroke-width="1.2"/>'
        )

    # 2. Shared chord stem for half notes (Gould rule)
    if is_half:
        top_y = min(p["y"] for p in placed)
        bot_y = max(p["y"] for p in placed)
        mid_y = _step_to_y(_TREBLE_MID_STEP if clef == "treble" else _BASS_MID_STEP, staff_top, clef)
        if stem_down:
            stem_x = x_center - (_HALF_RX - 0.7)
            y1 = top_y + 1.4
            y2 = max(bot_y + _STEM_LENGTH, mid_y)
        else:
            stem_x = x_center + (_HALF_RX - 0.7)
            y1 = bot_y - 1.4
            y2 = min(top_y - _STEM_LENGTH, mid_y)
        elems.append(
            f'<line class="stem" x1="{stem_x:.2f}" y1="{y1:.2f}" x2="{stem_x:.2f}" y2="{y2:.2f}" '
            f'stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/>'
        )

    # 3. Noteheads
    for p in placed:
        if p.get("highlight"):
            elems.append(_svg_filled_notehead(p["x"], p["y"]))
        elif is_half:
            elems.append(_svg_half_notehead(p["x"], p["y"]))
        else:
            elems.append(_svg_whole_notehead(p["x"], p["y"]))

    # 4. Accidentals
    for p, acc_dx in acc_placements:
        ay = _step_to_y(p["step"], staff_top, clef)
        elems.append(_svg_accidental(p["acc"], x_center + acc_dx, ay))

    return elems


def _draw_sequence_in_bar(
    seq_notes: list[dict[str, Any]],
    bar_x1: float,
    bar_x2: float,
    treble_top: float,
    bass_top: float,
) -> list[str]:
    """
    Engrave a left-to-right melodic sequence inside a single grand-staff bar (e.g. for
    `negative` scales/melodies). Splits notes cleanly across treble (>= C4) and bass (< C4).
    """
    if not seq_notes:
        return []
    elems: list[str] = []
    n = len(seq_notes)
    pad_l = 26.0
    pad_r = 18.0
    usable_w = max(24.0, (bar_x2 - bar_x1) - pad_l - pad_r)
    step_x = usable_w / max(1, n - 1) if n > 1 else 0.0

    for idx, note in enumerate(seq_notes):
        cx = bar_x1 + pad_l + (idx * step_x if n > 1 else usable_w * 0.5)
        clef = "treble" if note["step"] >= 28 else "bass"
        staff_top = treble_top if clef == "treble" else bass_top
        cy = _step_to_y(note["step"], staff_top, clef)

        top_line = _TREBLE_TOP_STEP if clef == "treble" else _BASS_TOP_STEP
        bot_line = _TREBLE_BOT_STEP if clef == "treble" else _BASS_BOT_STEP
        st = note["step"]
        if st < bot_line:
            cur = bot_line - 2
            while cur >= st:
                ly = _step_to_y(cur, staff_top, clef)
                elems.append(
                    f'<line class="ledger" x1="{cx - 9.5:.1f}" y1="{ly:.1f}" x2="{cx + 9.5:.1f}" y2="{ly:.1f}" '
                    f'stroke="currentColor" stroke-width="1.2"/>'
                )
                cur -= 2
        elif st > top_line:
            cur = top_line + 2
            while cur <= st:
                ly = _step_to_y(cur, staff_top, clef)
                elems.append(
                    f'<line class="ledger" x1="{cx - 9.5:.1f}" y1="{ly:.1f}" x2="{cx + 9.5:.1f}" y2="{ly:.1f}" '
                    f'stroke="currentColor" stroke-width="1.2"/>'
                )
                cur += 2

        if note.get("acc"):
            elems.append(_svg_accidental(note["acc"], cx - 12.5, cy))
        elems.append(_svg_filled_notehead(cx, cy))

    return elems


def _bar_events(bar: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize a bar dict into a list of 1 or 2 chord event dicts."""
    if bar.get("events"):
        return bar["events"]
    return [{
        "symbol": bar.get("symbol", ""),
        "treble": bar.get("treble", []),
        "bass": bar.get("bass", []),
        "duration": 4,
    }]


def _system_extents(bars: list[dict[str, Any]]) -> tuple[float, float]:
    """Compute extra vertical padding needed above treble and below bass (including ledger lines & stems)."""
    extra_top = 0.0
    extra_bot = 0.0

    for bar in bars:
        if bar.get("sequence"):
            for n in bar["sequence"]:
                if n["step"] >= 28:
                    extra_top = max(extra_top, (n["step"] - _TREBLE_TOP_STEP) * HALF_SP - 8.0)
                else:
                    extra_bot = max(extra_bot, (_BASS_BOT_STEP - n["step"]) * HALF_SP - 4.0)
            continue

        for ev in _bar_events(bar):
            dur = ev.get("duration", 4)
            tr = ev.get("treble", [])
            bs = ev.get("bass", [])
            if tr:
                max_t = max(n["step"] for n in tr)
                stem_up = (dur == 2) and (not _gould_stem_down(tr, "treble"))
                top_reach = (max_t - _TREBLE_TOP_STEP) * HALF_SP + (_STEM_LENGTH if stem_up else 0.0)
                extra_top = max(extra_top, top_reach - 10.0)
            if bs:
                min_b = min(n["step"] for n in bs)
                stem_dn = (dur == 2) and _gould_stem_down(bs, "bass")
                bot_reach = (_BASS_BOT_STEP - min_b) * HALF_SP + (_STEM_LENGTH if stem_dn else 0.0)
                extra_bot = max(extra_bot, bot_reach - 4.0)

    return max(0.0, extra_top), max(0.0, extra_bot)


def _render_systems_svg(
    systems: list[dict[str, Any]],
    title: Optional[str] = None,
    legend: Optional[str] = None,
    standalone: bool = False,
    bar_width: float = _BAR_WIDTH_4,
) -> str:
    """
    Assemble one or more grand-staff systems into a complete, valid, theme-aware SVG.
    """
    # Compute minimum required bar width so multi-sharp/flat chords (e.g. B13 in a split bar)
    # NEVER overlap barlines or collide between Beat 1 and Beat 3!
    has_any_split = False
    min_req_bar_w = bar_width
    for sys_d in systems:
        for b in sys_d.get("bars", []):
            if b.get("sequence"):
                continue
            evs = _bar_events(b)
            if len(evs) >= 2:
                has_any_split = True
                l1, r1 = _event_horizontal_extents(evs[0])
                l2, r2 = _event_horizontal_extents(evs[1])
                min_req_bar_w = max(min_req_bar_w, l1 + r1 + l2 + r2 + 34.0)
            elif len(evs) == 1:
                l1, r1 = _event_horizontal_extents(evs[0])
                min_req_bar_w = max(min_req_bar_w, l1 + r1 + 24.0)

    eff_bar_w = max(min_req_bar_w, _BAR_WIDTH_4_SPLIT) if has_any_split else min_req_bar_w
    max_bars = max((len(sys_d["bars"]) for sys_d in systems), default=1)
    width = _LEFT_MARGIN + _CLEF_AREA_W + (max_bars * eff_bar_w) + _RIGHT_MARGIN

    parts: list[str] = []
    cursor_y = 14.0

    if title:
        parts.append(
            f'<text class="svg-title" x="{_LEFT_MARGIN:.1f}" y="{cursor_y + 10.0:.1f}" '
            f'font-size="14" font-weight="700" fill="currentColor">{html.escape(title, quote=True)}</text>'
        )
        cursor_y += 24.0

    for sys_idx, sys_d in enumerate(systems):
        bars = sys_d["bars"]
        if not bars:
            continue
        header = sys_d.get("header")
        if header:
            if sys_idx > 0:
                cursor_y += 8.0
            parts.append(
                f'<text class="svg-section" x="{_LEFT_MARGIN:.1f}" y="{cursor_y + 11.0:.1f}" '
                f'font-size="13" font-weight="700" fill="currentColor">{html.escape(header, quote=True)}</text>'
            )
            cursor_y += 20.0

        extra_top, extra_bot = _system_extents(bars)
        chord_label_y = cursor_y + 16.0
        treble_top = cursor_y + 38.0 + extra_top
        bass_top = treble_top + STAFF_HEIGHT + INTER_STAFF_GAP
        bass_bot = bass_top + STAFF_HEIGHT

        x_start = _LEFT_MARGIN
        x_end = x_start + _CLEF_AREA_W + (len(bars) * eff_bar_w)

        # Grand-staff brace + left connecting barline
        parts.append(_svg_brace(x_start - 3.0, treble_top, bass_bot))
        parts.append(
            f'<line x1="{x_start:.1f}" y1="{treble_top:.1f}" x2="{x_start:.1f}" y2="{bass_bot:.1f}" '
            f'stroke="currentColor" stroke-width="1.4"/>'
        )

        # 5 treble staff lines + 5 bass staff lines
        for staff_y in (treble_top, bass_top):
            for line_idx in range(5):
                ly = staff_y + (line_idx * SP)
                parts.append(
                    f'<line class="staff-line" x1="{x_start:.1f}" y1="{ly:.1f}" x2="{x_end:.1f}" y2="{ly:.1f}" '
                    f'stroke="currentColor" stroke-width="0.95"/>'
                )

        # Treble & bass clefs
        clef_x = x_start + 21.0
        parts.append(_svg_treble_clef(clef_x, treble_top))
        parts.append(_svg_bass_clef(clef_x, bass_top))

        has_sublabels = any(b.get("sublabel") for b in bars)
        sublabel_y = bass_bot + 20.0 + extra_bot

        for b_idx, bar in enumerate(bars):
            bx1 = x_start + _CLEF_AREA_W + (b_idx * eff_bar_w)
            bx2 = bx1 + eff_bar_w

            if bar.get("sequence"):
                sym = bar.get("symbol", "")
                if sym:
                    parts.append(
                        f'<text class="chord-symbol" x="{bx1 + 14.0:.1f}" y="{chord_label_y:.1f}" '
                        f'text-anchor="start" font-size="13.5" font-weight="700" fill="currentColor">'
                        f'{html.escape(sym, quote=True)}</text>'
                    )
                parts.extend(_draw_sequence_in_bar(bar["sequence"], bx1, bx2, treble_top, bass_top))
            else:
                events = _bar_events(bar)
                if len(events) >= 2:
                    l1, r1 = _event_horizontal_extents(events[0])
                    l2, r2 = _event_horizontal_extents(events[1])
                    x1 = max(bx1 + eff_bar_w * 0.30, bx1 + l1 + 9.0)
                    max_x2 = bx2 - r2 - 9.0
                    min_x2 = x1 + r1 + l2 + 12.0
                    x2 = min(max_x2, max(bx1 + eff_bar_w * 0.77, min_x2))
                    if x2 < min_x2:
                        # Rebalance both slots cleanly inside [bx1 + l1 + 8, bx2 - r2 - 8]
                        x1 = bx1 + l1 + 8.0
                        x2 = bx2 - r2 - 8.0
                    slot_xs: tuple[float, ...] = (x1, x2)
                    sym_size = "12.2"
                else:
                    l1, r1 = _event_horizontal_extents(events[0])
                    x1 = max(bx1 + eff_bar_w * 0.56, bx1 + l1 + 9.0)
                    x1 = min(x1, bx2 - r1 - 9.0)
                    slot_xs = (x1,)
                    sym_size = "13.5"

                for ev_idx, ev in enumerate(events[:2]):
                    nx = slot_xs[ev_idx]
                    ev_sym = ev.get("symbol", "")
                    if ev_sym:
                        lbl_x = nx if len(events) >= 2 else (bx1 + eff_bar_w * 0.50)
                        parts.append(
                            f'<text class="chord-symbol" x="{lbl_x:.1f}" y="{chord_label_y:.1f}" '
                            f'text-anchor="middle" font-size="{sym_size}" font-weight="700" fill="currentColor">'
                            f'{html.escape(ev_sym, quote=True)}</text>'
                        )
                    dur = int(ev.get("duration", 2 if len(events) >= 2 else 4))
                    parts.extend(_draw_chord_in_staff(ev.get("treble", []), nx, treble_top, "treble", duration=dur))
                    parts.extend(_draw_chord_in_staff(ev.get("bass", []), nx, bass_top, "bass", duration=dur))

            if bar.get("sublabel"):
                sub_x = bx1 + eff_bar_w * 0.50
                parts.append(
                    f'<text class="sublabel" x="{sub_x:.1f}" y="{sublabel_y:.1f}" '
                    f'text-anchor="middle" font-size="11.5" fill="currentColor" opacity="0.72">'
                    f'{html.escape(bar["sublabel"], quote=True)}</text>'
                )

            is_last_bar = b_idx == len(bars) - 1
            if is_last_bar and sys_d.get("is_final", False):
                parts.append(
                    f'<line x1="{bx2 - 5.5:.1f}" y1="{treble_top:.1f}" x2="{bx2 - 5.5:.1f}" y2="{bass_bot:.1f}" '
                    f'stroke="currentColor" stroke-width="1.2"/>'
                )
                parts.append(
                    f'<line x1="{bx2 - 1.5:.1f}" y1="{treble_top:.1f}" x2="{bx2 - 1.5:.1f}" y2="{bass_bot:.1f}" '
                    f'stroke="currentColor" stroke-width="3.2"/>'
                )
            else:
                parts.append(
                    f'<line x1="{bx2:.1f}" y1="{treble_top:.1f}" x2="{bx2:.1f}" y2="{bass_bot:.1f}" '
                    f'stroke="currentColor" stroke-width="1.15"/>'
                )

        cursor_y = bass_bot + extra_bot + (32.0 if has_sublabels else 20.0)

    if legend:
        parts.append(
            f'<text class="svg-legend" x="{_LEFT_MARGIN:.1f}" y="{cursor_y + 6.0:.1f}" '
            f'font-size="11.5" fill="currentColor" opacity="0.78">{html.escape(legend, quote=True)}</text>'
        )
        cursor_y += 20.0

    total_height = max(120.0, cursor_y + 6.0)
    font_family = "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif"

    if standalone:
        root_attrs = (
            f'xmlns="http://www.w3.org/2000/svg" '
            f'width="{width:.0f}" height="{total_height:.0f}" '
            f'viewBox="0 0 {width:.0f} {total_height:.0f}" '
            f'style="color:#000000;font-family:{font_family}"'
        )
        bg_rect = '<rect width="100%" height="100%" fill="#ffffff"/>'
    else:
        root_attrs = (
            f'xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width:.0f} {total_height:.0f}" '
            f'role="img" aria-label="keyboard grand-staff music notation" '
            f'style="display:block;width:100%;max-width:{width:.0f}px;height:auto;font-family:{font_family}"'
        )
        bg_rect = ""

    body = "\n  ".join(p for p in ([bg_rect] + parts) if p)
    return f"<svg {root_attrs}>\n  {body}\n</svg>\n"


# =============================================================================
# High-Level Renderers for generate, subs, and negative
# =============================================================================

_PRESERVE_UPPER_TOKENS = {"PLR", "V", "IV", "bII", "ii-V"}


def _format_rule_label(rule: str) -> str:
    """Lowercase rule/section phraselets while preserving musical tokens (PLR, V, IV, bII, ii-V)."""
    words = []
    for tok in rule.split():
        core = tok.strip("()")
        if core in _PRESERVE_UPPER_TOKENS:
            words.append(tok)
        else:
            words.append(tok.lower())
    return " ".join(words)


def render_generate_svg(
    sections: list[dict[str, Any]],
    form: str = "",
    standalone: bool = False,
) -> str:
    """
    Render a multi-section generated song as keyboard grand-staff SVG notation.
    Supports both 1-chord whole-note bars and 2-chord stemmed half-note bars,
    engraving exact LH/RH notes with zero doublings on 4+ note chords (root doubled
    only on triads) and smooth RH voice leading across bars and section seams.
    """
    systems: list[dict[str, Any]] = []
    prev_rh: list[int] = []

    for sec_idx, sec in enumerate(sections):
        rules_txt = ", ".join(_format_rule_label(r) for r in sec.get("rules", []))
        sec_label = f"section {sec['section']} ({rules_txt})" if rules_txt else f"section {sec['section']}"
        sec_bars_data = sec.get("bars", [])
        reg_shift = int(sec.get("register_shift", 0) or 0)
        sec_center = 66.0 + reg_shift
        engraved_bars: list[dict[str, Any]] = []

        for b in sec_bars_data:
            raw_chords = b.get("chords")
            if not raw_chords:
                raw_chords = [b]
            dur = 2 if len(raw_chords) >= 2 else 4
            ev_list: list[dict[str, Any]] = []

            for ch in raw_chords[:2]:
                pcs = {int(p) % 12 for p in ch.get("pcs", [])}
                if not pcs:
                    continue
                spelling = ch.get("spelling", "")
                pref = detect_enharmonic_preference(spelling.split()) if spelling else None
                prefer_sharps = bool(pref) if pref is not None else False
                root_pc = int(ch["root"]) % 12 if ch.get("root") is not None else infer_root(pcs)
                bass_pc = int(ch["bass"]) % 12 if ch.get("bass") is not None else root_pc
                bass_name = ch.get("bass_name")

                lh_raw = ch.get("lh_voicing")
                rh_raw = ch.get("rh_voicing")
                lh_midis = [int(m) for m in lh_raw] if lh_raw is not None else None
                rh_midis = [int(m) for m in rh_raw] if rh_raw is not None else None

                treble, bass, used_rh = _engrave_keyboard_chord(
                    pcs=pcs,
                    root_pc=root_pc,
                    spelling=spelling,
                    lh_midis=lh_midis,
                    rh_midis=rh_midis,
                    prev_rh=prev_rh,
                    style="smooth",
                    bass_pc=bass_pc,
                    bass_name=bass_name,
                    prefer_sharps=prefer_sharps,
                    center_rh=sec_center,
                )
                if used_rh:
                    prev_rh = used_rh

                ev_list.append({
                    "symbol": format_chord_symbol_display(ch.get("symbol", "")),
                    "treble": treble,
                    "bass": bass,
                    "duration": dur,
                })

            if ev_list:
                engraved_bars.append({"events": ev_list})

        is_last_section = sec_idx == len(sections) - 1
        for chunk_start in range(0, len(engraved_bars), _BARS_PER_SYSTEM):
            chunk = engraved_bars[chunk_start:chunk_start + _BARS_PER_SYSTEM]
            is_last_chunk = (chunk_start + _BARS_PER_SYSTEM) >= len(engraved_bars)
            systems.append({
                "header": sec_label if chunk_start == 0 else None,
                "bars": chunk,
                "is_final": is_last_section and is_last_chunk,
            })

    title = f"generated song: {form.upper()}" if form else None
    return _render_systems_svg(systems, title=title, standalone=standalone, bar_width=_BAR_WIDTH_4)


def render_subs_svg(
    analysis: dict[str, Any],
    standalone: bool = False,
    max_candidates: int = 7,
) -> str:
    """
    Render original chord (bar 1) side-by-side with top tritone substitution candidates.
    Uses Option A keyboard LH/RH voicings (zero doublings on 4+ note chords, root doubled
    on triads) and voices each candidate smoothly from bar 1 so shared 3rd<->7th guide
    tones stay horizontally aligned on the staff with filled noteheads.
    """
    orig = analysis["original"]
    orig_pcs = {int(p) % 12 for p in orig["pcs"]}
    orig_root = int(orig["root"]) % 12
    orig_spelling = orig.get("spelling", "")
    orig_pref = detect_enharmonic_preference(orig_spelling.split()) if orig_spelling else None
    orig_sharps = bool(orig_pref) if orig_pref is not None else False

    guide_pcs: set[int] = set()
    if orig.get("has_guide_tritone"):
        guide_pcs = {(orig_root + 4) % 12, (orig_root + 10) % 12}
    elif orig.get("internal_tritones"):
        guide_pcs = {int(p) % 12 for p in orig["internal_tritones"][0]}

    orig_treble, orig_bass, orig_rh = _engrave_keyboard_chord(
        pcs=orig_pcs,
        root_pc=orig_root,
        spelling=orig_spelling,
        style="closed",
        bass_pc=orig_root,
        prefer_sharps=orig_sharps,
        highlight_pcs=guide_pcs,
    )

    all_bars: list[dict[str, Any]] = [{
        "symbol": format_chord_symbol_display(orig.get("symbol") or orig.get("label", "")),
        "sublabel": "original",
        "treble": orig_treble,
        "bass": orig_bass,
    }]

    cands = analysis.get("candidates", [])[:max_candidates]
    has_any_guide = False
    for idx, c in enumerate(cands, start=1):
        c_pcs = {int(p) % 12 for p in (c.get("pcs_list") or c.get("pcs") or [])}
        if not c_pcs:
            continue
        c_root = int(c["root"]) % 12
        c_spelling = c.get("spelling", "")
        c_pref = detect_enharmonic_preference(c_spelling.split()) if c_spelling else None
        c_sharps = bool(c_pref) if c_pref is not None else False
        shared_guides = guide_pcs & c_pcs
        if shared_guides:
            has_any_guide = True
        c_treble, c_bass, _ = _engrave_keyboard_chord(
            pcs=c_pcs,
            root_pc=c_root,
            spelling=c_spelling,
            prev_rh=orig_rh,
            style="smooth",
            bass_pc=c_root,
            prefer_sharps=c_sharps,
            highlight_pcs=shared_guides,
        )
        sub_tag = f"#{idx} guide swap" if c.get("guide_tone_swap") else f"#{idx} ({c.get('common_tones', 0)} common)"
        all_bars.append({
            "symbol": format_chord_symbol_display(c.get("label", "")),
            "sublabel": sub_tag,
            "treble": c_treble,
            "bass": c_bass,
        })

    # If a resolution target was supplied, append the target tonic chord as the final bar
    target_root = analysis.get("target_root")
    if target_root is not None:
        t_root = int(target_root) % 12
        t_name = analysis.get("target_name") or name_pitch(t_root, prefer_sharps=key_prefers_sharps(t_root, "major"))
        t_pcs = {(t_root + iv) % 12 for iv in QUALITIES["maj"]}
        t_spelling = spell_chord(t_name, "maj", t_pcs)
        t_pref = detect_enharmonic_preference(t_spelling.split())
        t_sharps = bool(t_pref) if t_pref is not None else key_prefers_sharps(t_root, "major", t_name)
        t_treble, t_bass, _ = _engrave_keyboard_chord(
            pcs=t_pcs,
            root_pc=t_root,
            spelling=t_spelling,
            prev_rh=orig_rh,
            style="smooth",
            bass_pc=t_root,
            bass_name=t_name,
            prefer_sharps=t_sharps,
        )
        all_bars.append({
            "symbol": f"→ {format_chord_symbol_display(t_name)}",
            "sublabel": "target",
            "treble": t_treble,
            "bass": t_bass,
        })

    systems: list[dict[str, Any]] = []
    for chunk_start in range(0, len(all_bars), _BARS_PER_SYSTEM):
        chunk = all_bars[chunk_start:chunk_start + _BARS_PER_SYSTEM]
        is_last = (chunk_start + _BARS_PER_SYSTEM) >= len(all_bars)
        systems.append({
            "header": None,
            "bars": chunk,
            "is_final": is_last,
        })

    title = f"tritone substitutions for {format_chord_symbol_display(orig.get('symbol') or orig.get('label', ''))}"
    legend = "filled noteheads mark preserved 3rd/7th guide tones" if (guide_pcs and has_any_guide) else None
    return _render_systems_svg(systems, title=title, legend=legend, standalone=standalone, bar_width=_BAR_WIDTH_4)


def _ensure_negative_octave_tokens(
    tokens: list[str],
    key_root: int,
    is_negative: bool,
    orig_midis_ref: Optional[list[int]] = None,
) -> tuple[list[dict[str, Any]], list[int]]:
    """
    Convert negative-harmony tokens (with or without octaves) into engraved note dicts.
    If tokens lack octaves, synthesize ascending octaves near C4 for original and reflect
    them via negative_transform_midi for the negative bar.
    """
    has_oct = any(any(ch.isdigit() for ch in t) for t in tokens)
    notes: list[dict[str, Any]] = []
    midis: list[int] = []

    if has_oct:
        for t in tokens:
            if any(ch.isdigit() for ch in t):
                letter, acc, octv, step = parse_spelled_note(t)
                m = spelled_to_midi(letter + acc, octv)
                tok = t.lower()
            else:
                octv = 4
                m = spelled_to_midi(t, octv)
                tok = f"{t.lower()}{octv}"
                letter, acc, octv, step = parse_spelled_note(tok)
            midis.append(m)
            notes.append({"token": tok, "step": step, "acc": acc, "midi": m, "pc": parse_pitch_class(letter + acc)})
        return notes, midis

    if is_negative and orig_midis_ref:
        reflected_midis = negative_transform_midi(orig_midis_ref, key_root)
        for t, m in zip(tokens, reflected_midis, strict=True):
            tok = spell_midi_pitch(m, t)
            letter, acc, _, step = parse_spelled_note(tok)
            midis.append(m)
            notes.append({"token": tok, "step": step, "acc": acc, "midi": m, "pc": m % 12})
        return notes, midis

    cursor_midi: Optional[int] = None
    for t in tokens:
        base_m = spelled_to_midi(t, 4)
        if cursor_midi is not None:
            while base_m <= cursor_midi:
                base_m += 12
        cursor_midi = base_m
        tok = spell_midi_pitch(base_m, t)
        letter, acc, _, step = parse_spelled_note(tok)
        midis.append(base_m)
        notes.append({"token": tok, "step": step, "acc": acc, "midi": base_m, "pc": base_m % 12})
    return notes, midis


def render_negative_svg(analysis: dict[str, Any], standalone: bool = False) -> str:
    """
    Render a 2-bar grand staff comparing Original vs Negative reflection.
    - Chord inputs (<= 5 notes with an identified chord) stack vertically per bar.
    - Melody / scale inputs render sequentially left-to-right so the contour flip is visible.
    """
    key_root = int(analysis["root"]) % 12
    orig_data = analysis["original"]
    neg_data = analysis["negative"]

    orig_notes, orig_midis = _ensure_negative_octave_tokens(orig_data["tokens"], key_root, is_negative=False)
    neg_notes, _ = _ensure_negative_octave_tokens(
        neg_data["tokens"], key_root, is_negative=True, orig_midis_ref=orig_midis
    )

    is_chord = (
        orig_data.get("chord") is not None
        and len(orig_notes) <= 5
        and len(set(orig_data["pcs"])) == len(orig_notes)
    )

    orig_chord_lbl = format_chord_symbol_display(orig_data["chord"]) if orig_data.get("chord") else ""
    neg_chord_lbl = format_chord_symbol_display(neg_data["chord"]) if neg_data.get("chord") else ""

    if is_chord:
        orig_bar = {
            "symbol": f"original ({orig_chord_lbl})" if orig_chord_lbl else "original",
            "sublabel": " ".join(orig_data["tokens"]),
            "treble": [n for n in orig_notes if n["step"] >= 28],
            "bass": [n for n in orig_notes if n["step"] < 28],
        }
        neg_bar = {
            "symbol": f"negative ({neg_chord_lbl})" if neg_chord_lbl else "negative",
            "sublabel": " ".join(neg_data["tokens"]),
            "treble": [n for n in neg_notes if n["step"] >= 28],
            "bass": [n for n in neg_notes if n["step"] < 28],
        }
        bar_w = _BAR_WIDTH_2
    else:
        orig_bar = {
            "symbol": f"original ({orig_chord_lbl})" if orig_chord_lbl else "original",
            "sublabel": " ".join(orig_data["tokens"]),
            "sequence": orig_notes,
        }
        neg_bar = {
            "symbol": f"negative ({neg_chord_lbl})" if neg_chord_lbl else "negative",
            "sublabel": " ".join(neg_data["tokens"]),
            "sequence": neg_notes,
        }
        bar_w = max(_BAR_WIDTH_2, 60.0 + len(orig_notes) * 34.0)

    title = f"negative harmony — key: {analysis['key']} (axis: {analysis['axis']})"
    return _render_systems_svg(
        [{"header": None, "bars": [orig_bar, neg_bar], "is_final": True}],
        title=title,
        standalone=standalone,
        bar_width=bar_w,
    )


def emit_svg_output(svg: str, dest: str, allow_files: bool = True) -> Optional[str]:
    """
    Either return SVG for stdout (dest == '-') or write it to a local file path.
    Blocks filesystem writes when allow_files is False (web /api/run hardening).
    """
    if dest == "-":
        return svg
    if not allow_files:
        raise ValueError("writing SVG files is disabled in web mode; use --svg - for stdout")
    with open(dest, "w", encoding="utf-8") as f:
        f.write(svg)
    return None
