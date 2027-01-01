#!/usr/bin/env python3
"""
melody_parser.py

Parse a melody from plain text, MIDI, LilyPond, or MusicXML (.xml / .musicxml / .mxl)
into a normalized note list with pitch class, octave, duration (quarter-note units),
cumulative start time, and preserved spelling.

Usage:
  python3 melody_parser.py path/to/file.txt
  python3 melody_parser.py path/to/file.midi
  python3 melody_parser.py path/to/file.ly
  python3 melody_parser.py path/to/file.musicxml
  python3 melody_parser.py --format text "c4q d4q e4q f4q"
  python3 melody_parser.py "c4 d4 e4 f4 g4"
"""

import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional

from core import (
    NAMES_FLAT,
    PARSE_MAP,
    detect_enharmonic_preference,
    format_table,
    name_pitch,
)

DURATION_TAGS = {"w": 4.0, "h": 2.0, "q": 1.0, "e": 0.5, "s": 0.25, "t": 1.0 / 3}
FILE_EXTENSIONS = {".txt", ".text", ".midi", ".mid", ".ly", ".lily", ".lilypond", ".xml", ".musicxml", ".mxl"}
_BARLINE_TOKENS = {"|", "||", "|:", ":|", ":|:", "|."}

MAX_INPUT_CHARS = 50000
MAX_NOTES = 2000
MAX_DURATION = 256.0

# Complete LilyPond pitch table (Dutch default + German h + double accidentals)
_LP_PITCH: dict[str, int] = {
    "c": 0, "cis": 1, "cisis": 2, "ces": 11, "ceses": 10,
    "d": 2, "dis": 3, "disis": 4, "des": 1, "deses": 0,
    "e": 4, "eis": 5, "eisis": 6, "ees": 3, "es": 3, "eeses": 2, "eses": 2,
    "f": 5, "fis": 6, "fisis": 7, "fes": 4, "feses": 3,
    "g": 7, "gis": 8, "gisis": 9, "ges": 6, "geses": 5,
    "a": 9, "ais": 10, "aisis": 11, "aes": 8, "as": 8, "aeses": 7, "ases": 7,
    "b": 11, "bis": 0, "bisis": 1, "bes": 10, "beses": 9,
    "h": 11, "his": 0, "hisis": 1, "hes": 10,
}
_LP_LETTER_INDEX = {"c": 0, "d": 1, "e": 2, "f": 3, "g": 4, "a": 5, "b": 6, "h": 6}

_LP_COMMENT_RE = re.compile(r"%[^\n]*")
_LP_RELATIVE_RE = re.compile(r"\\relative\s+(?:([a-h](?:isis|eses|is|es|s)?)([',]*))?")
# Strip LilyPond directive clauses WITH their arguments before note tokenization
_LP_DIRECTIVES_RE = re.compile(
    r"\\(?:key\s+[a-h](?:isis|eses|is|es|s)?\s+\\[a-zA-Z]+"
    r"|time\s+\d+\s*/\s*\d+"
    r"|clef\s+(?:\"[^\"]*\"|[a-zA-Z_]+)"
    r"|tempo\s+(?:\"[^\"]*\"\s*)?(?:\d+\.?\s*=\s*\d+)?"
    r"|transposition\s+[a-h](?:isis|eses|is|es|s)?[',]*"
    r"|version\s+\"[^\"]*\""
    r"|language\s+\"[^\"]*\""
    r"|tuplet\s+\d+\s*/\s*\d+"
    r"|times\s+\d+\s*/\s*\d+"
    r"|partial\s+\d+\.*)"
)
_LP_STRING_RE = re.compile(r'"[^"]*"')
_LP_CMD_RE = re.compile(r"\\[a-zA-Z]+")
# Match either a simultaneous chord `<...>[dur]` or a single note/rest token
_LP_EVENT_RE = re.compile(
    r"<(?P<chord>[^>]+)>(?P<chord_dur>\d+\.*)?"
    r"|"
    r"(?:(?<=\s)|(?<=\{)|(?<=\|)|(?<=\()|(?<=~)|^)"
    r"(?P<pitch>r|s|[a-h](?:isis|eses|is|es|s)?)"
    r"(?P<oct>[',]*)"
    r"(?P<dur>\d+\.*)?"
    r"(?=\s|$|[\}\|>~()\^\-_!+\\])"
)
_LP_INNER_NOTE_RE = re.compile(r"(?P<pitch>[a-h](?:isis|eses|is|es|s)?)(?P<oct>[',]*)")
_XML_ENTITY_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _validate_duration(dur: float, context: str) -> float:
    if not math.isfinite(dur) or dur <= 0.0 or dur > MAX_DURATION:
        raise ValueError(f"invalid duration in {context!r}")
    return dur


