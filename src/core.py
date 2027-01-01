"""
core.py - Shared music theory primitives for the sandwich project.

Pure Python standard library implementation covering:
- Pitch-class parsing, enharmonic spelling, and chord identification
- Krumhansl-Schmuckler + modal key detection
- Neo-Riemannian PLR group (all 24 elements) & Hook key-signature transformations
- Functional voice-leading & modulation analysis
- Viterbi dynamic-programming harmonization with secondary dominants
- Negative harmony reflection (pitch-class and continuous MIDI space)
- Tertian voicing generation and counterpoint-aware voice-leading optimization
- Fixed-width terminal table formatting
"""

import math
from collections import deque
from functools import lru_cache
from typing import Any, Optional

# Standard pitch class names
NAMES_FLAT = ["c", "db", "d", "eb", "e", "f", "gb", "g", "ab", "a", "bb", "b"]
NAMES_SHARP = ["c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b"]

# Mapping of pitch names (including enharmonics and double accidentals) to pitch class (0-11)
PARSE_MAP = {
    "c": 0, "b#": 0, "dbb": 0,
    "c#": 1, "db": 1, "bx": 1, "b##": 1,
    "d": 2, "ebb": 2, "cx": 2, "c##": 2,
    "d#": 3, "eb": 3, "fbb": 3,
    "e": 4, "fb": 4, "dx": 4, "d##": 4,
    "f": 5, "e#": 5, "gbb": 5,
    "f#": 6, "gb": 6, "ex": 6, "e##": 6,
    "g": 7, "abb": 7, "fx": 7, "f##": 7,
    "g#": 8, "ab": 8,
    "a": 9, "bbb": 9, "gx": 9, "g##": 9,
    "a#": 10, "bb": 10, "cbb": 10,
    "b": 11, "cb": 11, "ax": 11, "a##": 11,
}

# Chord quality library: intervals from root in semitones (canonical tertian order).
QUALITIES: dict[str, tuple[int, ...]] = {
    "maj":       (0, 4, 7),
    "min":       (0, 3, 7),
    "dim":       (0, 3, 6),
    "aug":       (0, 4, 8),
    "sus2":      (0, 2, 7),
    "sus4":      (0, 5, 7),
    "maj7":      (0, 4, 7, 11),
    "m7":        (0, 3, 7, 10),
    "7":         (0, 4, 7, 10),
    "m7b5":      (0, 3, 6, 10),
    "dim7":      (0, 3, 6, 9),
    "mmaj7":     (0, 3, 7, 11),
    "augmaj7":   (0, 4, 8, 11),
    "aug7":      (0, 4, 8, 10),
    "7sus4":     (0, 5, 7, 10),
    "7sus2":     (0, 2, 7, 10),
    "maj7sus4":  (0, 5, 7, 11),
    "6":         (0, 4, 7, 9),
    "m6":        (0, 3, 7, 9),
    "add9":      (0, 4, 7, 2),
    "madd9":     (0, 3, 7, 2),
    "9":         (0, 4, 7, 10, 2),
    "m9":        (0, 3, 7, 10, 2),
    "maj9":      (0, 4, 7, 11, 2),
    "7b9":       (0, 4, 7, 10, 1),
    "7#9":       (0, 4, 7, 10, 3),
    "7#11":      (0, 4, 7, 10, 6),
    "7b13":      (0, 4, 7, 10, 8),
    "maj7#11":   (0, 4, 7, 11, 6),
    "m9b5":      (0, 3, 6, 10, 2),
    "9#11":      (0, 4, 7, 10, 2, 6),
    "maj9#11":   (0, 4, 7, 11, 2, 6),
    "7b9#11":    (0, 4, 7, 10, 1, 6),
    "6/9":       (0, 4, 7, 9, 2),
    "m6/9":      (0, 3, 7, 9, 2),
    "m11":       (0, 3, 7, 10, 2, 5),
    "13":        (0, 4, 7, 10, 2, 9),
    "13#11":     (0, 4, 7, 10, 2, 6, 9),
    "maj13":     (0, 4, 7, 11, 2, 9),
    "m13":       (0, 3, 7, 10, 2, 9),
    "quartal3":  (0, 5, 10),
    "quartal4":  (0, 5, 10, 3),
    # 3-note jazz shell voicings (root, 3rd, 7th - omitted 5th)
    "7shell":    (0, 4, 10),
    "m7shell":   (0, 3, 10),
    "maj7shell": (0, 4, 11),
}

QUALITY_DEGREES: dict[str, tuple[int, ...]] = {
    "maj":       (0, 2, 4),
    "min":       (0, 2, 4),
    "dim":       (0, 2, 4),
    "aug":       (0, 2, 4),
    "sus2":      (0, 1, 4),
    "sus4":      (0, 3, 4),
    "maj7":      (0, 2, 4, 6),
    "m7":        (0, 2, 4, 6),
    "7":         (0, 2, 4, 6),
    "m7b5":      (0, 2, 4, 6),
    "dim7":      (0, 2, 4, 6),
    "mmaj7":     (0, 2, 4, 6),
    "augmaj7":   (0, 2, 4, 6),
    "aug7":      (0, 2, 4, 6),
    "7sus4":     (0, 3, 4, 6),
    "7sus2":     (0, 1, 4, 6),
    "maj7sus4":  (0, 3, 4, 6),
    "6":         (0, 2, 4, 5),
    "m6":        (0, 2, 4, 5),
    "add9":      (0, 2, 4, 1),
    "madd9":     (0, 2, 4, 1),
    "9":         (0, 2, 4, 6, 1),
    "m9":        (0, 2, 4, 6, 1),
    "maj9":      (0, 2, 4, 6, 1),
    "7b9":       (0, 2, 4, 6, 1),
    "7#9":       (0, 2, 4, 6, 1),
    "7#11":      (0, 2, 4, 6, 3),
    "7b13":      (0, 2, 4, 6, 5),
    "maj7#11":   (0, 2, 4, 6, 3),
    "m9b5":      (0, 2, 4, 6, 1),
    "9#11":      (0, 2, 4, 6, 1, 3),
    "maj9#11":   (0, 2, 4, 6, 1, 3),
    "7b9#11":    (0, 2, 4, 6, 1, 3),
    "6/9":       (0, 2, 4, 5, 1),
    "m6/9":      (0, 2, 4, 5, 1),
    "m11":       (0, 2, 4, 6, 1, 3),
    "13":        (0, 2, 4, 6, 1, 5),
    "13#11":     (0, 2, 4, 6, 1, 3, 5),
    "maj13":     (0, 2, 4, 6, 1, 5),
    "m13":       (0, 2, 4, 6, 1, 5),
    "quartal3":  (0, 3, 6),
    "quartal4":  (0, 3, 6, 2),
    "7shell":    (0, 2, 6),
    "m7shell":   (0, 2, 6),
    "maj7shell": (0, 2, 6),
}

# Precomputed O(1) lookup from relative pitch-class interval set to quality name
_INTERVAL_TO_QUALITY: dict[frozenset[int], str] = {}
for _q_name, _ivs in QUALITIES.items():
    _rel_set = frozenset(iv % 12 for iv in _ivs)
    if _rel_set not in _INTERVAL_TO_QUALITY:
        _INTERVAL_TO_QUALITY[_rel_set] = _q_name

# Scale library: intervals from root
SCALES: dict[str, tuple[int, ...]] = {
    "major":            (0, 2, 4, 5, 7, 9, 11),
    "natural_minor":    (0, 2, 3, 5, 7, 8, 10),
    "harmonic_minor":   (0, 2, 3, 5, 7, 8, 11),
    "melodic_minor":    (0, 2, 3, 5, 7, 9, 11),
    "dorian":           (0, 2, 3, 5, 7, 9, 10),
    "phrygian":         (0, 1, 3, 5, 7, 8, 10),
    "lydian":           (0, 2, 4, 6, 7, 9, 11),
    "mixolydian":       (0, 2, 4, 5, 7, 9, 10),
    "locrian":          (0, 1, 3, 5, 6, 8, 10),
    "pentatonic_maj":   (0, 2, 4, 7, 9),
    "pentatonic_min":   (0, 3, 5, 7, 10),
    "blues":            (0, 3, 5, 6, 7, 10),
    "whole_tone":       (0, 2, 4, 6, 8, 10),
}

SCALE_ALIASES: dict[str, str] = {
    "maj": "major",
    "ionian": "major",
    "m": "natural_minor",
    "min": "natural_minor",
    "minor": "natural_minor",
    "aeolian": "natural_minor",
    "natural-minor": "natural_minor",
    "harmonic-minor": "harmonic_minor",
    "harm_minor": "harmonic_minor",
    "melodic-minor": "melodic_minor",
    "mel_minor": "melodic_minor",
    "pentatonic_major": "pentatonic_maj",
    "maj_pentatonic": "pentatonic_maj",
    "pentatonic_minor": "pentatonic_min",
    "min_pentatonic": "pentatonic_min",
    "whole-tone": "whole_tone",
}

# Offset from a diatonic mode's tonic to its parent major collection's tonic
_MODE_TO_RELATIVE_MAJOR_OFFSET: dict[str, int] = {
    "major": 0,
    "dorian": 10,         # D dorian -> C major (-2)
    "phrygian": 8,        # E phrygian -> C major (-4)
    "lydian": 7,          # F lydian -> C major (-5)
    "mixolydian": 5,      # G mixolydian -> C major (-7)
    "natural_minor": 3,   # A minor -> C major (+3)
    "locrian": 1,         # B locrian -> C major (+1)
    # Harmonic/melodic minor inherit their base key signature from natural minor
    "harmonic_minor": 3,
    "melodic_minor": 3,
}

# Krumhansl-Kessler (1982) major & minor tonal hierarchy profiles (indexed by semitones above tonic)
_KK_MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
_KK_MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


def _zscore_profile(vals: tuple[float, ...]) -> tuple[float, ...]:
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals)
    denom = math.sqrt(var) or 1.0
    return tuple((v - mean) / denom for v in vals)


def _build_scale_profile(scale_name: str, ivs: tuple[int, ...]) -> tuple[float, ...]:
    """Build a normalized 12-PC tonal hierarchy profile for key/mode detection."""
    if scale_name == "major":
        return _zscore_profile(_KK_MAJOR)
    if scale_name == "natural_minor":
        return _zscore_profile(_KK_MINOR)
    if scale_name == "harmonic_minor":
        prof = list(_KK_MINOR)
        prof[11] = 4.20  # Strong raised leading tone ^7
        prof[10] = 2.40
        return _zscore_profile(tuple(prof))
    if scale_name == "melodic_minor":
        prof = list(_KK_MINOR)
        prof[9] = 3.50   # Raised ^6
        prof[11] = 4.10  # Raised ^7
        prof[8] = 2.60
        prof[10] = 2.40
        return _zscore_profile(tuple(prof))

    # Characteristic modal / non-diatonic profile calibrated to Krumhansl-Kessler
    # baseline (~2.35 out-of-scale) so synthetic modes do not artificially outscore major/minor
    prof = [2.35] * 12
    for iv in ivs:
        prof[iv % 12] = 3.55
    prof[0] = 6.25
    if 7 in ivs:
        prof[7] = 5.10
    elif 6 in ivs and scale_name == "locrian":
        prof[6] = 4.30
    elif 8 in ivs and scale_name == "whole_tone":
        prof[8] = 4.20
    if 4 in ivs:
        prof[4] = 4.40
    elif 3 in ivs:
        prof[3] = 4.50
    # Emphasize characteristic modal color tones
    if scale_name == "dorian":
        prof[9] = 4.25
    elif scale_name == "phrygian":
        prof[1] = 4.25
    elif scale_name == "lydian":
        prof[6] = 4.30
    elif scale_name == "mixolydian":
        prof[10] = 4.25
    elif scale_name == "locrian":
        prof[1] = 3.90
    elif scale_name == "blues":
        prof[6] = 4.10
    return _zscore_profile(tuple(prof))


# Precomputed scale table for key detection:
# (root, scale_name, scale_pcs, tonic_triad_pcs, rotated_zprofile, base_prior)
_SCALE_TABLE: list[tuple[int, str, frozenset[int], frozenset[int], tuple[float, ...], float]] = []
for _root in range(12):
    for _s_name, _ivs in SCALES.items():
        _s_pcs = frozenset((_root + iv) % 12 for iv in _ivs)
        # Build actual tonic triad within the scale (avoiding non-scale P5 in locrian/whole_tone)
        _third_iv = 4 if 4 in _ivs else (3 if 3 in _ivs else _ivs[1])
        if 7 in _ivs:
            _fifth_iv = 7
        elif 6 in _ivs:
            _fifth_iv = 6
        elif 8 in _ivs:
            _fifth_iv = 8
        else:
            _fifth_iv = _ivs[-1]
        _triad = frozenset((_root, (_root + _third_iv) % 12, (_root + _fifth_iv) % 12))
        _base_z = _build_scale_profile(_s_name, _ivs)
        _rot_z = tuple(_base_z[(pc - _root) % 12] for pc in range(12))
        if _s_name in ("major", "natural_minor"):
            _prior = 0.045
        elif _s_name in ("harmonic_minor", "melodic_minor"):
            _prior = 0.025
        elif _s_name == "locrian":
            _prior = 0.005
        elif len(_ivs) == 7:
            _prior = 0.015
        else:
            _prior = 0.0
        _SCALE_TABLE.append((_root, _s_name, _s_pcs, _triad, _rot_z, _prior))