def _dot_multiplier(dot_count: int) -> float:
    """1 dot = 1.5, 2 dots = 1.75, etc."""
    if dot_count <= 0:
        return 1.0
    if dot_count > 3:
        raise ValueError("too many duration dots (max 3)")
    return 2.0 - (0.5 ** dot_count)


def _is_rest_token(tok: str) -> bool:
    if not tok.startswith("r"):
        return False
    rest = tok[1:]
    if not rest:
        return True
    if rest.startswith(":"):
        return True
    core = rest.rstrip(".")
    return not core or core in DURATION_TAGS or core.isdigit()


def parse_text(s: str) -> list[dict]:
    """Parse a plain text melody string into a list of note dicts."""
    if len(s) > MAX_INPUT_CHARS:
        raise ValueError(f"input text exceeds maximum length ({MAX_INPUT_CHARS} chars)")
    tokens = s.replace(",", " ").split()
    if len(tokens) > MAX_NOTES * 2:
        raise ValueError(f"input exceeds maximum token count ({MAX_NOTES * 2})")

    notes: list[dict] = []
    cursor = 0.0
    for raw_tok in tokens:
        tok = raw_tok.strip().lower()
        if not tok or tok in _BARLINE_TOKENS:
            continue
        if _is_rest_token(tok):
            dur = 1.0
            if ":" in tok:
                dur = _validate_duration(float(tok.split(":", 1)[1]), tok)
            else:
                rest_body = tok[1:]
                stripped = rest_body.rstrip(".")
                dots = len(rest_body) - len(stripped)
                dot_mult = _dot_multiplier(dots)
                if stripped in DURATION_TAGS:
                    dur = DURATION_TAGS[stripped] * dot_mult
                elif stripped.isdigit():
                    denom = int(stripped)
                    if denom <= 0 or denom > 256:
                        raise ValueError(f"invalid rest duration in {tok!r}")
                    dur = (4.0 / denom) * dot_mult
                elif not stripped:
                    dur = 1.0 * dot_mult
                else:
                    raise ValueError(f"invalid rest token: {tok!r}")
            cursor += _validate_duration(dur, tok)
            continue

        if ":" in tok:
            pitch_part, dur_part = tok.split(":", 1)
            duration = _validate_duration(float(dur_part), tok)
        else:
            core_tok = tok.rstrip(".")
            dots = len(tok) - len(core_tok)
            dot_mult = _dot_multiplier(dots)

            if core_tok in PARSE_MAP:
                pitch_part = core_tok
                duration = 1.0 * dot_mult
            elif len(core_tok) > 1 and core_tok[-1] in DURATION_TAGS:
                candidate = core_tok[:-1]
                if candidate and (candidate[-1].isdigit() or candidate in PARSE_MAP):
                    pitch_part = candidate
                    duration = DURATION_TAGS[core_tok[-1]] * dot_mult
                else:
                    pitch_part = core_tok
                    duration = 1.0 * dot_mult
            else:
                pitch_part = core_tok
                duration = 1.0 * dot_mult

        octave = None
        i = 0
        while i < len(pitch_part) and not pitch_part[i].isdigit() and pitch_part[i] != "-":
            i += 1
        pitch_token = pitch_part[:i]
        if i < len(pitch_part):
            try:
                octave = int(pitch_part[i:])
            except ValueError as exc:
                raise ValueError(f"could not parse octave in pitch: {pitch_part!r}") from exc
            if octave < -2 or octave > 10:
                raise ValueError(f"octave out of range (-2..10): {pitch_part!r}")
        if pitch_token not in PARSE_MAP:
            raise ValueError(f"could not parse pitch: {pitch_part!r}")
        pc = PARSE_MAP[pitch_token]
        normalized_name = pitch_token.replace("##", "x")
        notes.append({
            "pc": pc,
            "octave": octave,
            "start": cursor,
            "duration": _validate_duration(duration, tok),
            "name": normalized_name,
            "spelled": pitch_token,
        })
        if len(notes) > MAX_NOTES:
            raise ValueError(f"melody exceeds maximum note count ({MAX_NOTES})")
        cursor += duration
    return notes


def parse_midi(path: str) -> list[dict]:
    try:
        import mido
    except ImportError as exc:
        raise RuntimeError(
            "MIDI file parsing requires the optional mido library. "
            "Install with: pip install mido"
        ) from exc
    mid = mido.MidiFile(path)
    ticks_per_beat = max(1, mid.ticks_per_beat)
    notes: list[dict] = []
    cursor_ticks = 0
    note_starts: dict[int, list[int]] = {}
    track = None
    for t in mid.tracks:
        for msg in t:
            if msg.type == "note_on" and msg.velocity > 0:
                track = t
                break
        if track is not None:
            break
    if track is None:
        return notes
    for msg in track:
        cursor_ticks += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            note_starts.setdefault(msg.note, []).append(cursor_ticks)
        elif (msg.type == "note_off") or (msg.type == "note_on" and msg.velocity == 0):
            starts = note_starts.get(msg.note)
            if starts:
                start = starts.pop(0)
                duration_ticks = max(1, cursor_ticks - start)
                pc = msg.note % 12
                octave = msg.note // 12 - 1
                notes.append({
                    "pc": pc,
                    "octave": octave,
                    "start": start / ticks_per_beat,
                    "duration": duration_ticks / ticks_per_beat,
                    "name": NAMES_FLAT[pc],
                    "spelled": NAMES_FLAT[pc],
                })
                if len(notes) > MAX_NOTES:
                    raise ValueError(f"MIDI melody exceeds maximum note count ({MAX_NOTES})")
    notes.sort(key=lambda n: n["start"])
    return notes


def _lp_parse_duration(dur_tok: Optional[str], last_duration: float) -> float:
    if not dur_tok:
        return last_duration
    stripped = dur_tok.rstrip(".")
    dots = len(dur_tok) - len(stripped)
    base = int(stripped)
    if base <= 0 or base > 256:
        raise ValueError(f"invalid lilypond duration denominator: {dur_tok!r}")
    return _validate_duration((4.0 / base) * _dot_multiplier(dots), dur_tok)


def _lp_pitch_display(pitch_tok: str, pc: int) -> str:
    letter = "b" if pitch_tok.startswith("h") else pitch_tok[0]
    acc = pitch_tok[1:]
    if acc == "isis":
        return f"{letter}x"
    if acc in ("eses", "ses"):
        return f"{letter}bb"
    if acc == "is":
        return f"{letter}#"
    if acc in ("es", "s"):
        return f"{letter}b"
    if not acc:
        return letter
    return NAMES_FLAT[pc]