def format_table(
    headers: list[str],
    rows: list[list[str]],
    right_align: Optional[set[int]] = None,
) -> str:
    """Format a clean fixed-width terminal table with padded columns."""
    right = right_align or set()
    widths = [len(h) for h in headers]
    str_rows = [[str(cell) for cell in row] for row in rows]
    for row in str_rows:
        for i, cell in enumerate(row):
            if i < len(widths) and len(cell) > widths[i]:
                widths[i] = len(cell)

    def _fmt_row(cells: list[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            w = widths[i]
            parts.append(cell.rjust(w) if i in right else cell.ljust(w))
        return "  ".join(parts).rstrip()

    lines = [_fmt_row(headers), "  ".join("-" * w for w in widths)]
    for row in str_rows:
        lines.append(_fmt_row(row))
    return "\n".join(lines)


def normalize_scale_name(scale: str) -> str:
    """Normalize user-supplied scale names (e.g. 'minor' -> 'natural_minor')."""
    s = scale.strip().lower().replace(" ", "_")
    s = SCALE_ALIASES.get(s, s)
    if s not in SCALES:
        raise ValueError(f"Unknown scale: {scale!r}. Available: {', '.join(SCALES.keys())}")
    return s


def key_prefers_sharps(root: int, scale_name: str = "major", root_name: Optional[str] = None) -> bool:
    """Determine whether a key/scale conventionally spells pitches with sharps."""
    if root_name:
        r_low = root_name.strip().lower()
        if "#" in r_low or "x" in r_low:
            return True
        if len(r_low) > 1 and "b" in r_low[1:]:
            return False

    s_norm = SCALE_ALIASES.get(scale_name.lower(), scale_name.lower())
    rel_offset = _MODE_TO_RELATIVE_MAJOR_OFFSET.get(s_norm)
    if rel_offset is not None:
        rel_major = (root + rel_offset) % 12
        # G(7), D(2), A(9), E(4), B(11), F#(6) major use sharps; C(0) is neutral (False)
        return rel_major in {7, 2, 9, 4, 11, 6}
    if s_norm in ("pentatonic_min", "blues"):
        return (root % 12) in {4, 11, 6, 1, 8}
    return (root % 12) in {7, 2, 9, 4, 11, 6}


def detect_enharmonic_preference(tokens: list[str]) -> Optional[bool]:
    """Infer sharp (True) vs flat (False) preference from raw pitch tokens, or None if neutral."""
    sharps = 0
    flats = 0
    for t in tokens:
        low = t.strip().lower()
        if not low:
            continue
        if "#" in low or "x" in low:
            sharps += 1
        elif len(low) > 1 and "b" in low[1:]:
            flats += 1
    if sharps > flats:
        return True
    if flats > sharps:
        return False
    return None


def parse_pitch_class(token: str) -> int:
    """Parse a pitch name (e.g., 'C#', 'Bb', or 'c4') into a pitch class (0-11)."""
    t = token.strip().lower()
    if t in PARSE_MAP:
        return PARSE_MAP[t]
    # Also support stripping trailing octave/duration if passed a note token like 'c#4'
    i = 0
    while i < len(t) and not t[i].isdigit() and t[i] not in (":", "-"):
        i += 1
    if 0 < i < len(t):
        prefix = t[:i]
        rest = t[i:]
        if prefix in PARSE_MAP and (rest[0].isdigit() or rest[0] in (":", "-")):
            return PARSE_MAP[prefix]
    raise ValueError(f"Could not parse pitch class: {token!r}")


def parse_key_string(s: str) -> dict:
    """
    Parse a key string such as 'C major', 'g# minor', 'f#m', 'Eb', 'Bb dorian'
    into {'root': int, 'scale': str, 'name': str, 'root_name': str}.
    """
    raw = s.strip()
    if not raw:
        raise ValueError("Empty key string")
    parts = raw.split()
    if len(parts) == 1:
        tok = parts[0]
        # Handle compact minor/major notation like 'f#m', 'cm', 'AbM'
        if len(tok) > 1 and tok.endswith("m") and tok[:-1].lower() in PARSE_MAP:
            root_tok = tok[:-1]
            scale = "natural_minor"
        elif len(tok) > 1 and tok.endswith("M") and tok[:-1].lower() in PARSE_MAP:
            root_tok = tok[:-1]
            scale = "major"
        else:
            root_tok = tok
            scale = "major"
    else:
        root_tok = parts[0]
        scale = normalize_scale_name(" ".join(parts[1:]))

    root = parse_pitch_class(root_tok)
    display_scale = "minor" if scale == "natural_minor" else scale
    return {
        "root": root,
        "root_name": root_tok.lower(),
        "scale": scale,
        "name": f"{root_tok} {display_scale}",
    }


def format_pitch_display(name: str) -> str:
    """Capitalize only the pitch letter so 'bb' -> 'Bb', 'f#' -> 'F#', 'gb' -> 'Gb'."""
    if not name:
        return name
    return name[0].upper() + name[1:]


def name_pitch(pc: int, prefer_sharps: bool = False) -> str:
    """Return the name of a pitch class."""
    return NAMES_SHARP[pc % 12] if prefer_sharps else NAMES_FLAT[pc % 12]


def spell_midi_pitch(midi_pitch: int, spelled_pc: str) -> str:
    """
    Format a MIDI pitch using an explicit enharmonic pitch-class spelling (e.g. 'cb', 'b#', 'f#'),
    adjusting the scientific pitch octave cleanly across the B/C boundary (e.g. MIDI 71 as Cb5,
    MIDI 60 as B#3).
    """
    s = spelled_pc.strip().lower()
    if not s:
        return name_pitch_with_octave(midi_pitch)
    acc_str = s[1:]
    if acc_str == "#":
        acc = 1
    elif acc_str in ("x", "##"):
        acc = 2
    elif acc_str == "b":
        acc = -1
    elif acc_str == "bb":
        acc = -2
    else:
        acc = 0
    octave = ((midi_pitch - acc) // 12) - 1
    return f"{s}{octave}"


_NATURAL_LETTER_PCS: dict[str, int] = {
    "c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11,
}


def spelled_to_midi(name: str, octave: int) -> int:
    """
    Convert a spelled pitch name (e.g. 'cb', 'b#', 'f#', 'cbb', 'bx') and scientific
    pitch octave into a MIDI note number. Exact inverse of spell_midi_pitch across the
    B/C octave boundary (e.g. cb4 -> 59, b#3 -> 60, cbb4 -> 58, bx3 -> 61).
    """
    s = name.strip().lower()
    if not s or s[0] not in _NATURAL_LETTER_PCS:
        raise ValueError(f"Invalid pitch name for MIDI conversion: {name!r}")
    nat_pc = _NATURAL_LETTER_PCS[s[0]]
    acc_str = s[1:]
    if acc_str == "":
        acc = 0
    elif acc_str == "#":
        acc = 1
    elif acc_str in ("x", "##"):
        acc = 2
    elif acc_str == "b":
        acc = -1
    elif acc_str == "bb":
        acc = -2
    else:
        raise ValueError(f"Invalid accidental in pitch name: {name!r}")
    return nat_pc + acc + 12 * (int(octave) + 1)


def chord_spelling_map(spelling: Optional[str]) -> dict[int, str]:
    """Parse a space-separated chord spelling string (e.g. 'd f# a c') into {pc: name}."""
    if not spelling:
        return {}
    mapping: dict[int, str] = {}
    for tok in spelling.split():
        low = tok.strip().lower()
        if low in PARSE_MAP:
            mapping.setdefault(PARSE_MAP[low], low)
    return mapping


def name_pitch_with_octave(midi_pitch: int, prefer_sharps: bool = False) -> str:
    """Return the name of a MIDI pitch with octave (e.g., c4)."""
    pc = midi_pitch % 12
    octave = (midi_pitch // 12) - 1
    return f"{name_pitch(pc, prefer_sharps)}{octave}"


def name_voicing(
    voicing: list[int],
    prefer_sharps: bool = False,
    spelling: Optional[str] = None,
) -> str:
    """Return a string naming all pitches in a voicing, optionally following a chord's tertian spelling."""
    spell_map = chord_spelling_map(spelling)
    if spell_map:
        out = []
        for p in voicing:
            sp = spell_map.get(p % 12)
            out.append(spell_midi_pitch(p, sp) if sp else name_pitch_with_octave(p, prefer_sharps))
        return " ".join(out)
    return " ".join(name_pitch_with_octave(p, prefer_sharps) for p in voicing)


@lru_cache(maxsize=1024)
def get_spelled_pitch(root_name: str, degree_offset: int, target_pc: int) -> str:
    """
    Determine the tertian spelling for a pitch based on root letter and scale degree offset.
    Falls back cleanly to enharmonic spelling if a double-accidental root would require
    a triple accidental (never emits '???').
    """
    letters = ("c", "d", "e", "f", "g", "a", "b")
    natural_pcs = (0, 2, 4, 5, 7, 9, 11)

    root_letter = root_name[0].lower()
    if root_letter not in letters:
        return name_pitch(target_pc)
    root_letter_idx = letters.index(root_letter)

    target_letter_idx = (root_letter_idx + degree_offset) % 7
    target_letter = letters[target_letter_idx]
    target_natural_pc = natural_pcs[target_letter_idx]

    diff = (target_pc - target_natural_pc) % 12
    if diff > 6:
        diff -= 12

    if diff == 0:
        return target_letter
    if diff == 1:
        return target_letter + "#"
    if diff == 2:
        return target_letter + "x"
    if diff == -1:
        return target_letter + "b"
    if diff == -2:
        return target_letter + "bb"
    # Triple accidental fallback: respell cleanly using root's sharp/flat tendency
    prefer_sharps = "#" in root_name.lower() or "x" in root_name.lower()
    return name_pitch(target_pc, prefer_sharps=prefer_sharps)


def spell_in_key(pc: int, root: int, scale_name: str, root_name: Optional[str] = None) -> str:
    """
    Spell a pitch class diatonically within a 7-note key (one letter per scale degree),
    falling back to the key's sharp/flat preference for chromatic tones.
    """
    s_norm = normalize_scale_name(scale_name)
    ivs = SCALES[s_norm]
    prefer_sharps = key_prefers_sharps(root, s_norm, root_name)
    r_name = (root_name or name_pitch(root, prefer_sharps=prefer_sharps)).lower()

    if len(ivs) == 7:
        for deg_idx, iv in enumerate(ivs):
            if (root + iv) % 12 == pc % 12:
                return get_spelled_pitch(r_name, deg_idx, pc % 12)
    return name_pitch(pc, prefer_sharps=prefer_sharps)


@lru_cache(maxsize=1024)
def _spell_known_chord(root_name: str, quality: str) -> str:
    degrees = QUALITY_DEGREES[quality]
    intervals = QUALITIES[quality]
    root_pc = parse_pitch_class(root_name)
    return " ".join(
        get_spelled_pitch(root_name, degrees[i], (root_pc + intervals[i]) % 12)
        for i in range(len(degrees))
    )


def spell_chord(root_name: str, quality: str, pcs: Optional[set[int]] = None) -> str:
    """Spell a chord correctly using its quality's tertian structure."""
    if quality in QUALITY_DEGREES and quality in QUALITIES:
        return _spell_known_chord(root_name, quality)
    if pcs is None:
        return ""
    prefer_sharps = "#" in root_name.lower() or "x" in root_name.lower()
    return " ".join(name_pitch(p % 12, prefer_sharps=prefer_sharps) for p in sorted(pcs))


def infer_root(pcs: set[int]) -> int:
    """
    Infer the harmonic root of a pitch-class set using exact chord-library matching
    combined with weighted tertian interval scoring (including jazz shell voicings,
    diminished/half-diminished stacks, and altered dominants).
    """
    if not pcs:
        return 0
    norm_pcs = {p % 12 for p in pcs}
    if len(norm_pcs) == 1:
        return next(iter(norm_pcs))

    # Priority bonuses for exact quality matches when scoring candidate roots
    exact_quality_bonus = {
        "maj": 14, "min": 14, "7": 16, "maj7": 16, "m7": 16,
        "m7b5": 15, "dim7": 14, "dim": 13, "aug": 12, "mmaj7": 15,
        "augmaj7": 13, "aug7": 14, "7sus4": 13, "7sus2": 11, "maj7sus4": 13,
        "sus4": 11, "sus2": 10, "6": 12, "m6": 12,
        "9": 16, "m9": 16, "maj9": 16, "7b9": 16, "7#9": 16,
        "7#11": 15, "7b13": 15, "maj7#11": 15,
        "m9b5": 15, "9#11": 16, "maj9#11": 16, "7b9#11": 15,
        "6/9": 13, "m6/9": 13, "add9": 12, "madd9": 12,
        "m11": 15, "13": 16, "13#11": 16, "maj13": 16, "m13": 15,
        "7shell": 14, "m7shell": 14, "maj7shell": 14,
        "quartal3": 8, "quartal4": 8,
    }

    scores: dict[int, int] = {}
    for r in norm_pcs:
        intervals = frozenset((p - r) % 12 for p in norm_pcs)
        score = 0
        exact_q = _INTERVAL_TO_QUALITY.get(intervals)
        if exact_q is not None:
            score += exact_quality_bonus.get(exact_q, 10)

        if 7 in intervals:
            score += 10  # Perfect fifth
        elif 6 in intervals and 3 in intervals:
            score += 8   # Diminished fifth with minor third (dim, m7b5, dim7)
        elif 8 in intervals and 4 in intervals:
            score += 7   # Augmented fifth with major third

        if 4 in intervals:
            score += 5   # Major third
        if 3 in intervals:
            score += 5   # Minor third

        # Shell voicings (root + 3rd + 7th with omitted 5th) get strong functional weight
        if (3 in intervals or 4 in intervals) and (10 in intervals or 11 in intervals):
            score += 6
        if 10 in intervals:
            score += 4   # Minor seventh
        if 11 in intervals:
            score += 4   # Major seventh
        if 9 in intervals and 3 in intervals and 6 in intervals:
            score += 3   # Diminished seventh
        if 2 in intervals:
            score += 1   # Ninth
        if 5 in intervals:
            score += 1   # Fourth / eleventh
        if 9 in intervals:
            score += 1   # Sixth / thirteenth
        scores[r] = score
    return max(sorted(scores.keys()), key=lambda k: scores[k])


def format_chord_symbol(
    root_pc: int,
    quality: str,
    prefer_sharps: bool = False,
    root_name: Optional[str] = None,
) -> str:
    """Format a compact chord symbol (e.g., c, cm, g7, abmaj7)."""
    r_name = root_name.lower() if root_name else name_pitch(root_pc, prefer_sharps=prefer_sharps)
    if quality == "maj":
        return r_name
    if quality == "min":
        return f"{r_name}m"
    if quality == "7shell":
        return f"{r_name}7(no5)"
    if quality == "m7shell":
        return f"{r_name}m7(no5)"
    if quality == "maj7shell":
        return f"{r_name}maj7(no5)"
    return f"{r_name}{quality}"


def _count_double_accidentals(spelling: str) -> int:
    """Count pitch tokens containing double-sharps ('x'/'##') or double-flats (e.g. 'bbb', 'dbb')."""
    count = 0
    for tok in spelling.split():
        low = tok.strip().lower()
        if low.endswith("x") or low.endswith("##") or (len(low) >= 3 and low.endswith("bb")):
            count += 1
    return count


def _choose_clean_chord_root_name(
    root_pc: int,
    quality: str,
    prefer_sharps: bool,
    pcs: Optional[set[int]] = None,
) -> tuple[str, str]:
    """
    Pick a clean enharmonic root spelling that avoids unnecessary double-accidental
    chord spellings when a standard enharmonic root spells cleanly:
    - Prefer bb, eb, ab over a#, d#, g# for major/dominant/augmented/sus qualities.
    - Prefer f#, c#, g#, d# over gb, db, ab, eb for minor/diminished/half-diminished
      qualities whenever the sharp root produces fewer double accidentals.
    """
    r_name = name_pitch(root_pc, prefer_sharps=prefer_sharps)
    alt_name = name_pitch(root_pc, prefer_sharps=not prefer_sharps)
    spelling = spell_chord(r_name, quality, pcs)
    if alt_name == r_name:
        return r_name, spelling

    is_minor_or_dim = (
        (quality.startswith("m") and not quality.startswith("maj"))
        or quality in ("dim", "dim7")
    )
    is_major_or_dom = not is_minor_or_dim

    if prefer_sharps and is_major_or_dom and root_pc in (3, 8, 10):
        alt_spelling = spell_chord(alt_name, quality, pcs)
        if _count_double_accidentals(alt_spelling) < _count_double_accidentals(spelling):
            return alt_name, alt_spelling

    if (not prefer_sharps) and is_minor_or_dim and root_pc in (1, 3, 6, 8):
        alt_spelling = spell_chord(alt_name, quality, pcs)
        if _count_double_accidentals(alt_spelling) < _count_double_accidentals(spelling):
            return alt_name, alt_spelling

    return r_name, spelling


def identify_chord(
    pcs: set[int],
    preferred_root: Optional[int] = None,
    prefer_sharps: bool = False,
) -> dict:
    """
    Identify a pitch-class set as a named chord (root, quality, symbol, spelling).
    Checks exact matches in the expanded chord library first, then constructs
    an alteration-aware chord label (preserving b9, #9, #11, b13, 11, 13 tensions).
    """
    if not pcs:
        return {"root": 0, "quality": "maj", "symbol": "n.c.", "spelling": ""}

    norm_pcs = {p % 12 for p in pcs}
    if len(norm_pcs) == 1:
        r = next(iter(norm_pcs))
        r_name = name_pitch(r, prefer_sharps=prefer_sharps)
        return {"root": r, "quality": "single", "symbol": r_name, "spelling": r_name}

    inferred = (preferred_root % 12) if preferred_root is not None else infer_root(norm_pcs)

    # Check exact quality match on inferred root first, then other roots in pcs
    roots_to_try = [inferred] + [r for r in sorted(norm_pcs) if r != inferred]
    for r in roots_to_try:
        rel = frozenset((p - r) % 12 for p in norm_pcs)
        q_name = _INTERVAL_TO_QUALITY.get(rel)
        if q_name is not None:
            r_name, sp = _choose_clean_chord_root_name(r, q_name, prefer_sharps, norm_pcs)
            return {
                "root": r,
                "quality": q_name,
                "symbol": format_chord_symbol(r, q_name, root_name=r_name),
                "spelling": sp,
            }

    # Alteration-aware fallback on inferred root
    rel_set = {(p - inferred) % 12 for p in norm_pcs}
    used = {0}
    if 3 in rel_set and 4 not in rel_set:
        used.add(3)
        if 6 in rel_set and 7 not in rel_set:
            used.add(6)
            if 10 in rel_set:
                base_q = "m7b5"
                used.add(10)
            elif 9 in rel_set:
                base_q = "dim7"
                used.add(9)
            else:
                base_q = "dim"
        else:
            if 7 in rel_set:
                used.add(7)
            if 10 in rel_set:
                base_q = "m7"
                used.add(10)
            elif 11 in rel_set:
                base_q = "mmaj7"
                used.add(11)
            else:
                base_q = "min"
    elif 4 in rel_set:
        used.add(4)
        if 8 in rel_set and 7 not in rel_set:
            used.add(8)
            if 10 in rel_set:
                base_q = "aug7"
                used.add(10)
            elif 11 in rel_set:
                base_q = "augmaj7"
                used.add(11)
            else:
                base_q = "aug"
        else:
            if 7 in rel_set:
                used.add(7)
            if 11 in rel_set:
                base_q = "maj7"
                used.add(11)
            elif 10 in rel_set:
                base_q = "7"
                used.add(10)
            else:
                base_q = "maj"
    elif 5 in rel_set:
        used.add(5)
        if 7 in rel_set:
            used.add(7)
        if 10 in rel_set:
            base_q = "7sus4"
            used.add(10)
        else:
            base_q = "sus4"
    elif 2 in rel_set:
        used.add(2)
        if 7 in rel_set:
            used.add(7)
        base_q = "sus2"
    elif 7 in rel_set:
        used.add(7)
        base_q = "5"
    else:
        base_q = "cluster"

    extras = sorted(rel_set - used)
    ext_labels = {
        1: "b9",
        2: "9",
        3: "#9",
        5: "11",
        6: "#11",
        8: "b13",
        9: "13",
        10: "b7",
        11: "maj7",
    }
    ext_suffix = ""
    if extras and base_q != "cluster":
        mod_parts = []
        if 7 not in rel_set and base_q in ("maj", "min", "7", "maj7", "m7", "mmaj7"):
            mod_parts.append("no5")
        mod_parts.extend(ext_labels.get(iv, str(iv)) for iv in extras)
        ext_suffix = "(" + ",".join(mod_parts) + ")"

    r_name, _ = _choose_clean_chord_root_name(inferred, base_q, prefer_sharps, norm_pcs)
    if base_q == "5":
        symbol = f"{r_name}5{ext_suffix}"
    elif base_q == "cluster":
        symbol = f"{r_name}[{','.join(str(iv) for iv in sorted(rel_set))}]"
    else:
        symbol = f"{format_chord_symbol(inferred, base_q, root_name=r_name)}{ext_suffix}"

    # Spell fallback pitches relative to inferred root in tertian order instead of flat-only PC order
    ordered_ivs: list[tuple[int, int]] = [(0, 0)]
    if 4 in rel_set:
        ordered_ivs.append((4, 2))
        if 3 in rel_set:
            ordered_ivs.append((3, 1))  # #9
    elif 3 in rel_set:
        ordered_ivs.append((3, 2))
    else:
        if 2 in rel_set:
            ordered_ivs.append((2, 1))
        if 5 in rel_set:
            ordered_ivs.append((5, 3))

    if 7 in rel_set:
        ordered_ivs.append((7, 4))
    elif 6 in rel_set:
        ordered_ivs.append((6, 4))
    elif 8 in rel_set:
        ordered_ivs.append((8, 4))

    if 11 in rel_set:
        ordered_ivs.append((11, 6))
    if 10 in rel_set:
        ordered_ivs.append((10, 6))

    seen_ivs = {iv for iv, _ in ordered_ivs}
    for iv, deg in ((1, 1), (2, 1), (5, 3), (6, 3), (8, 5), (9, 5)):
        if iv in rel_set and iv not in seen_ivs:
            ordered_ivs.append((iv, deg))
            seen_ivs.add(iv)

    spelled_fallback = " ".join(
        get_spelled_pitch(r_name, deg, (inferred + iv) % 12) for iv, deg in ordered_ivs
    )

    return {
        "root": inferred,
        "quality": base_q,
        "symbol": symbol,
        "spelling": spelled_fallback,
    }


def parse_chord(s: str) -> set[int]:
    """Parse a space or comma separated chord string into a set of pitch classes."""
    if "," in s:
        tokens = [t for t in s.split(",") if t.strip()]
    else:
        tokens = s.split()
    if not tokens:
        raise ValueError("Empty chord string")
    return {parse_pitch_class(t) for t in tokens}


def parse_vamp(s: str) -> list[set[int]]:
    """Parse a vamp string (chords separated by '|') into a list of pitch class sets."""
    chunks = s.split("|") if "|" in s else s.split(",")
    vamp = [parse_chord(c.strip()) for c in chunks if c.strip()]
    if not vamp:
        raise ValueError("No chords found in vamp input")
    return vamp


def name_pitch_set(
    pcs: set[int],
    root_name: Optional[str] = None,
    quality: Optional[str] = None,
    prefer_sharps: bool = False,
) -> str:
    """Return a spelled or sorted string of pitch class names."""
    if root_name and quality:
        return spell_chord(root_name, quality, pcs)
    return " ".join(name_pitch(p % 12, prefer_sharps=prefer_sharps) for p in sorted(pcs))


def _pearson_corr_z(vec: list[float], zprof: tuple[float, ...]) -> float:
    """Compute Pearson correlation between a 12-PC histogram and a pre-zscored profile."""
    mean = sum(vec) / 12.0
    var = sum((v - mean) ** 2 for v in vec)
    if var <= 1e-12:
        return 0.0
    denom = math.sqrt(var)
    return sum(((vec[i] - mean) / denom) * zprof[i] for i in range(12))


def detect_key(
    pitches: list[int],
    weights: Optional[list[float]] = None,
    prefer_sharps_hint: Optional[bool] = None,
) -> list[dict]:
    """
    Detect the most likely key/scale from a sequence of pitches and optional duration weights.

    Combines:
    - Krumhansl-Schmuckler / modal tonal-hierarchy Pearson correlation (robust to chromatic passing tones)
    - Weighted diatonic pitch fit and scale coverage
    - Sequential leading-tone resolution (^7 -> ^1) and dominant-to-tonic (^5 -> ^1) motion
    - Tonic triad & phrase boundary confirmation
    """
    if not pitches:
        return []

    norm_pitches = [p % 12 for p in pitches]
    pc_hist = [0.0] * 12
    if weights and len(weights) == len(norm_pitches):
        for p, w in zip(norm_pitches, weights, strict=True):
            pc_hist[p] += max(0.0, float(w))
    else:
        for p in norm_pitches:
            pc_hist[p] += 1.0

    total_weight = sum(pc_hist) or 1.0
    unique_pcs = set(norm_pitches)
    first_pc = norm_pitches[0]
    last_pc = norm_pitches[-1]

    # Count sequential half-step upward resolutions (leading tone -> tonic) and P5/P4 resolutions
    lt_resolutions: dict[int, int] = {}
    dom_resolutions: dict[int, int] = {}
    for a, b in zip(norm_pitches, norm_pitches[1:], strict=False):
        interval = (b - a) % 12
        if interval == 1:
            lt_resolutions[b] = lt_resolutions.get(b, 0) + 1
        elif interval == 5:  # ^5 -> ^1
            dom_resolutions[b] = dom_resolutions.get(b, 0) + 1

    n_transitions = max(1, len(norm_pitches) - 1)
    results = []

    is_unique_open_collection = (
        len(norm_pitches) == len(unique_pcs)
        and len(norm_pitches) >= 3
        and first_pc != last_pc
        and lt_resolutions.get(last_pc, 0) == 0
    )

    for root, scale_name, scale_pcs, tonic_triad, rot_z, prior in _SCALE_TABLE:
        matches = unique_pcs & scale_pcs
        matched_weight = sum(pc_hist[p] for p in matches)
        in_scale_ratio = matched_weight / total_weight
        scale_coverage = len(matches) / len(scale_pcs)

        # Correlation mapped from [-1, 1] into [0, 1]
        corr = _pearson_corr_z(pc_hist, rot_z)
        corr_norm = 0.5 * (corr + 1.0)

        bonus = prior
        tonic_share = pc_hist[root] / total_weight
        bonus += 0.06 * tonic_share
        if root in unique_pcs:
            bonus += 0.015
        if is_unique_open_collection:
            # In an unrepeated pitch collection / ascending scale (e.g. "c d e f g a b"),
            # the opening pitch is the root/tonic rather than the final leading tone.
            if root == first_pc:
                bonus += 0.030
        else:
            if root == first_pc:
                bonus += 0.025
            if root == last_pc:
                bonus += 0.035
        if tonic_triad.issubset(unique_pcs):
            bonus += 0.025

        # Leading-tone resolution (^7 -> ^1) strongly favors keys with a half-step leading tone
        # (including natural_minor when raised ^7 appears as harmonic inflection)
        lt_count = lt_resolutions.get(root, 0)
        if lt_count > 0:
            has_lt = ((root - 1) % 12) in scale_pcs or scale_name == "natural_minor"
            if has_lt:
                bonus += min(0.06, 0.04 * (lt_count / n_transitions) + 0.02)
        dom_count = dom_resolutions.get(root, 0)
        if dom_count > 0 and ((root + 7) % 12) in scale_pcs:
            bonus += min(0.04, 0.03 * (dom_count / n_transitions) + 0.01)

        # Blend diatonic fit (55%), Krumhansl-Schmuckler correlation (35%), and coverage (10%)
        score = (0.55 * in_scale_ratio) + (0.35 * corr_norm) + (0.10 * scale_coverage) + bonus

        use_sharps = (
            prefer_sharps_hint
            if prefer_sharps_hint is not None
            else key_prefers_sharps(root, scale_name)
        )
        # Keep conventional flat spelling for keys like Bb, Eb, Ab, Db, F unless overridden
        if prefer_sharps_hint is None:
            use_sharps = key_prefers_sharps(root, scale_name)

        results.append({
            "root": root,
            "scale": scale_name,
            "score": round(score, 6),
            "correlation": round(corr, 4),
            "in_scale_ratio": in_scale_ratio,
            "name": f"{name_pitch(root, prefer_sharps=use_sharps)} {scale_name}",
        })

    # Deterministic, musically grounded sort: score -> correlation -> tonic weight -> major/minor prior
    return sorted(
        results,
        key=lambda x: (
            -x["score"],
            -x["correlation"],
            -pc_hist[x["root"]],
            0 if x["scale"] == "major" else (1 if x["scale"] == "natural_minor" else 2),
            x["root"],
        ),
    )


def get_diatonic_chords(
    root: int,
    scale_name: str,
    include_secondary: bool = False,
    include_sevenths: bool = False,
    prefer_sharps: Optional[bool] = None,
    root_name: Optional[str] = None,
) -> list[dict]:
    """
    Return diatonic triads (or 7th chords if include_sevenths=True) for a 7-note scale.
    If include_secondary is True, also adds V7/x secondary dominants.
    """
    try:
        scale_name = normalize_scale_name(scale_name)
    except ValueError:
        return []

    intervals = SCALES[scale_name]
    if len(intervals) != 7:
        return []

    if prefer_sharps is None:
        prefer_sharps = key_prefers_sharps(root, scale_name, root_name)
    resolved_root_name = (root_name or name_pitch(root, prefer_sharps=prefer_sharps)).lower()

    chords: list[dict[str, Any]] = []
    roman_base = ("I", "II", "III", "IV", "V", "VI", "VII")
    major_iv = SCALES["major"]

    for i in range(7):
        chord_root = (root + intervals[i]) % 12
        third_pc = (root + intervals[(i + 2) % 7]) % 12
        fifth_pc = (root + intervals[(i + 4) % 7]) % 12
        seventh_pc = (root + intervals[(i + 6) % 7]) % 12

        third_iv = (third_pc - chord_root) % 12
        fifth_iv = (fifth_pc - chord_root) % 12
        seventh_iv = (seventh_pc - chord_root) % 12

        if include_sevenths:
            pcs = {chord_root, third_pc, fifth_pc, seventh_pc}
            if third_iv == 4 and fifth_iv == 7 and seventh_iv == 11:
                quality = "maj7"
            elif third_iv == 4 and fifth_iv == 7 and seventh_iv == 10:
                quality = "7"
            elif third_iv == 3 and fifth_iv == 7 and seventh_iv == 10:
                quality = "m7"
            elif third_iv == 3 and fifth_iv == 7 and seventh_iv == 11:
                quality = "mmaj7"
            elif third_iv == 3 and fifth_iv == 6 and seventh_iv == 10:
                quality = "m7b5"
            elif third_iv == 3 and fifth_iv == 6 and seventh_iv == 9:
                quality = "dim7"
            elif third_iv == 4 and fifth_iv == 8 and seventh_iv == 11:
                quality = "augmaj7"
            elif third_iv == 4 and fifth_iv == 8 and seventh_iv == 10:
                quality = "aug7"
            else:
                quality = "maj7"
        else:
            pcs = {chord_root, third_pc, fifth_pc}
            if third_iv == 4 and fifth_iv == 7:
                quality = "maj"
            elif third_iv == 3 and fifth_iv == 7:
                quality = "min"
            elif third_iv == 3 and fifth_iv == 6:
                quality = "dim"
            elif third_iv == 4 and fifth_iv == 8:
                quality = "aug"
            else:
                quality = "maj"

        # Accidental prefix relative to major scale (except standard natural_minor convention)
        prefix = ""
        if scale_name not in ("major", "natural_minor"):
            diff = intervals[i] - major_iv[i]
            if diff == -1:
                prefix = "b"
            elif diff == 1:
                prefix = "#"

        r_num = roman_base[i]
        is_minor_or_dim = quality in ("min", "dim", "m7", "mmaj7", "m7b5", "dim7")
        if is_minor_or_dim:
            r_num = r_num.lower()
        base_triad_roman = prefix + r_num
        if quality == "dim":
            r_num += "°"
        elif quality == "dim7":
            r_num += "°7"
        elif quality == "m7b5":
            r_num += "ø7"
        elif quality in ("aug", "augmaj7", "aug7"):
            r_num += "+" + ("maj7" if quality == "augmaj7" else ("7" if quality == "aug7" else ""))
        elif quality in ("maj7", "7", "m7", "mmaj7"):
            r_num += "maj7" if quality in ("maj7", "mmaj7") else "7"

        label = prefix + r_num
        r_pitch_name = spell_in_key(chord_root, root, scale_name, root_name=resolved_root_name)
        chords.append({
            "roman": label,
            "triad_roman": base_triad_roman,
            "degree": i + 1,
            "root": chord_root,
            "root_name": r_pitch_name,
            "quality": quality,
            "name": format_chord_symbol(chord_root, quality, root_name=r_pitch_name),
            "pcs": pcs,
            "spelling": spell_chord(r_pitch_name, quality, pcs),
            "chromatic": False,
        })

    if include_secondary:
        base_len = len(chords)
        for i in range(1, base_len):
            if chords[i]["quality"] in ("dim", "aug", "dim7", "m7b5", "augmaj7", "aug7"):
                continue
            target_root = chords[i]["root"]
            target_root_name = chords[i]["root_name"]
            dom_root = (target_root + 7) % 12
            dom_name = get_spelled_pitch(target_root_name, 4, dom_root)
            if len(dom_name) > 2:  # Avoid double-accidental dominant roots like Fbb7
                dom_name = name_pitch(dom_root, prefer_sharps=prefer_sharps)
            dom_pcs = {(dom_root + iv) % 12 for iv in QUALITIES["7"]}
            chords.append({
                "roman": f"V7/{chords[i]['triad_roman']}",
                "degree": i + 1,
                "target_degree": i + 1,
                "root": dom_root,
                "root_name": dom_name,
                "quality": "7",
                "name": format_chord_symbol(dom_root, "7", root_name=dom_name),
                "pcs": dom_pcs,
                "spelling": spell_chord(dom_name, "7", dom_pcs),
                "chromatic": True,
            })

    return chords


# =============================================================================
# Functional Voice-Leading, Neo-Riemannian PLR Group, & Key-Signature Analysis
# =============================================================================

# Harmonic function profiles per scale degree (0-indexed) from Lenchitz (2017), p. 5:
# ^1 = T, ^2 = P, ^3 = T, ^4 = P, ^5 = D [T], ^6 = P [T], ^7 = D
DEGREE_FUNCTIONS: tuple[tuple[str, Optional[str], str], ...] = (
    ("T", None, "T"),       # ^1
    ("P", None, "P"),       # ^2
    ("T", None, "T"),       # ^3
    ("P", None, "P"),       # ^4
    ("D", "T",  "D [T]"),   # ^5
    ("P", "T",  "P [T]"),   # ^6
    ("D", None, "D"),       # ^7
)

# Mode-specific refinements where scale degrees carry genuinely different harmonic functions
_MODE_DEGREE_FUNCTIONS: dict[str, tuple[tuple[str, Optional[str], str], ...]] = {
    "major": DEGREE_FUNCTIONS,
    "natural_minor": DEGREE_FUNCTIONS,
    "harmonic_minor": DEGREE_FUNCTIONS,
    "melodic_minor": DEGREE_FUNCTIONS,
    "dorian": (
        ("T", None, "T"),
        ("P", None, "P"),
        ("T", None, "T"),
        ("P", None, "P"),
        ("D", "T",  "D [T]"),
        ("P", None, "P"),       # raised ^6 (IV major color)
        ("D", "P",  "D [P]"),   # subtonic b7
    ),
    "phrygian": (
        ("T", None, "T"),
        ("D", "P",  "D [P]"),   # b2 upper leading tone to ^1
        ("T", None, "T"),
        ("P", None, "P"),
        ("D", "T",  "D [T]"),
        ("P", None, "P"),
        ("D", None, "D"),
    ),
    "lydian": (
        ("T", None, "T"),
        ("P", "D",  "P [D]"),   # II major (V/V color)
        ("T", None, "T"),
        ("D", "P",  "D [P]"),   # #4 leading to ^5
        ("D", "T",  "D [T]"),
        ("P", "T",  "P [T]"),
        ("D", None, "D"),
    ),
    "mixolydian": (
        ("T", None, "T"),
        ("P", None, "P"),
        ("T", None, "T"),
        ("P", None, "P"),
        ("D", "T",  "D [T]"),
        ("P", "T",  "P [T]"),
        ("D", "P",  "D [P]"),   # b7 subtonic
    ),
    "locrian": (
        ("T", None, "T"),
        ("D", "P",  "D [P]"),   # b2
        ("T", None, "T"),
        ("P", None, "P"),
        ("D", None, "D"),       # b5 tritone instability (not tonic!)
        ("P", None, "P"),
        ("D", None, "D"),
    ),
}


def get_pitch_function_map(root: int, scale_name: str, root_name: Optional[str] = None) -> dict[int, dict]:
    """
    Map each pitch class in a key/scale to its scale degree, spelling, and harmonic function.
    For non-7-note scales (pentatonic, blues, whole-tone), assigns scale-relative labels honestly
    instead of blindly falling back to major.
    """
    scale_name = normalize_scale_name(scale_name)
    intervals = SCALES[scale_name]
    prefer_sharps = key_prefers_sharps(root, scale_name, root_name)
    r_name = (root_name or name_pitch(root, prefer_sharps=prefer_sharps)).lower()

    out: dict[int, dict] = {}
    if len(intervals) == 7:
        func_profile = _MODE_DEGREE_FUNCTIONS.get(scale_name, DEGREE_FUNCTIONS)
        for deg_idx, iv in enumerate(intervals):
            pc = (root + iv) % 12
            primary, secondary, detailed = func_profile[deg_idx]
            out[pc] = {
                "degree": deg_idx + 1,
                "primary": primary,
                "secondary": secondary,
                "detailed": detailed,
                "pitch": get_spelled_pitch(r_name, deg_idx, pc),
            }
    else:
        for deg_idx, iv in enumerate(intervals):
            pc = (root + iv) % 12
            if iv == 0:
                primary, secondary, detailed = ("T", None, "T")
            elif iv in (3, 4):
                primary, secondary, detailed = ("T", None, "T")
            elif iv == 7:
                primary, secondary, detailed = ("D", "T", "D [T]")
            elif iv in (5, 9, 2):
                primary, secondary, detailed = ("P", None, "P")
            else:
                primary, secondary, detailed = ("D", None, "D")
            out[pc] = {
                "degree": deg_idx + 1,
                "primary": primary,
                "secondary": secondary,
                "detailed": detailed,
                "pitch": name_pitch(pc, prefer_sharps=prefer_sharps),
            }
    return out


# Backward-compatible private alias
_get_pitch_function_map = get_pitch_function_map


def apply_plr(root: int, is_minor: bool, word: str) -> tuple[int, bool]:
    """
    Apply a Neo-Riemannian PLR word left-to-right (Lewin/Cohn/Hook convention)
    to a major (is_minor=False) or minor (is_minor=True) triad/key.
    """
    r = root % 12
    m = bool(is_minor)
    for op in word.upper():
        if op == "P":
            m = not m
        elif op == "R":
            r = (r + 3) % 12 if m else (r - 3) % 12
            m = not m
        elif op == "L":
            r = (r - 4) % 12 if m else (r + 4) % 12
            m = not m
        elif op in ("I", " "):
            continue
        else:
            raise ValueError(f"Unknown Neo-Riemannian operator: {op!r}")
    return r, m


# Precompute exact shortest PLR word for every (start_is_minor, root_diff, end_is_minor)
# using BFS on the 24-element dihedral group D_12 = <P, L, R>.
_PLR_NAMES: dict[str, str] = {
    "I":    "same key",
    "P":    "parallel",
    "R":    "relative",
    "L":    "leading-tone exchange",
    "PL":   "chromatic mediant, bVI",
    "LP":   "chromatic mediant, III",
    "PR":   "chromatic mediant, bIII",
    "RP":   "chromatic mediant, VI",
    "LR":   "dominant / +1 fifth",
    "RL":   "subdominant / -1 fifth",
    "PLP":  "hexatonic pole",
    "PRP":  "tritone-axis exchange",
    "LPR":  "slide",
    "RLP":  "nebenverwandt",
    "LRL":  "stepwise chromatic exchange",
    "RLR":  "supertonic/subtonic exchange",
    "LRLR": "whole-step sharpward, +2 fifths",
    "RLRL": "whole-step flatward, -2 fifths",
    "PRPR": "tritone transposition, ±6 fifths",
    "PLRL": "flatward mediant-fifth compound",
    "LPLR": "sharpward mediant-fifth compound",
    "PRLP": "dominant-parallel compound",
    "RPLR": "subdominant-parallel compound",
    "PLPR": "hexatonic-relative compound",
}


def _build_plr_table() -> dict[tuple[bool, int, bool], str]:
    """BFS over <P, L, R> to guarantee exact canonical words for all 24 group elements."""
    table: dict[tuple[bool, int, bool], str] = {}
    # Preferred canonical names for well-known involutions/compounds of length 3-4
    preferred_words = [
        "I",
        "P", "L", "R",
        "PL", "LP", "PR", "RP", "LR", "RL",
        "PLP", "PRP", "LPR", "RLP", "LRL", "RLR",
        "PRPR", "LRLR", "RLRL", "PLPR", "LPLR", "PLRL", "PRLP", "RPLR",
    ]
    for start_minor in (False, True):
        # Seed canonical preferences first
        seen: dict[tuple[int, bool], str] = {}
        for word in preferred_words:
            target = apply_plr(0, start_minor, word)
            if target not in seen:
                seen[target] = word
        # Complete via BFS if any of the 24 states wasn't hit yet
        q: deque[tuple[tuple[int, bool], str]] = deque([((0, start_minor), "")])
        while len(seen) < 24 and q:
            (r, m), w = q.popleft()
            for op in ("P", "L", "R"):
                nxt = apply_plr(r, m, op)
                nw = w + op
                if nxt not in seen:
                    seen[nxt] = nw
                if len(nw) < 6:
                    q.append((nxt, nw))
        for (diff, end_minor), word in seen.items():
            table[(start_minor, diff, end_minor)] = word
    return table


_PLR_TABLE = _build_plr_table()


# Mode-specific PLR overrides for Riemannian dualism (L/R invert direction on minor triads)
_PLR_MINOR_NAMES: dict[str, str] = {
    "PL":   "chromatic mediant, #iii",
    "LP":   "chromatic mediant, bvi",
    "PR":   "chromatic mediant, vi",
    "RP":   "chromatic mediant, biii",
    "LR":   "subdominant / -1 fifth",
    "RL":   "dominant / +1 fifth",
    "LRLR": "whole-step flatward, -2 fifths",
    "RLRL": "whole-step sharpward, +2 fifths",
    "PLRL": "sharpward mediant-fifth compound",
    "LPLR": "flatward mediant-fifth compound",
    "PRLP": "subdominant-parallel compound",
    "RPLR": "dominant-parallel compound",
}


def classify_plr_transformation(
    s_root: int,
    s_is_minor: bool,
    e_root: int,
    e_is_minor: bool,
) -> dict:
    """
    Classify the exact Neo-Riemannian PLR transformation between any two major/minor keys.
    Returns {'word': str, 'label': str, 'description': str, 'involution': bool}.
    """
    diff = (e_root - s_root) % 12
    word = _PLR_TABLE[(bool(s_is_minor), diff, bool(e_is_minor))]
    if s_is_minor and word in _PLR_MINOR_NAMES:
        desc = _PLR_MINOR_NAMES[word]
    else:
        desc = _PLR_NAMES.get(word, "compound PLR")
    # Check involution property: applying word twice returns to start
    r1, m1 = apply_plr(s_root, s_is_minor, word)
    r2, m2 = apply_plr(r1, m1, word)
    is_inv = (r2 == s_root % 12) and (m2 == bool(s_is_minor))
    return {
        "word": word,
        "description": desc,
        "label": f"{word}: {desc}",
        "involution": is_inv,
    }


def _classify_key_transformation(
    s_root: int,
    s_is_minor: bool,
    e_root: int,
    e_is_minor: bool,
) -> Optional[str]:
    """Backward-compatible wrapper returning a human-readable PLR transformation label."""
    info = classify_plr_transformation(s_root, s_is_minor, e_root, e_is_minor)
    return info["label"]


def key_signature_fifths(root: int, scale_name: str = "major", root_name: Optional[str] = None) -> Optional[int]:
    """
    Return the position of a diatonic key on the circle of fifths (number of sharps > 0,
    number of flats < 0, C major / a minor = 0). Returns None for non-diatonic scales.
    """
    s_norm = normalize_scale_name(scale_name)
    rel_offset = _MODE_TO_RELATIVE_MAJOR_OFFSET.get(s_norm)
    if rel_offset is None:
        return None
    rel_major = (root + rel_offset) % 12
    # Fifths index in [0..11]: C=0, G=1, D=2, A=3, E=4, B=5, F#/Gb=6, Db=7(-5), Ab=8(-4), Eb=9(-3), Bb=10(-2), F=11(-1)
    idx = (rel_major * 7) % 12
    pos = idx if idx <= 6 else idx - 12
    # Respect explicit flat/sharp spelling on enharmonic seam (F#/Gb, C#/Db, B/Cb)
    if root_name:
        r_low = root_name.strip().lower()
        if pos == 6 and "b" in r_low[1:]:
            pos = -6
        elif pos == -5 and "#" in r_low:
            pos = 7
        elif pos == 5 and "b" in r_low[1:]:
            pos = -7
    return pos


def key_signature_delta(
    s_root: int,
    s_scale: str,
    e_root: int,
    e_scale: str,
    s_root_name: Optional[str] = None,
    e_root_name: Optional[str] = None,
) -> Optional[dict]:
    """
    Compute Hook key-signature transformation delta along the circle of fifths.
    Returns {'start_fifths': int, 'end_fifths': int, 'signed_delta': int, 'minimal_delta': int, 'distance': int}.
    """
    p1 = key_signature_fifths(s_root, s_scale, s_root_name)
    p2 = key_signature_fifths(e_root, e_scale, e_root_name)
    if p1 is None or p2 is None:
        return None
    raw_delta = p2 - p1
    # Fold into [-6, +6] for minimal enharmonic fifths move
    min_delta = ((raw_delta + 6) % 12) - 6
    if min_delta == -6 and raw_delta > 0:
        min_delta = 6
    return {
        "start_fifths": p1,
        "end_fifths": p2,
        "signed_delta": raw_delta,
        "minimal_delta": min_delta,
        "distance": abs(min_delta),
    }


def _describe_functional_exchange(common_tones: list[dict], preserved: int, sec_overlap: int) -> str:
    """Classify the pattern of functional shifts among shared pitch classes (Lenchitz 2017)."""
    n = len(common_tones)
    if n == 0:
        return "disjoint collections"
    if n == 7 and preserved == 7:
        return "identical collection and functions"
    if n == 7:
        return "modal relabeling, full diatonic overlap"
    if n == 6:
        return "cyclic functional rotation, adjacent fifths"
    if n <= 2:
        pairs = [(ct["func_start_primary"], ct["func_end_primary"]) for ct in common_tones]
        if preserved == 0 and n == 2 and pairs[0] == (pairs[1][1], pairs[1][0]):
            return "reciprocal functional exchange"
        if preserved == 0:
            return "unequal functional exchange"
        return "partial functional retention across minimal overlap"
    if preserved >= n - 1:
        return "high functional stability"
    return "mixed functional shift"


def suggest_modulation(
    start_key: dict,
    end_key: dict,
    picardy_third: bool = False,
    include_harmonic_minor: bool = False,
) -> dict:
    """
    Analyze harmonic voice-leading and modulation paths between two keys:
    - Diatonic pivot chords (plus optional harmonic-minor / Picardy-third pivots)
    - Dominant (V7), Tritone-Sub (bII7), and enharmonic diminished-7th (vii°7) approaches
    - Dual-spelled common-tone functional voice-leading (T / P / D, Lenchitz 2017)
    - Exact 24-element Neo-Riemannian PLR word & Hook key-signature delta (Δ#)
    - Quantitative smoothness score & exchange classification
    """
    s_scale = normalize_scale_name(start_key.get("scale", "major"))
    e_scale = normalize_scale_name(end_key.get("scale", "major"))
    s_root = start_key["root"] % 12
    e_root = end_key["root"] % 12

    s_root_name = start_key.get("root_name")
    e_root_name = end_key.get("root_name")
    s_sharps = key_prefers_sharps(s_root, s_scale, s_root_name)
    e_sharps = key_prefers_sharps(e_root, e_scale, e_root_name)

    start_chords = get_diatonic_chords(s_root, s_scale, prefer_sharps=s_sharps, root_name=s_root_name)
    end_chords = get_diatonic_chords(e_root, e_scale, prefer_sharps=e_sharps, root_name=e_root_name)

    pivots = []
    for sc in start_chords:
        for ec in end_chords:
            if sc["pcs"] == ec["pcs"]:
                pivots.append({
                    "name": sc["name"],
                    "roman_start": sc["roman"],
                    "roman_end": ec["roman"],
                })

    target_v7_root = (e_root + 7) % 12
    target_v7_pcs = {(target_v7_root + iv) % 12 for iv in QUALITIES["7"]}
    tritone_sub_root = (target_v7_root + 6) % 12
    tritone_sub_pcs = {(tritone_sub_root + iv) % 12 for iv in QUALITIES["7"]}

    # Functional voice-leading of shared diatonic pitches
    s_funcs = get_pitch_function_map(s_root, s_scale, s_root_name)
    e_funcs = get_pitch_function_map(e_root, e_scale, e_root_name)
    shared_pcs = sorted(set(s_funcs.keys()) & set(e_funcs.keys()))

    # Optional Picardy-third (#3 of a minor start key) and harmonic-minor leading tone (#7)
    s_is_minor = 3 in SCALES[s_scale] and 4 not in SCALES[s_scale]
    e_is_minor = 3 in SCALES[e_scale] and 4 not in SCALES[e_scale]

    extra_common_tones: list[dict] = []
    if picardy_third and s_is_minor:
        picardy_pc = (s_root + 4) % 12
        if picardy_pc in e_funcs and picardy_pc not in shared_pcs:
            ef = e_funcs[picardy_pc]
            s_spell = get_spelled_pitch(
                (s_root_name or name_pitch(s_root, prefer_sharps=s_sharps)), 2, picardy_pc
            )
            p_s = format_pitch_display(s_spell)
            p_e = format_pitch_display(ef["pitch"])
            extra_common_tones.append({
                "pc": picardy_pc,
                "pitch": f"{p_s} -> {p_e}" if p_s != p_e else p_e,
                "pitch_start": p_s,
                "pitch_end": p_e,
                "source": "Picardy third (#3)",
                "degree_start": "#3",
                "degree_end": ef["degree"],
                "func_start": "T (Picardy)",
                "func_end": ef["detailed"],
                "func_start_primary": "T",
                "func_end_primary": ef["primary"],
                "shift": f"T -> {ef['primary']}",
                "preserved": ef["primary"] == "T",
                "secondary_overlap": ef["secondary"] == "T",
            })

    if include_harmonic_minor:
        if s_is_minor:
            lt_s = (s_root + 11) % 12
            if lt_s in e_funcs and lt_s not in shared_pcs:
                ef = e_funcs[lt_s]
                s_spell = get_spelled_pitch(
                    (s_root_name or name_pitch(s_root, prefer_sharps=s_sharps)), 6, lt_s
                )
                p_s = format_pitch_display(s_spell)
                p_e = format_pitch_display(ef["pitch"])
                extra_common_tones.append({
                    "pc": lt_s,
                    "pitch": f"{p_s} -> {p_e}" if p_s != p_e else p_e,
                    "pitch_start": p_s,
                    "pitch_end": p_e,
                    "source": "harmonic minor leading tone (#7)",
                    "degree_start": "#7",
                    "degree_end": ef["degree"],
                    "func_start": "D (harm. minor)",
                    "func_end": ef["detailed"],
                    "func_start_primary": "D",
                    "func_end_primary": ef["primary"],
                    "shift": f"D -> {ef['primary']}",
                    "preserved": ef["primary"] == "D",
                    "secondary_overlap": ef["secondary"] == "D",
                })
        if e_is_minor:
            lt_e = (e_root + 11) % 12
            if lt_e in s_funcs and lt_e not in shared_pcs:
                sf = s_funcs[lt_e]
                e_spell = get_spelled_pitch(
                    (e_root_name or name_pitch(e_root, prefer_sharps=e_sharps)), 6, lt_e
                )
                p_s = format_pitch_display(sf["pitch"])
                p_e = format_pitch_display(e_spell)
                extra_common_tones.append({
                    "pc": lt_e,
                    "pitch": f"{p_s} -> {p_e}" if p_s != p_e else p_e,
                    "pitch_start": p_s,
                    "pitch_end": p_e,
                    "source": "target harmonic minor leading tone (#7)",
                    "degree_start": sf["degree"],
                    "degree_end": "#7",
                    "func_start": sf["detailed"],
                    "func_end": "D (harm. minor)",
                    "func_start_primary": sf["primary"],
                    "func_end_primary": "D",
                    "shift": f"{sf['primary']} -> D",
                    "preserved": sf["primary"] == "D",
                    "secondary_overlap": sf["secondary"] == "D",
                })

    common_tones = []
    preserved_count = 0
    secondary_overlap_count = 0
    for pc in shared_pcs:
        sf = s_funcs[pc]
        ef = e_funcs[pc]
        same_func = sf["primary"] == ef["primary"]
        sec_overlap = (not same_func) and (
            sf["primary"] == ef["secondary"]
            or ef["primary"] == sf["secondary"]
            or (sf["secondary"] is not None and sf["secondary"] == ef["secondary"])
        )
        if same_func:
            preserved_count += 1
        elif sec_overlap:
            secondary_overlap_count += 1

        p_start = format_pitch_display(sf["pitch"])
        p_end = format_pitch_display(ef["pitch"])
        enharmonic = p_start != p_end
        display_pitch = f"{p_start} -> {p_end}" if enharmonic else p_start

        common_tones.append({
            "pc": pc,
            "pitch": display_pitch,
            "pitch_start": p_start,
            "pitch_end": p_end,
            "enharmonic_respelling": enharmonic,
            "degree_start": sf["degree"],
            "degree_end": ef["degree"],
            "func_start": sf["detailed"],
            "func_end": ef["detailed"],
            "func_start_primary": sf["primary"],
            "func_end_primary": ef["primary"],
            "shift": f"{sf['primary']} -> {ef['primary']}",
            "preserved": same_func,
            "secondary_overlap": sec_overlap,
        })

    # Detect tritone pairs among common tones (Example 5, p. 8-10: C & Gb/F# in bb m -> G M)
    shared_tritones = []
    for i in range(len(common_tones)):
        for j in range(i + 1, len(common_tones)):
            if (common_tones[i]["pc"] - common_tones[j]["pc"]) % 12 == 6:
                shared_tritones.append((common_tones[i]["pitch"], common_tones[j]["pitch"]))

    # Detect enharmonic vii°7 pivot (leading-tone dim7 of start key == leading-tone dim7 of end key)
    # Only meaningful between distinct tonics in tonal major/minor keys (not same tonic or Phrygian/Locrian)
    _tonal_scales = ("major", "natural_minor", "harmonic_minor", "melodic_minor")
    dim7_pivot = None
    if s_root != e_root and s_scale in _tonal_scales and e_scale in _tonal_scales:
        s_vii_dim7 = {(s_root + 11 + iv) % 12 for iv in QUALITIES["dim7"]}
        e_vii_dim7 = {(e_root + 11 + iv) % 12 for iv in QUALITIES["dim7"]}
        if s_vii_dim7 == e_vii_dim7:
            s_lt_name = get_spelled_pitch(s_root_name or name_pitch(s_root, prefer_sharps=s_sharps), 6, (s_root + 11) % 12)
            e_lt_name = get_spelled_pitch(e_root_name or name_pitch(e_root, prefer_sharps=e_sharps), 6, (e_root + 11) % 12)
            dim7_pivot = {
                "pcs": s_vii_dim7,
                "start_name": f"{s_lt_name}dim7",
                "end_name": f"{e_lt_name}dim7",
                "start_spelling": spell_chord(s_lt_name, "dim7", s_vii_dim7),
                "end_spelling": spell_chord(e_lt_name, "dim7", e_vii_dim7),
            }

    # Exact Neo-Riemannian PLR transformation (for major/minor keys)
    plr_info = None
    if s_scale in ("major", "natural_minor", "harmonic_minor", "melodic_minor") and e_scale in (
        "major", "natural_minor", "harmonic_minor", "melodic_minor"
    ):
        plr_info = classify_plr_transformation(s_root, s_is_minor, e_root, e_is_minor)

    fifths_info = key_signature_delta(s_root, s_scale, e_root, e_scale, s_root_name, e_root_name)
    exchange_type = _describe_functional_exchange(common_tones, preserved_count, secondary_overlap_count)

    # Quantitative smoothness index in [0.0, 1.0]:
    # 70% common-tone overlap + 30% functional continuity (1.0 per primary preserved, 0.5 per secondary overlap)
    total_scale_size = max(len(SCALES[s_scale]), len(SCALES[e_scale]), 1)
    effective_ct = len(common_tones) + len(extra_common_tones)
    effective_preserved = preserved_count + sum(1 for x in extra_common_tones if x["preserved"])
    effective_sec = secondary_overlap_count + sum(1 for x in extra_common_tones if x["secondary_overlap"])
    func_continuity = min(effective_preserved + 0.5 * effective_sec, total_scale_size) / total_scale_size
    smoothness_score = round(
        (0.70 * min(effective_ct, total_scale_size) / total_scale_size)
        + (0.30 * func_continuity),
        4,
    )

    if effective_ct >= 6:
        smoothness = f"maximally smooth; {exchange_type}"
    elif len(common_tones) <= 2 and extra_common_tones:
        clean_sources = [x["source"].replace(" (#3)", "").replace(" (#7)", "") for x in extra_common_tones]
        smoothness = f"bridged minimal overlap via {', '.join(clean_sources)}"
    elif effective_ct >= 4:
        smoothness = f"moderately smooth; {exchange_type}"
    elif len(common_tones) <= 2:
        smoothness = f"minimally smooth; {exchange_type}"
    else:
        smoothness = f"distant / chromatic; {exchange_type}"

    if plr_info:
        smoothness = f"{smoothness}; {plr_info['label']}"

    v7_root_name = name_pitch(target_v7_root, prefer_sharps=e_sharps)
    tt_root_name = name_pitch(tritone_sub_root, prefer_sharps=False)

    return {
        "start_key": start_key.get("name") or f"{name_pitch(s_root, s_sharps)} {s_scale}",
        "end_key": end_key.get("name") or f"{name_pitch(e_root, e_sharps)} {e_scale}",
        "pivots": pivots,
        "target_v7": {
            "name": f"{v7_root_name}7",
            "root": target_v7_root,
            "pcs": target_v7_pcs,
            "spelling": spell_chord(v7_root_name, "7", target_v7_pcs),
        },
        "tritone_sub_v7": {
            "name": f"{tt_root_name}7",
            "root": tritone_sub_root,
            "pcs": tritone_sub_pcs,
            "spelling": spell_chord(tt_root_name, "7", tritone_sub_pcs),
        },
        "dim7_pivot": dim7_pivot,
        "shared_tritones": shared_tritones,
        "common_tones": common_tones,
        "extra_common_tones": extra_common_tones,
        "common_tone_count": len(common_tones),
        "primary_preserved": preserved_count,
        "secondary_overlap": secondary_overlap_count,
        "exchange_type": exchange_type,
        "smoothness_score": smoothness_score,
        "smoothness": smoothness,
        "plr": plr_info,
        "transformation": plr_info["label"] if plr_info else None,
        "fifths": fifths_info,
    }


def rank_all_modulations(start_key: dict) -> list[dict]:
    """
    Exhaustively rank all 24 major and minor keys by functional voice-leading smoothness
    from start_key (reproducing the exhaustive comparison in Lenchitz 2017, p. 6 fn.).
    Sorted from least smooth (minimally smooth) to most smooth (maximally smooth).
    """
    rows = []
    for mode in ("major", "natural_minor"):
        for r in range(12):
            sharps = key_prefers_sharps(r, mode)
            r_name = name_pitch(r, prefer_sharps=sharps)
            disp_mode = "minor" if mode == "natural_minor" else "major"
            target = {
                "root": r,
                "root_name": r_name,
                "scale": mode,
                "name": f"{format_pitch_display(r_name) if mode == 'major' else r_name} {disp_mode}",
            }
            res = suggest_modulation(start_key, target)
            rows.append({
                "target": target["name"],
                "root": r,
                "scale": mode,
                "common_tones": res["common_tone_count"],
                "primary_preserved": res["primary_preserved"],
                "secondary_overlap": res["secondary_overlap"],
                "smoothness_score": res["smoothness_score"],
                "plr_word": res["plr"]["word"] if res["plr"] else "",
                "fifths_delta": res["fifths"]["minimal_delta"] if res["fifths"] else None,
                "exchange_type": res["exchange_type"],
            })
    return sorted(
        rows,
        key=lambda x: (
            x["common_tones"],
            x["primary_preserved"],
            x["secondary_overlap"],
            x["smoothness_score"],
            x["scale"],
            x["root"],
        ),
    )


# =============================================================================
# Viterbi Dynamic-Programming Harmonization
# =============================================================================

def _chord_function_group(chord: dict) -> str:
    """Classify a chord into T, P, D, or SecDom harmonic function."""
    roman = chord.get("roman", "")
    if roman.startswith("V7/") or roman.startswith("bII7/"):
        return "D"
    deg = chord.get("degree", 1)
    if deg in (1, 3, 6):
        return "T"
    if deg in (2, 4):
        return "P"
    return "D"


def _build_harmonization_palette(
    root: int,
    scale_name: str,
    prefer_sharps: bool,
    include_sevenths: bool = False,
    root_name: Optional[str] = None,
) -> list[dict]:
    """
    Build a functional chord palette for harmonization:
    - Diatonic triads (or 7th chords)
    - In minor keys: harmonic-minor V, V7, vii°
    - Chromatic color chords (secondary dominants V7/x, modal mixture, Neapolitan bII) marked
      chromatic=True so they activate cleanly for chromatic melody tones without cluttering
      diatonic passages.
    """
    resolved_root_name = (root_name or name_pitch(root, prefer_sharps=prefer_sharps)).lower()
    palette = get_diatonic_chords(
        root,
        scale_name,
        include_secondary=True,
        include_sevenths=include_sevenths,
        prefer_sharps=prefer_sharps,
        root_name=resolved_root_name,
    )
    if not palette:
        palette = get_diatonic_chords(
            root,
            "major",
            include_secondary=True,
            include_sevenths=include_sevenths,
            prefer_sharps=prefer_sharps,
            root_name=resolved_root_name,
        )

    existing_keys = {(c["roman"], frozenset(c["pcs"])) for c in palette}

    def _add(chord: dict) -> None:
        k = (chord["roman"], frozenset(chord["pcs"]))
        if k not in existing_keys:
            existing_keys.add(k)
            palette.append(chord)

    # In natural minor, ensure harmonic-minor V (and V7) & vii° are first-class cadential options
    if scale_name == "natural_minor":
        dom_root = (root + 7) % 12
        dom_name = get_spelled_pitch(resolved_root_name, 4, dom_root)
        if len(dom_name) > 2:
            dom_name = name_pitch(dom_root, prefer_sharps=prefer_sharps)
        v_q = "7" if include_sevenths else "maj"
        v_pcs = {(dom_root + iv) % 12 for iv in QUALITIES[v_q]}
        _add({
            "roman": "V7" if include_sevenths else "V",
            "degree": 5,
            "root": dom_root,
            "root_name": dom_name,
            "quality": v_q,
            "name": format_chord_symbol(dom_root, v_q, root_name=dom_name),
            "pcs": v_pcs,
            "spelling": spell_chord(dom_name, v_q, v_pcs),
            "chromatic": False,
        })
        lt_root = (root + 11) % 12
        lt_name = get_spelled_pitch(resolved_root_name, 6, lt_root)
        if len(lt_name) > 2:
            lt_name = name_pitch(lt_root, prefer_sharps=prefer_sharps)
        lt_q = "dim7" if include_sevenths else "dim"
        lt_pcs = {(lt_root + iv) % 12 for iv in QUALITIES[lt_q]}
        _add({
            "roman": "vii°7" if include_sevenths else "vii°",
            "degree": 7,
            "root": lt_root,
            "root_name": lt_name,
            "quality": lt_q,
            "name": format_chord_symbol(lt_root, lt_q, root_name=lt_name),
            "pcs": lt_pcs,
            "spelling": spell_chord(lt_name, lt_q, lt_pcs),
            "chromatic": False,
        })

    # Modal mixture & Neapolitan chords for major keys (iv, bVI, bVII, bIII, bII)
    if scale_name == "major":
        borrow_specs = [
            ("bII", 2, 1, (root + 1) % 12, "maj"),
            ("iv", 4, 3, (root + 5) % 12, "min"),
            ("bVI", 6, 5, (root + 8) % 12, "maj"),
            ("bVII", 7, 6, (root + 10) % 12, "maj"),
            ("bIII", 3, 2, (root + 3) % 12, "maj"),
        ]
        for rom, deg, deg_off, r_pc, q in borrow_specs:
            r_nm = get_spelled_pitch(resolved_root_name, deg_off, r_pc)
            if len(r_nm) > 2:
                r_nm = name_pitch(r_pc, prefer_sharps=False)
            c_pcs = {(r_pc + iv) % 12 for iv in QUALITIES[q]}
            _add({
                "roman": rom,
                "degree": deg,
                "root": r_pc,
                "root_name": r_nm,
                "quality": q,
                "name": format_chord_symbol(r_pc, q, root_name=r_nm),
                "pcs": c_pcs,
                "spelling": spell_chord(r_nm, q, c_pcs),
                "chromatic": True,
            })

    return palette


def harmonize(
    melody_notes: list[dict],
    include_sevenths: bool = False,
    key: Optional[str] = None,
) -> list[dict]:
    """
    Generate a globally optimal functional harmonization using Viterbi dynamic programming.

    - Holds chords cleanly across sub-beat arpeggios/runs while advancing at beat boundaries and cadences.
    - Uses secondary dominants (V7/x) and modal mixture for chromatic melody notes.
    - Enforces functional syntax (T -> P -> D -> T), descending-5th root motion, and
      authentic cadences (V -> I / V -> i), while penalizing retrogressions (V -> IV, V -> ii).
    - Spells melody notes consistently with the harmonizing chord and key.
    """
    if not melody_notes:
        return []

    pcs = [n["pc"] % 12 for n in melody_notes]
    weights = [max(0.01, float(n.get("duration", 1.0))) for n in melody_notes]

    if key:
        best_key = parse_key_string(key)
        prefer_sharps = key_prefers_sharps(best_key["root"], best_key["scale"], best_key.get("root_name"))
    else:
        raw_names = [str(n.get("name", "")) for n in melody_notes]
        pref_hint = detect_enharmonic_preference(raw_names)
        best_keys = detect_key(pcs, weights=weights, prefer_sharps_hint=pref_hint)
        if not best_keys:
            return []
        best_key = next(
            (k for k in best_keys if len(SCALES.get(k["scale"], ())) == 7),
            best_keys[0],
        )
        root_tok = best_key["name"].split()[0]
        # Auto-detected harmonic_minor harmonizes cleanly in natural_minor, whose palette
        # already includes harmonic-minor V/V7 and vii°/vii°7 without forcing tonic mmaj7.
        if best_key["scale"] == "harmonic_minor":
            best_key = {
                **best_key,
                "scale": "natural_minor",
                "name": f"{root_tok} minor",
                "root_name": root_tok.lower(),
            }
        else:
            best_key = {
                **best_key,
                "root_name": root_tok.lower(),
            }
        prefer_sharps = key_prefers_sharps(best_key["root"], best_key["scale"], best_key.get("root_name"))

    if include_sevenths:
        triad_palette = _build_harmonization_palette(
            best_key["root"],
            best_key["scale"],
            prefer_sharps=prefer_sharps,
            include_sevenths=False,
            root_name=best_key.get("root_name"),
        )
        seventh_palette = _build_harmonization_palette(
            best_key["root"],
            best_key["scale"],
            prefer_sharps=prefer_sharps,
            include_sevenths=True,
            root_name=best_key.get("root_name"),
        )
        seen_pal: set[tuple[str, frozenset[int]]] = set()
        palette = []
        for c in triad_palette + seventh_palette:
            pk = (c["roman"], frozenset(c["pcs"]))
            if pk not in seen_pal:
                seen_pal.add(pk)
                palette.append({
                    **c,
                    "is_seventh": len(c["pcs"]) >= 4 and not c["roman"].startswith("V7/"),
                })
    else:
        palette = [
            {**c, "is_seventh": False}
            for c in _build_harmonization_palette(
                best_key["root"],
                best_key["scale"],
                prefer_sharps=prefer_sharps,
                include_sevenths=False,
                root_name=best_key.get("root_name"),
            )
        ]
    diatonic_only = [c for c in palette if not c.get("chromatic")]
    scale_pcs = {(best_key["root"] + iv) % 12 for iv in SCALES.get(best_key["scale"], SCALES["major"])}

    # Build candidate chord lists per note
    note_candidates: list[list[dict]] = []
    for note in melody_notes:
        npc = note["pc"] % 12
        dia_hits = [c for c in diatonic_only if npc in c["pcs"]]
        chrom_hits = [c for c in palette if c.get("chromatic") and npc in c["pcs"]]
        if dia_hits:
            cands = dia_hits + chrom_hits
        elif chrom_hits:
            # Chromatic melody tone: secondary dominants & borrowed chords rescue it!
            cands = chrom_hits
        else:
            cands = diatonic_only
        note_candidates.append(cands)

    total_notes = len(melody_notes)

    def emission_score(idx: int, c: dict) -> float:
        note = melody_notes[idx]
        npc = note["pc"] % 12
        deg = c["degree"]
        is_chrom = c.get("chromatic", False)
        is_7th = c.get("is_seventh", False)
        is_major_v_in_minor = best_key["scale"] == "natural_minor" and c["roman"] in ("V", "V7")
        s = 0.0

        # Chord-tone membership
        rel_iv = (npc - c["root"]) % 12
        if npc in c["pcs"]:
            if rel_iv == 0:
                s += 1.5
            elif rel_iv in (3, 4):
                s += 1.4
            elif rel_iv == 7:
                s += 1.0
            else:
                s += 0.9
        else:
            s -= 3.5

        # Chromatic chords rescue chromatic melody notes without cluttering purely diatonic passages
        if is_chrom:
            if npc not in scale_pcs:
                s += 1.8
            else:
                s -= 3.8

        # Musical seventh-chord placement when include_sevenths is enabled:
        # keep opening/closing tonic beats grounded on clean triads while welcoming V7,
        # predominant ii7/iiø7, and melody-motivated color 7ths on interior/cadential beats.
        if is_7th:
            melody_is_7th = rel_iv in (9, 10, 11) and npc in c["pcs"]
            if idx == 0 or (idx == total_notes - 1 and total_notes > 1):
                if not melody_is_7th:
                    s -= 1.2
            elif c["roman"] == "V7":
                s += 0.55 if (idx == total_notes - 2 or melody_is_7th) else 0.25
            elif c["roman"] == "vii°7":
                s += 0.30 if idx == total_notes - 2 else -0.35
            elif deg == 7:
                s -= 0.70
            elif deg == 2:
                s += 0.35 if melody_is_7th else 0.15
            elif melody_is_7th:
                s += 0.10
            else:
                s -= 0.45

        # Phrase position & cadential planning
        if idx == 0:
            if deg == 1 and not is_chrom:
                s += 4.5
            elif deg in (5, 6) and not is_chrom:
                s += 1.2
        elif idx == total_notes - 1 and total_notes > 1:
            if deg == 1 and not is_chrom:
                s += 5.0
            elif deg == 6 and not is_chrom:
                s += 1.8
            elif deg == 5 and not is_chrom:
                s += 1.2
        elif idx == total_notes - 2 and total_notes > 2:
            if deg == 5 and not is_chrom:
                s += 3.6 if is_major_v_in_minor else 3.2
            elif deg == 7 and not is_chrom:
                s += 2.2
            elif deg in (2, 4) and not is_chrom:
                s += 1.5

        # Mild primary-triad preference
        if not is_chrom:
            if deg in (1, 4, 5):
                s += 0.85 if is_major_v_in_minor else 0.75
            elif deg in (2, 6):
                s += 0.55
            elif deg == 3:
                s += 0.25

        return s

    def transition_score(prev_idx: int, prev_c: dict, curr_idx: int, curr_c: dict) -> float:
        s = 0.0
        same_chord = prev_c["roman"] == curr_c["roman"] and prev_c["pcs"] == curr_c["pcs"]
        prev_note = melody_notes[prev_idx]
        curr_note = melody_notes[curr_idx]
        prev_start = float(prev_note.get("start", prev_idx))
        curr_start = float(curr_note.get("start", curr_idx))
        prev_dur = float(prev_note.get("duration", 1.0))

        # Hold chords across sub-beat notes/arpeggios within the same beat;
        # encourage harmonic change across beat boundaries
        same_beat = int(prev_start // 1.0) == int(curr_start // 1.0)
        is_subbeat = prev_dur < 1.0 and same_beat
        if same_chord:
            if is_subbeat:
                s += 2.2 if include_sevenths else 1.6
            else:
                s -= 1.8  # Encourage harmonic movement on new beats
        elif is_subbeat:
            s -= 0.6 if include_sevenths else 0.4

        if not same_chord:
            # Discourage trivial same-root triad <-> 7th wobble (except V -> V7 intensification)
            if include_sevenths and prev_c["root"] == curr_c["root"] and prev_c["degree"] == curr_c["degree"]:
                if prev_c["roman"] == "V" and curr_c["roman"] == "V7":
                    s += 0.3
                else:
                    s -= 1.2

            p_func = _chord_function_group(prev_c)
            c_func = _chord_function_group(curr_c)

            # Secondary dominant resolution V7/x -> x (must resolve, not jump abruptly away!)
            if prev_c["roman"].startswith("V7/"):
                if prev_c.get("target_degree") == curr_c["degree"] and not curr_c.get("chromatic"):
                    prev_is_chrom = (prev_note["pc"] % 12) not in scale_pcs
                    s += 4.5 if prev_is_chrom else 2.0
                else:
                    s -= 3.5
            elif (p_func, c_func) in (("T", "P"), ("P", "D"), ("D", "T"), ("T", "D")):
                s += 1.8
            elif (p_func, c_func) == ("D", "P"):
                # Penalize classical retrogression (V -> IV, V -> ii, vii° -> IV)
                s -= 1.6

            # Root motion bonuses (descending 5th, ascending step, descending 3rd)
            root_motion = (curr_c["root"] - prev_c["root"]) % 12
            if root_motion == 5:  # down a 5th (ii->V, V->I, vi->ii)
                s += 1.6
                if prev_c.get("is_seventh") and curr_c["degree"] in (1, 5):
                    s += 0.55
            elif root_motion in (2, 9):  # up a 2nd (IV->V, V->vi) or down a minor 3rd (I->vi)
                s += 0.8

        return s

    # Viterbi DP forward pass
    dp: list[list[float]] = []
    backptr: list[list[int]] = []

    first_scores = [emission_score(0, c) for c in note_candidates[0]]
    dp.append(first_scores)
    backptr.append([-1] * len(note_candidates[0]))

    for idx in range(1, total_notes):
        curr_scores: list[float] = []
        curr_ptrs: list[int] = []
        prev_cands = note_candidates[idx - 1]
        prev_dp = dp[idx - 1]
        for c in note_candidates[idx]:
            em = emission_score(idx, c)
            best_val = -float("inf")
            best_j = 0
            for j, pc_cand in enumerate(prev_cands):
                val = prev_dp[j] + transition_score(idx - 1, pc_cand, idx, c) + em
                if val > best_val:
                    best_val = val
                    best_j = j
            curr_scores.append(best_val)
            curr_ptrs.append(best_j)
        dp.append(curr_scores)
        backptr.append(curr_ptrs)

    # Backtrack optimal chord sequence
    chosen_indices = [0] * total_notes
    chosen_indices[-1] = max(range(len(dp[-1])), key=lambda j: dp[-1][j])
    for idx in range(total_notes - 2, -1, -1):
        chosen_indices[idx] = backptr[idx + 1][chosen_indices[idx + 1]]

    harmonization = []
    for idx, note in enumerate(melody_notes):
        chosen = note_candidates[idx][chosen_indices[idx]]
        npc = note["pc"] % 12
        chord_map = chord_spelling_map(chosen.get("spelling"))
        if npc in chord_map:
            spelled_mel = chord_map[npc]
        elif npc in scale_pcs:
            spelled_mel = spell_in_key(npc, best_key["root"], best_key["scale"], best_key.get("root_name"))
        else:
            raw_sp = str(note.get("name", "")).strip().lower()
            if raw_sp in PARSE_MAP and PARSE_MAP[raw_sp] == npc:
                spelled_mel = raw_sp
            elif idx + 1 < total_notes and ((melody_notes[idx + 1]["pc"] - npc) % 12) == 1:
                spelled_mel = name_pitch(npc, prefer_sharps=True)
            elif idx + 1 < total_notes and ((npc - melody_notes[idx + 1]["pc"]) % 12) == 1:
                spelled_mel = name_pitch(npc, prefer_sharps=False)
            else:
                spelled_mel = spell_in_key(npc, best_key["root"], best_key["scale"], best_key.get("root_name"))

        harmonization.append({
            "start": note["start"],
            "duration": note["duration"],
            "melody_note": spelled_mel,
            "chord": chosen["name"],
            "roman": chosen["roman"],
            "pcs": chosen["pcs"],
            "key": best_key["name"],
        })

    return harmonization


def format_duration(sec: float) -> str:
    """Format seconds into M:SS (or M:SS.cc when fractional)."""
    m = int(sec // 60)
    s = sec % 60
    return f"{m}:{s:05.2f}" if s % 1 else f"{m}:{int(s):02d}"


def negative_transform(pitches: list[int], key_root: int) -> list[int]:
    """
    Perform negative harmony transformation (reflection across the axis
    between the minor and major third of the key, equivalently the ^1-^5 midpoint).
    Reflection axis is (key_root + 3.5).
    Reflected PC = (2 * axis - PC) % 12 = (2 * key_root + 7 - PC) % 12.
    """
    axis_x2 = 2 * (key_root % 12) + 7
    return [(axis_x2 - p) % 12 for p in pitches]


def negative_transform_midi(midi_pitches: list[int], key_root: int) -> list[int]:
    """
    Reflect MIDI pitches in continuous pitch space across the key's tonic-dominant
    (minor/major third) axis closest to the input register.
    Uses exact rational round-half-to-even octave selection so applying the reflection
    twice is a guaranteed mathematical involution for every possible MIDI sequence.
    """
    if not midi_pitches:
        return []
    n = len(midi_pitches)
    rk = key_root % 12
    # Exact rational x = (avg_midi - (rk + 3.5)) / 12 = num / den
    # where axis(oct_idx) = 12 * (oct_idx + 1) + rk + 3.5 => oct_idx + 1 = round_half_to_even(x)
    num = 2 * sum(midi_pitches) - n * (2 * rk + 7)
    den = 24 * n
    q, rem = divmod(num, den)
    twice_rem = 2 * rem
    if twice_rem > den:
        oct_plus_1 = q + 1
    elif twice_rem < den:
        oct_plus_1 = q
    else:
        # Exact tie: round to even integer so reflection is an exact involution
        oct_plus_1 = q if (q % 2 == 0) else (q + 1)
    axis_x2 = 2 * (12 * oct_plus_1 + rk) + 7
    return [axis_x2 - m for m in midi_pitches]


def analyze_negative_harmony(notes: list[dict], key_info: dict) -> dict:
    """
    Perform negative harmony reflection with music-theory-accurate axis spelling and
    parallel-mode / chord-aware enharmonic spelling for CLI and web API parity.
    """
    root = key_info["root"] % 12
    scale = normalize_scale_name(key_info.get("scale", "major"))
    orig_prefer_sharps = key_prefers_sharps(root, scale, key_info.get("root_name"))
    root_name = (key_info.get("root_name") or name_pitch(root, prefer_sharps=orig_prefer_sharps)).lower()

    is_minor_key = scale in (
        "natural_minor", "harmonic_minor", "melodic_minor",
        "dorian", "phrygian", "locrian", "pentatonic_min", "blues",
    )
    reflected_mode = "major" if is_minor_key else "natural_minor"
    neg_prefer_sharps = key_prefers_sharps(root, reflected_mode, root_name)

    pcs = [n["pc"] % 12 for n in notes]
    neg_pcs = negative_transform(pcs, root)

    unique_orig = set(pcs)
    unique_neg = set(neg_pcs)
    orig_info = identify_chord(unique_orig, prefer_sharps=orig_prefer_sharps) if 2 <= len(unique_orig) <= 5 else None
    neg_info = identify_chord(unique_neg, prefer_sharps=neg_prefer_sharps) if 2 <= len(unique_neg) <= 5 else None
    neg_spell_map = chord_spelling_map(neg_info["spelling"]) if neg_info else {}

    def _spell_neg_pc(npc: int) -> str:
        if npc in neg_spell_map:
            return neg_spell_map[npc]
        return spell_in_key(npc, root, reflected_mode, root_name=root_name)

    has_octaves = any(n.get("octave") is not None for n in notes)
    orig_tokens: list[str] = []
    neg_tokens: list[str] = []
    orig_midis: list[Optional[int]] = []
    neg_midis_out: list[Optional[int]] = []

    if has_octaves:
        midi_notes = [
            spelled_to_midi(
                str(n.get("name", name_pitch(n["pc"] % 12))),
                int(n["octave"]) if n.get("octave") is not None else 4,
            )
            for n in notes
        ]
        neg_midis = negative_transform_midi(midi_notes, root)
        for n, om, neg_m, npc in zip(notes, midi_notes, neg_midis, neg_pcs, strict=True):
            sp = _spell_neg_pc(npc)
            if n.get("octave") is not None:
                orig_tokens.append(f"{n['name']}{n['octave']}")
                neg_tokens.append(spell_midi_pitch(neg_m, sp))
                orig_midis.append(om)
                neg_midis_out.append(neg_m)
            else:
                orig_tokens.append(n["name"])
                neg_tokens.append(sp)
                orig_midis.append(None)
                neg_midis_out.append(None)
    else:
        for n, npc in zip(notes, neg_pcs, strict=True):
            orig_tokens.append(n["name"])
            neg_tokens.append(_spell_neg_pc(npc))
            orig_midis.append(None)
            neg_midis_out.append(None)

    axis_low = get_spelled_pitch(root_name, 2, (root + 3) % 12)
    if len(axis_low) > 2:
        axis_low = name_pitch((root + 3) % 12, prefer_sharps=False)
    axis_high = get_spelled_pitch(root_name, 2, (root + 4) % 12)
    if len(axis_high) > 2:
        axis_high = name_pitch((root + 4) % 12, prefer_sharps=True)

    return {
        "key": key_info["name"],
        "root": root,
        "axis": f"{axis_low} | {axis_high}",
        "original": {
            "tokens": orig_tokens,
            "pcs": pcs,
            "midis": orig_midis,
            "chord": orig_info["symbol"] if orig_info else None,
        },
        "negative": {
            "tokens": neg_tokens,
            "pcs": neg_pcs,
            "midis": neg_midis_out,
            "chord": neg_info["symbol"] if neg_info else None,
        },
    }


# =============================================================================
# Tertian Voicings & Counterpoint-Aware Voice-Leading
# =============================================================================

# Default playable keyboard register: Eb3 (below middle C) to Eb5 (a 10th above middle C)
VOICING_MIN_MIDI = 51     # Eb3
VOICING_MAX_MIDI = 75     # Eb5
VOICING_CENTER_MIDI = 62  # D4 (just above middle C4 = 60)


def _tertian_stack_intervals(norm_pcs: set[int], chord_root: int) -> list[int]:
    """
    Convert pitch classes relative to chord_root into musically stacked semitone offsets
    so 9ths, 11ths, 13ths, and altered tensions sit above the 7th instead of collapsing
    into chromatic/whole-tone clusters inside the base octave.
    """
    rel = {(p - chord_root) % 12 for p in norm_pcs}
    has_third = (3 in rel) or (4 in rel)
    has_fifth = 7 in rel
    has_seventh = (10 in rel) or (11 in rel)

    stacked: list[int] = [0]

    # Core chord tones inside the base octave
    if 4 in rel:
        stacked.append(4)
        # If both M3 and m3 exist (e.g. 7#9), m3 is an upper #9 (+15)
        if 3 in rel:
            stacked.append(15)
    elif 3 in rel:
        stacked.append(3)
    else:
        # Sus2 / Sus4 when no third is present
        if 2 in rel:
            stacked.append(2)
        if 5 in rel:
            stacked.append(5)

    if 7 in rel:
        stacked.append(7)
    elif 6 in rel and not has_fifth:
        stacked.append(6)  # b5 (dim, m7b5, dim7)
    elif 8 in rel and not has_fifth:
        stacked.append(8)  # #5 (aug, aug7, augmaj7)

    if 10 in rel:
        stacked.append(10)
    if 11 in rel:
        stacked.append(11)
    if 9 in rel and not has_seventh:
        stacked.append(9)  # 6th or dim7

    # Upper extensions placed above the octave (+12)
    if 1 in rel:
        stacked.append(13)  # b9
    if 2 in rel and has_third:
        stacked.append(14)  # 9th
    if 5 in rel and has_third:
        stacked.append(17)  # 11th
    if 6 in rel and has_fifth:
        stacked.append(18)  # #11
    if 8 in rel and has_fifth:
        stacked.append(20)  # b13
    if 9 in rel and has_seventh:
        stacked.append(21)  # 13th

    return sorted(stacked)


def _fit_voicing_to_range(
    voicing: list[int],
    low: int = VOICING_MIN_MIDI,
    high: int = VOICING_MAX_MIDI,
    center: float = VOICING_CENTER_MIDI,
) -> tuple[list[int], int]:
    """
    Shift a voicing by octaves so it stays within [low, high] and close to center.
    Returns (fitted_voicing, out_of_bounds_semitones).
    """
    best_shifted = voicing
    best_oob = 999999
    best_score = float("inf")
    for k in range(-4, 5):
        shifted = [p + 12 * k for p in voicing]
        oob = sum(max(0, low - p) + max(0, p - high) for p in shifted)
        avg = sum(shifted) / len(shifted)
        score = (oob * 100.0) + abs(avg - center)
        if score < best_score:
            best_score = score
            best_oob = oob
            best_shifted = shifted
    return best_shifted, best_oob


def _apply_drop_style(notes: list[int], style: str) -> list[int]:
    out = list(notes)
    if style == "drop2" and len(out) >= 2:
        out[-2] -= 12
    elif style == "drop3" and len(out) >= 4:
        out[-3] -= 12
    elif style == "drop3" and len(out) == 3:
        # On a 3-note triad, dropping the 2nd-from-top creates an open voicing without a 10th+m3 gap
        out[-2] -= 12
    return sorted(out)


def generate_voicing(
    pcs: set[int],
    style: str = "closed",
    base_octave: Optional[int] = None,
    root: Optional[int] = None,
) -> list[int]:
    """
    Generate a root-stacked tertian MIDI voicing for a set of pitch classes.
    Styles: closed, drop2, drop3.
    Upper extensions (9, 11, 13, b9, #9, #11, b13) are stacked above the 7th.
    By default, voicings fit within [Eb3 (51), Eb5 (75)] centered near middle C.
    """
    if not pcs:
        return []

    norm_pcs = {p % 12 for p in pcs}
    chord_root = (root % 12) if root is not None else infer_root(norm_pcs)
    stacked_intervals = _tertian_stack_intervals(norm_pcs, chord_root)

    target_oct = 4 if base_octave is None else base_octave
    root_midi = chord_root + 12 * (target_oct + 1)
    closed = [root_midi + iv for iv in stacked_intervals]

    candidate = _apply_drop_style(closed, style) if style in ("drop2", "drop3") else list(closed)

    # When using default middle-C register (base_octave is None or 4), fit within [Eb3, Eb5]
    if base_octave is None or base_octave == 4:
        fitted, oob = _fit_voicing_to_range(candidate)
        if oob == 0 or len(stacked_intervals) < 3:
            return fitted

        # Try inversions of compact close-position stack to keep wide drop/extended voicings inside [51, 75]
        best_fitted = fitted
        best_oob = oob
        best_dist = abs((sum(fitted) / len(fitted)) - VOICING_CENTER_MIDI)
        rel_compact = sorted((p - chord_root) % 12 for p in norm_pcs)
        n = len(rel_compact)
        for inv_idx in range(n):
            inv_base = rel_compact[inv_idx]
            inv_closed = [
                root_midi + inv_base + ((rel_compact[(inv_idx + j) % n] - inv_base) % 12)
                for j in range(n)
            ]
            inv_cand = _apply_drop_style(inv_closed, style) if style in ("drop2", "drop3") else inv_closed
            inv_fitted, inv_oob = _fit_voicing_to_range(inv_cand)
            inv_dist = abs((sum(inv_fitted) / len(inv_fitted)) - VOICING_CENTER_MIDI)
            if (inv_oob, inv_dist) < (best_oob, best_dist):
                best_fitted = inv_fitted
                best_oob = inv_oob
                best_dist = inv_dist
        return best_fitted

    return candidate


def _parallel_perfect_penalty(prev_v: list[int], next_v: list[int]) -> float:
    """Penalize parallel perfect fifths and octaves between equal-cardinality voicings."""
    if len(prev_v) != len(next_v) or len(prev_v) < 2:
        return 0.0
    penalty = 0.0
    n = len(prev_v)
    for i in range(n):
        for j in range(i + 1, n):
            m_i = next_v[i] - prev_v[i]
            m_j = next_v[j] - prev_v[j]
            # Parallel motion only (both voices move in the same non-zero direction)
            if m_i == 0 or m_j == 0 or (m_i > 0) != (m_j > 0):
                continue
            iv_prev = abs(prev_v[j] - prev_v[i]) % 12
            iv_next = abs(next_v[j] - next_v[i]) % 12
            if iv_prev == 7 and iv_next == 7:
                penalty += 6.0  # Parallel 5th
            elif iv_prev == 0 and iv_next == 0:
                penalty += 8.0  # Parallel 8ve/unison
    return penalty


def midi_to_bass_midi(pc: int) -> int:
    """Place a bass pitch class comfortably inside bass clef (F2=41 .. E3=52)."""
    m = (pc % 12) + 36  # C2..B2
    if m < 41:
        m += 12  # F2..E3 (at most 1 ledger line below bass staff)
    return m


def _rh_span_penalty(notes: list[int], max_span: int = 14) -> float:
    """
    Keep right-hand voicings comfortable for keyboard:
    - <= 12 semitones (up to an octave): 0 penalty
    - 13..14 semitones (rare 9th reach): strong penalty so it only appears when needed
    - > max_span: prohibitive penalty
    """
    if len(notes) < 2:
        return 0.0
    span = notes[-1] - notes[0]
    if span <= 12:
        return 0.0
    if span <= max_span:
        return 22.0 * (span - 12)
    return 400.0 * (span - max_span) + 44.0


def voice_keyboard_bar(
    pcs: set[int],
    root: int,
    bass_pc: Optional[int] = None,
    prev_rh: Optional[list[int]] = None,
    style: str = "smooth",
    low_rh: int = 56,
    high_rh: int = 80,
    center_rh: Optional[float] = None,
    max_rh_span: int = 14,
) -> tuple[list[int], list[int]]:
    """
    Build a two-hand keyboard grand-staff voicing (lh_midis, rh_midis):
    - LH gets the bass note (chord root or explicit slash/pedal bass) in bass clef (F2..E3).
    - Cardinality rule:
        * Chords with 4+ unique pitch classes (including slash chords): ZERO doublings!
          The bass pitch class is excluded from RH so every pitch class appears once.
        * Triads (exactly 3 unique pitch classes): root is doubled (LH plays bass root,
          RH voices the full 3-note triad cleanly).
    - RH is voiced cleanly in treble register [low_rh, high_rh] (centered gently around
      center_rh so contrasting sections can lift/dip register smoothly) with span <= 12
      strongly preferred (up to 14 allowed only rarely) and smooth bar-to-bar voice leading
      without per-bar octave cliffs.
    """
    norm_pcs = {p % 12 for p in pcs}
    if not norm_pcs:
        return [], []

    chord_root = root % 12
    actual_bass = (bass_pc % 12) if bass_pc is not None else chord_root
    bass_midi = midi_to_bass_midi(actual_bass)
    lh = [bass_midi]

    all_unique = norm_pcs | {actual_bass}
    if len(all_unique) == 3:
        # Triads (and only triads) double the root for full keyboard texture
        upper_pcs = set(norm_pcs)
    else:
        # 4+ note chords (and dyads): strictly zero doublings
        upper_pcs = norm_pcs - {actual_bass}
        if not upper_pcs:
            return lh, []

    upper_list = sorted(upper_pcs)
    n = len(upper_list)
    center = float(center_rh) if center_rh is not None else (0.5 * (low_rh + high_rh))

    # Enumerate playable RH candidates across treble octaves (close + compact drop-2 + tertian)
    min_oct = max(0, (low_rh // 12) - 1)
    max_oct = min(9, (high_rh // 12) + 1)
    candidates: set[tuple[int, ...]] = set()

    for midi_oct in range(min_oct, max_oct + 1):
        for i in range(n):
            first_pc = upper_list[i]
            first_midi = first_pc + 12 * midi_oct
            inv = [first_midi + ((upper_list[(i + j) % n] - first_pc) % 12) for j in range(n)]
            candidates.add(tuple(sorted(inv)))
            if n >= 3:
                d2 = _apply_drop_style(inv, "drop2")
                if d2[-1] - d2[0] <= max_rh_span:
                    candidates.add(tuple(d2))

    # Include tertian stack from lowest/inferred upper root for 4-5 note extended upper structures
    upper_root = infer_root(upper_pcs)
    tertian = _tertian_stack_intervals(upper_pcs, upper_root)
    for midi_oct in range(min_oct, max_oct + 1):
        base = upper_root + 12 * midi_oct
        tv = tuple(sorted(base + iv for iv in tertian))
        if tv[-1] - tv[0] <= max_rh_span:
            candidates.add(tv)

    # For drop2 / drop3 styles on 4+ RH notes, allow an open two-hand spread (lowest upper note
    # moves into LH if LH span <= 12) while strictly preserving zero doublings.
    if style in ("drop2", "drop3") and n >= 4:
        base_rh = voice_keyboard_bar(
            pcs, root, bass_pc=actual_bass, prev_rh=prev_rh, style="closed",
            low_rh=low_rh, high_rh=high_rh, center_rh=center, max_rh_span=max_rh_span,
        )[1]
        if len(base_rh) >= 4:
            drop_idx = -2 if style == "drop2" else -3
            dropped = base_rh[drop_idx] - 12
            rem_rh = [m for i, m in enumerate(base_rh) if i != (len(base_rh) + drop_idx)]
            if bass_midi < dropped <= bass_midi + 12 and (dropped - bass_midi) >= 3:
                return sorted([bass_midi, dropped]), sorted(rem_rh)

    # Score candidates according to requested style
    sorted_prev = sorted(prev_rh) if (style == "smooth" and prev_rh) else []
    m_prev = len(sorted_prev)
    best_rh: list[int] = []
    best_score = float("inf")

    for cand_tup in candidates:
        cand = list(cand_tup)
        oob = sum(max(0, low_rh - p) + max(0, p - high_rh) for p in cand)
        span_pen = _rh_span_penalty(cand, max_span=max_rh_span)

        # Penalize semitone clusters inside RH
        cluster_pen = sum(3.5 for a, b in zip(cand, cand[1:], strict=False) if b - a == 1)

        if sorted_prev:
            if m_prev == n:
                l1 = sum(abs(sorted_prev[k] - cand[k]) for k in range(n))
                l2 = sum((sorted_prev[k] - cand[k]) ** 2 for k in range(n))
                common_held = sum(1 for k in range(n) if sorted_prev[k] == cand[k])
                vl_dist = (1.6 * l1) + (0.45 * l2) - (0.7 * common_held)
                vl_dist += _parallel_perfect_penalty(sorted_prev, cand)
            else:
                dist_fwd = sum(min(abs(p - q) for q in sorted_prev) for p in cand)
                dist_bwd = sum(min(abs(q - p) for q in cand) for p in sorted_prev)
                # Anchor overall register centroid so cardinality changes never leap wildly
                prev_avg = sum(sorted_prev) / m_prev
                cand_avg = sum(cand) / n
                vl_dist = 1.5 * (dist_fwd + dist_bwd) + 1.4 * abs(cand_avg - prev_avg)
        else:
            vl_dist = 0.0
            if style == "closed":
                vl_dist += 0.6 * (cand[-1] - cand[0])
            elif style in ("drop2", "drop3"):
                span = cand[-1] - cand[0]
                vl_dist += abs(span - 11.0) * 0.8

        avg_c = sum(cand) / n
        center_pull = 0.10 * ((avg_c - center) ** 2) if not sorted_prev else 0.055 * ((avg_c - center) ** 2)
        score = (oob * 500.0) + span_pen + cluster_pen + vl_dist + center_pull
        if score < best_score:
            best_score = score
            best_rh = cand

    return lh, best_rh


def optimize_voice_leading(
    prev_voicing: list[int],
    next_pcs: set[int],
    low: int = VOICING_MIN_MIDI,
    high: int = VOICING_MAX_MIDI,
    melody_midi: Optional[int] = None,
    root: Optional[int] = None,
) -> list[int]:
    """
    Find a voicing for next_pcs within [low, high] that minimizes voice-leading motion
    from prev_voicing across close, drop-2, and tertian-extended voicings.

    - Dynamically covers the full octave span of [low, high].
    - Preserves common tones in the same voice and penalizes parallel 5ths/8ves.
    - Respects an optional melody_midi top-voice reference (avoids crossing above melody).
    """
    if not next_pcs:
        return []
    if not prev_voicing:
        v = generate_voicing(next_pcs, style="closed", root=root)
        fitted, _ = _fit_voicing_to_range(v, low=low, high=high, center=0.5 * (low + high))
        return fitted

    sorted_prev = sorted(prev_voicing)
    norm_pcs = {p % 12 for p in next_pcs}
    pcs_list = sorted(norm_pcs)
    n = len(pcs_list)
    m = len(sorted_prev)
    center = 0.5 * (low + high)

    min_oct = max(0, (low // 12) - 1)
    max_oct = min(9, (high // 12) + 1)

    candidate_voicings: set[tuple[int, ...]] = set()

    # 1. Close-position inversions and drop-2 open inversions across [min_oct, max_oct]
    for midi_oct in range(min_oct, max_oct + 1):
        for i in range(n):
            first_pc = pcs_list[i]
            first_midi = first_pc + 12 * midi_oct
            inv = [first_midi + ((pcs_list[(i + j) % n] - first_pc) % 12) for j in range(n)]
            candidate_voicings.add(tuple(sorted(inv)))
            if n >= 3:
                d2 = _apply_drop_style(inv, "drop2")
                candidate_voicings.add(tuple(d2))

    # 2. Tertian-stacked root voicing (especially clean for 5+ note extended chords)
    chord_root = (root % 12) if root is not None else infer_root(norm_pcs)
    tertian = _tertian_stack_intervals(norm_pcs, chord_root)
    for midi_oct in range(min_oct, max_oct + 1):
        base = chord_root + 12 * midi_oct
        tv = tuple(sorted(base + iv for iv in tertian))
        candidate_voicings.add(tv)
        if n >= 4:
            candidate_voicings.add(tuple(_apply_drop_style(list(tv), "drop2")))

    best_voicing: list[int] = []
    min_score = float("inf")

    for cand_tup in candidate_voicings:
        sorted_inv = list(cand_tup)
        oob = sum(max(0, low - p) + max(0, p - high) for p in sorted_inv)

        if m == n:
            # Blend L1 semitone distance with gentle L2 leap penalty
            l1 = sum(abs(sorted_prev[k] - sorted_inv[k]) for k in range(n))
            l2 = sum((sorted_prev[k] - sorted_inv[k]) ** 2 for k in range(n))
            common_held = sum(1 for k in range(n) if sorted_prev[k] == sorted_inv[k])
            vl_dist = (1.5 * l1) + (0.4 * l2) - (0.6 * common_held)
            vl_dist += _parallel_perfect_penalty(sorted_prev, sorted_inv)
        else:
            dist_fwd = sum(min(abs(p - q) for q in sorted_prev) for p in sorted_inv)
            dist_bwd = sum(min(abs(q - p) for p in sorted_inv) for q in sorted_prev)
            vl_dist = 1.5 * (dist_fwd + dist_bwd)

        # Penalize chromatic semitone clusters inside the bottom octave for extended chords
        cluster_pen = 0.0
        for a, b in zip(sorted_inv, sorted_inv[1:], strict=False):
            if b - a == 1:
                cluster_pen += 3.5

        # Optional melody alignment: avoid voicing crossing above the melody note
        mel_pen = 0.0
        if melody_midi is not None:
            top = sorted_inv[-1]
            if top > melody_midi:
                mel_pen += 4.0 * (top - melody_midi)
            elif top == melody_midi:
                mel_pen -= 1.0

        avg_inv = sum(sorted_inv) / n
        score = (
            (oob * 500.0)
            + vl_dist
            + cluster_pen
            + mel_pen
            + 0.05 * ((avg_inv - center) ** 2)
        )

        if score < min_score:
            min_score = score
            best_voicing = sorted_inv

    return best_voicing