def parse_lilypond(text: str) -> list[dict]:
    """
    Parse LilyPond note tokens supporting:
    - Sticky durations, dotted/double-dotted rhythms, rests (`r`) and spacer rests (`s`)
    - \\relative octave tracking
    - Simultaneous chords (`<c e g>4`)
    - Safe stripping of \\key, \\time, \\clef, \\tempo, ties, slurs, articulations, and dynamics
    """
    if len(text) > MAX_INPUT_CHARS:
        raise ValueError(f"input text exceeds maximum length ({MAX_INPUT_CHARS} chars)")
    notes: list[dict] = []
    cursor = 0.0
    last_duration = 1.0

    cleaned = _LP_COMMENT_RE.sub("", text)
    rel_match = _LP_RELATIVE_RE.search(cleaned)
    is_relative = rel_match is not None
    prev_letter_idx = 0
    prev_octave = 3
    if is_relative and rel_match is not None:
        ref_pitch = rel_match.group(1) or "c"
        ref_oct = rel_match.group(2) or ""
        prev_letter_idx = _LP_LETTER_INDEX.get(ref_pitch[0], 0)
        prev_octave = 3 + ref_oct.count("'") - ref_oct.count(",")

    if "{" in cleaned:
        cleaned = cleaned[cleaned.find("{"):]

    # Strip directive clauses (e.g. \key d \major, \time 3/4, \clef bass) BEFORE command stripping
    cleaned = _LP_DIRECTIVES_RE.sub(" ", cleaned)
    cleaned = _LP_STRING_RE.sub(" ", cleaned)
    cleaned = _LP_CMD_RE.sub(" ", cleaned)

    def _resolve_octave(p_tok: str, oct_marks: str) -> int:
        nonlocal prev_letter_idx, prev_octave
        if is_relative:
            curr_idx = _LP_LETTER_INDEX.get(p_tok[0], 0)
            diff = curr_idx - prev_letter_idx
            octave = prev_octave
            if diff > 3:
                octave -= 1
            elif diff < -3:
                octave += 1
            octave += oct_marks.count("'") - oct_marks.count(",")
            prev_letter_idx = curr_idx
            prev_octave = octave
        else:
            octave = 3 + oct_marks.count("'") - oct_marks.count(",")
        if octave < -2 or octave > 10:
            raise ValueError(f"octave out of range (-2..10) in lilypond token: {p_tok}{oct_marks!r}")
        return octave

    for m in _LP_EVENT_RE.finditer(cleaned):
        chord_body = m.group("chord")
        if chord_body is not None:
            duration = _lp_parse_duration(m.group("chord_dur"), last_duration)
            last_duration = duration
            saved_letter, saved_oct = prev_letter_idx, prev_octave
            first_in_chord = True
            for nm in _LP_INNER_NOTE_RE.finditer(chord_body):
                p_tok = nm.group("pitch")
                if p_tok not in _LP_PITCH:
                    continue
                pc = _LP_PITCH[p_tok]
                octave = _resolve_octave(p_tok, nm.group("oct") or "")
                if first_in_chord:
                    saved_letter, saved_oct = prev_letter_idx, prev_octave
                    first_in_chord = False
                notes.append({
                    "pc": pc,
                    "octave": octave,
                    "start": cursor,
                    "duration": duration,
                    "name": _lp_pitch_display(p_tok, pc),
                    "spelled": p_tok,
                })
                if len(notes) > MAX_NOTES:
                    raise ValueError(f"melody exceeds maximum note count ({MAX_NOTES})")
            # In LilyPond \relative mode, the next note after a chord is relative to the chord's FIRST note
            if is_relative and not first_in_chord:
                prev_letter_idx, prev_octave = saved_letter, saved_oct
            cursor += duration
            continue

        pitch_tok = m.group("pitch")
        octs = m.group("oct") or ""
        duration = _lp_parse_duration(m.group("dur"), last_duration)
        last_duration = duration

        if pitch_tok in ("r", "s"):
            cursor += duration
            continue

        if pitch_tok not in _LP_PITCH:
            continue
        pc = _LP_PITCH[pitch_tok]
        octave = _resolve_octave(pitch_tok, octs)

        notes.append({
            "pc": pc,
            "octave": octave,
            "start": cursor,
            "duration": duration,
            "name": _lp_pitch_display(pitch_tok, pc),
            "spelled": pitch_tok,
        })
        if len(notes) > MAX_NOTES:
            raise ValueError(f"melody exceeds maximum note count ({MAX_NOTES})")
        cursor += duration
    return notes


def _read_mxl_xml(path: str) -> str:
    """Safely extract the root MusicXML document from a compressed .mxl ZIP archive."""
    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        target_name = None
        if "META-INF/container.xml" in names:
            container_bytes = zf.read("META-INF/container.xml")[:MAX_INPUT_CHARS]
            if not _XML_ENTITY_RE.search(container_bytes.decode("utf-8", errors="ignore")):
                try:
                    c_root = ET.fromstring(container_bytes)
                    for el in c_root.iter():
                        if el.tag.endswith("rootfile") and el.attrib.get("full-path"):
                            target_name = el.attrib["full-path"]
                            break
                except ET.ParseError:
                    target_name = None
        if not target_name or target_name not in names:
            for name in names:
                low = name.lower()
                if not low.startswith("meta-inf/") and low.endswith((".xml", ".musicxml")):
                    target_name = name
                    break
        if not target_name:
            raise ValueError("No MusicXML score found inside .mxl archive")
        info = zf.getinfo(target_name)
        if info.file_size > MAX_INPUT_CHARS * 4:
            raise ValueError(f"Compressed MusicXML member exceeds maximum size ({MAX_INPUT_CHARS * 4} bytes)")
        with zf.open(info, "r") as member:
            raw_bytes = member.read(MAX_INPUT_CHARS + 1)
        return raw_bytes.decode("utf-8", errors="replace")


def parse_musicxml(path_or_xml: str, is_inline: bool = False) -> list[dict]:
    if is_inline:
        xml_text = path_or_xml
    elif path_or_xml.lower().endswith(".mxl"):
        xml_text = _read_mxl_xml(path_or_xml)
    else:
        with open(path_or_xml, "r", encoding="utf-8") as f:
            xml_text = f.read(MAX_INPUT_CHARS + 1)

    if len(xml_text) > MAX_INPUT_CHARS:
        raise ValueError(f"MusicXML input exceeds maximum length ({MAX_INPUT_CHARS} chars)")
    if _XML_ENTITY_RE.search(xml_text):
        raise ValueError("XML DOCTYPE and ENTITY declarations are disallowed for security")

    root = ET.fromstring(xml_text)
    divisions = 1
    div_el = root.find(".//divisions")
    if div_el is not None and div_el.text:
        try:
            divisions = max(1, int(float(div_el.text.strip())))
        except ValueError:
            divisions = 1

    notes: list[dict] = []
    cursor = 0.0
    last_note_start = 0.0
    step_to_pc = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}

    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "part":
            cursor = 0.0
            last_note_start = 0.0
        elif tag == "divisions" and elem.text:
            try:
                divisions = max(1, int(float(elem.text.strip())))
            except ValueError:
                pass
        elif tag == "backup":
            dur_el = elem.find("duration")
            if dur_el is not None and dur_el.text:
                cursor = max(0.0, cursor - (float(dur_el.text) / divisions))
        elif tag == "forward":
            dur_el = elem.find("duration")
            if dur_el is not None and dur_el.text:
                cursor += max(0.0, float(dur_el.text) / divisions)
        elif tag == "note":
            is_rest = elem.find("rest") is not None
            is_chord = elem.find("chord") is not None
            dur_el = elem.find("duration")
            if dur_el is None or not dur_el.text:
                continue
            duration = _validate_duration(float(dur_el.text) / divisions, "musicxml note")
            note_start = last_note_start if is_chord else cursor
            if not is_chord:
                last_note_start = cursor
                cursor += duration
            if is_rest:
                continue
            pitch_el = elem.find("pitch")
            if pitch_el is None:
                continue
            step = pitch_el.findtext("step", default="C").strip().lower()
            alter_raw = pitch_el.findtext("alter", default="0").strip()
            alter = int(round(float(alter_raw)))
            octave = int(pitch_el.findtext("octave", default="4").strip())
            if octave < -2 or octave > 10:
                raise ValueError(f"octave out of range (-2..10) in MusicXML note: {octave}")
            pc = (step_to_pc.get(step, 0) + alter) % 12
            spelled = step + ("#" * alter if alter > 0 else ("b" * (-alter) if alter < 0 else ""))
            display_name = spelled.replace("##", "x") if abs(alter) <= 2 else name_pitch(pc, prefer_sharps=(alter > 0))
            notes.append({
                "pc": pc,
                "octave": octave,
                "start": note_start,
                "duration": duration,
                "name": display_name,
                "spelled": spelled,
            })
            if len(notes) > MAX_NOTES:
                raise ValueError(f"melody exceeds maximum note count ({MAX_NOTES})")
    return notes


def detect_format(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".text"):
        return "text"
    if ext in (".midi", ".mid"):
        return "midi"
    if ext in (".ly", ".lily", ".lilypond"):
        return "lilypond"
    if ext in (".xml", ".musicxml", ".mxl"):
        return "musicxml"
    return "text"


def _looks_like_filepath(s: str) -> bool:
    ext = os.path.splitext(s.strip())[1].lower()
    return ext in FILE_EXTENSIONS or "/" in s or "\\" in s


def load_melody(input_arg: str, fmt: Optional[str] = None, allow_files: bool = True) -> list[dict]:
    """
    Load and parse a melody from either a file path or an inline string.
    When allow_files is False (e.g. in web mode), local file system access is disabled.
    """
    if len(input_arg) > MAX_INPUT_CHARS:
        raise ValueError(f"input exceeds maximum length ({MAX_INPUT_CHARS} chars)")

    if allow_files and os.path.exists(input_arg):
        resolved_fmt = fmt or detect_format(input_arg)
        if resolved_fmt == "text":
            with open(input_arg, "r", encoding="utf-8") as f:
                return parse_text(f.read(MAX_INPUT_CHARS + 1))
        elif resolved_fmt == "midi":
            return parse_midi(input_arg)
        elif resolved_fmt == "lilypond":
            with open(input_arg, "r", encoding="utf-8") as f:
                return parse_lilypond(f.read(MAX_INPUT_CHARS + 1))
        elif resolved_fmt == "musicxml":
            return parse_musicxml(input_arg)
        else:
            raise ValueError(f"unknown format {resolved_fmt}")

    # Allow inline MusicXML even though XML closing tags contain '/'
    is_inline_xml = input_arg.strip().startswith("<")

    if not allow_files and (fmt == "midi" or (not is_inline_xml and fmt != "lilypond" and _looks_like_filepath(input_arg))):
        raise ValueError("file path access is disabled in web mode; provide inline melody text, lilypond, or musicxml")

    if fmt == "midi" or (fmt is None and not is_inline_xml and _looks_like_filepath(input_arg)):
        raise FileNotFoundError(f"file not found: {input_arg}")

    resolved_fmt = fmt or ("musicxml" if is_inline_xml else "text")
    if resolved_fmt == "text":
        return parse_text(input_arg)
    elif resolved_fmt == "lilypond":
        return parse_lilypond(input_arg)
    elif resolved_fmt == "musicxml":
        if is_inline_xml:
            return parse_musicxml(input_arg, is_inline=True)
        raise FileNotFoundError(f"file not found: {input_arg}")
    else:
        raise FileNotFoundError(f"file not found: {input_arg}")


def render(notes: list[dict]) -> str:
    rows: list[list[str]] = []
    for i, n in enumerate(notes):
        oct_str = str(n["octave"]) if n["octave"] is not None else "-"
        rows.append([
            str(i),
            n["name"],
            oct_str,
            f"{n['start']:.3f}",
            f"{n['duration']:.3f}",
            str(n["pc"]),
        ])
    return format_table(
        ["#", "Pitch", "Octave", "Start (q)", "Duration", "PC"],
        rows,
        right_align={0, 2, 3, 4, 5},
    )


def format_parsed_melody(notes: list[dict]) -> str:
    lines = ["Parsed Melody", "", f"Note count: {len(notes)}"]
    if notes:
        total_dur = max(n["start"] + n["duration"] for n in notes)
        lines.append(f"Total duration: {total_dur:.3f} quarter notes")
        pc_counts: dict[int, float] = {}
        for n in notes:
            pc_counts[n["pc"]] = pc_counts.get(n["pc"], 0.0) + n["duration"]
        pref = detect_enharmonic_preference([str(n.get("name", "")) for n in notes])
        use_sharps = bool(pref) if pref is not None else False
        ranked = sorted(pc_counts.items(), key=lambda kv: -kv[1])
        lines.append("Pitch class weight (by total duration):")
        for pc, w in ranked[:6]:
            lines.append(f"  {name_pitch(pc, prefer_sharps=use_sharps):<3s} {w:>6.2f}")
    lines.append("")
    lines.append(render(notes))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="file path, or inline melody text")
    ap.add_argument("--format", choices=["text", "midi", "lilypond", "musicxml"], default=None)
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON output")
    return ap


def run_from_args(args: argparse.Namespace, allow_files: bool = True) -> int:
    try:
        notes = load_melody(args.input, args.format, allow_files=allow_files)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"error parsing {args.format or 'input'}: {e}", file=sys.stderr)
        return 2

    if getattr(args, "as_json", False):
        total_dur = max((n["start"] + n["duration"] for n in notes), default=0.0)
        print(json.dumps({"note_count": len(notes), "total_duration": total_dur, "notes": notes}, indent=2))
    else:
        print(format_parsed_melody(notes))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return run_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
