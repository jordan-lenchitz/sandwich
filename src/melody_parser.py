#!/usr/bin/env python3
"""
melody_parser.py

parse a melody
output a normalized note list with pitch class, octave, duration (quarter-note units), and cumulative start time

usage:
  python3 melody_parser.py path/to/file.txt
  python3 melody_parser.py path/to/file.midi
  python3 melody_parser.py path/to/file.ly
  python3 melody_parser.py path/to/file.musicxml
  python3 melody_parser.py --format text "c4q d4q e4q f4q"
  python3 melody_parser.py "c4 d4 e4 f4 g4"

format detection:
  by file extension (.txt, .midi/.mid, .ly/.lily/.lilypond, .xml/.musicxml/.mxl).
  if input is not an existing file path, inline text/lilypond/xml is parsed automatically.
  override with --format {text, midi, lilypond, musicxml}.
"""

import argparse
import math
import os
import re
import sys
from typing import Optional
import xml.etree.ElementTree as ET

from core import NAMES_FLAT, PARSE_MAP

DURATION_TAGS = {"w": 4.0, "h": 2.0, "q": 1.0, "e": 0.5, "s": 0.25, "t": 1.0 / 3}
FILE_EXTENSIONS = {".txt", ".text", ".midi", ".mid", ".ly", ".lily", ".lilypond", ".xml", ".musicxml", ".mxl"}

MAX_INPUT_CHARS = 50000
MAX_NOTES = 2000
MAX_DURATION = 256.0

_LP_PITCH = {
    "c": 0, "cis": 1, "des": 1, "d": 2, "dis": 3, "ees": 3, "es": 3,
    "e": 4, "fes": 4, "f": 5, "fis": 6, "ges": 6, "g": 7,
    "gis": 8, "aes": 8, "as": 8, "a": 9, "ais": 10, "bes": 10, "b": 11, "ces": 11,
}
_LP_LETTER_INDEX = {"c": 0, "d": 1, "e": 2, "f": 3, "g": 4, "a": 5, "b": 6, "h": 6}
_LP_COMMENT_RE = re.compile(r"%.*")
_LP_RELATIVE_RE = re.compile(r"\\relative\s+(?:([a-h](?:is|es|s)?)([',]*))?")
_LP_CMD_RE = re.compile(r"\\[a-zA-Z]+")
_LP_TOKEN_RE = re.compile(
    r"(?:(?<=\s)|(?<=\{)|(?<=\|)|(?<=<)|^)"
    r"(?P<pitch>r|[a-h](?:is|es|s)?)"
    r"(?P<oct>[',]*)"
    r"(?P<dur>\d+\.?)?"
    r"(?=\s|$|[\}\|>])"
)
_XML_ENTITY_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _validate_duration(dur: float, context: str) -> float:
    if not math.isfinite(dur) or dur <= 0.0 or dur > MAX_DURATION:
        raise ValueError(f"invalid duration in {context!r}")
    return dur


def _is_rest_token(tok: str) -> bool:
    if not tok.startswith("r"):
        return False
    rest = tok[1:]
    if not rest:
        return True
    if rest.startswith(":"):
        return True
    core = rest[:-1] if rest.endswith(".") else rest
    return core in DURATION_TAGS or core.isdigit()


def parse_text(s: str) -> list[dict]:
    """Parse a plain text melody string into a list of note dicts."""
    if len(s) > MAX_INPUT_CHARS:
        raise ValueError(f"input text exceeds maximum length ({MAX_INPUT_CHARS} chars)")
    tokens = s.replace(",", " ").split()
    if len(tokens) > MAX_NOTES * 2:
        raise ValueError(f"input exceeds maximum token count ({MAX_NOTES * 2})")

    notes: list[dict] = []
    cursor = 0.0
    for tok in tokens:
        tok = tok.strip().lower()
        if not tok:
            continue
        if _is_rest_token(tok):
            dur = 1.0
            if ":" in tok:
                dur = _validate_duration(float(tok.split(":", 1)[1]), tok)
            else:
                rest_body = tok[1:]
                dot_mult = 1.5 if rest_body.endswith(".") else 1.0
                if rest_body.endswith("."):
                    rest_body = rest_body[:-1]
                if rest_body in DURATION_TAGS:
                    dur = DURATION_TAGS[rest_body] * dot_mult
                elif rest_body.isdigit():
                    denom = int(rest_body)
                    if denom <= 0 or denom > 256:
                        raise ValueError(f"invalid rest duration in {tok!r}")
                    dur = (4.0 / denom) * dot_mult
                else:
                    dur = 1.0 * dot_mult
            cursor += _validate_duration(dur, tok)
            continue

        if ":" in tok:
            pitch_part, dur_part = tok.split(":", 1)
            duration = _validate_duration(float(dur_part), tok)
        else:
            dot_mult = 1.5 if tok.endswith(".") else 1.0
            core_tok = tok[:-1] if tok.endswith(".") else tok

            if core_tok in PARSE_MAP:
                pitch_part = core_tok
                duration = 1.0 * dot_mult
            elif len(core_tok) > 1 and core_tok[-1] in DURATION_TAGS:
                candidate = core_tok[:-1]
                if candidate[-1].isdigit() or candidate in PARSE_MAP:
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
        notes.append({
            "pc": pc,
            "octave": octave,
            "start": cursor,
            "duration": duration,
            "name": NAMES_FLAT[pc],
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
            "musical instrument digital interface parsing requires the mido library. "
            "install with: pip install mido"
        ) from exc
    mid = mido.MidiFile(path)
    ticks_per_beat = max(1, mid.ticks_per_beat)
    notes: list[dict] = []
    cursor_ticks = 0
    note_starts: dict[int, int] = {}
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
            note_starts[msg.note] = cursor_ticks
        elif (msg.type == "note_off") or (msg.type == "note_on" and msg.velocity == 0):
            if msg.note in note_starts:
                start = note_starts.pop(msg.note)
                duration_ticks = cursor_ticks - start
                pc = msg.note % 12
                octave = msg.note // 12 - 1
                notes.append({
                    "pc": pc,
                    "octave": octave,
                    "start": start / ticks_per_beat,
                    "duration": duration_ticks / ticks_per_beat,
                    "name": NAMES_FLAT[pc],
                })
                if len(notes) > MAX_NOTES:
                    raise ValueError(f"MIDI melody exceeds maximum note count ({MAX_NOTES})")
    notes.sort(key=lambda n: n["start"])
    return notes


def parse_lilypond(text: str) -> list[dict]:
    """Parse LilyPond note tokens (supporting sticky durations, rests, and \\relative octaves)."""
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
    cleaned = _LP_CMD_RE.sub(" ", cleaned)

    for m in _LP_TOKEN_RE.finditer(cleaned):
        pitch_tok = m.group("pitch")
        octs = m.group("oct") or ""
        dur_tok = m.group("dur")

        if dur_tok:
            is_dotted = dur_tok.endswith(".")
            base_str = dur_tok[:-1] if is_dotted else dur_tok
            base = int(base_str)
            if base <= 0 or base > 256:
                raise ValueError(f"invalid lilypond duration denominator: {dur_tok!r}")
            duration = (4.0 / base) * (1.5 if is_dotted else 1.0)
            last_duration = duration
        else:
            duration = last_duration

        if pitch_tok == "r":
            cursor += duration
            continue

        if pitch_tok not in _LP_PITCH:
            continue
        pc = _LP_PITCH[pitch_tok]

        if is_relative:
            curr_letter_idx = _LP_LETTER_INDEX.get(pitch_tok[0], 0)
            diff = curr_letter_idx - prev_letter_idx
            octave = prev_octave
            if diff > 3:
                octave -= 1
            elif diff < -3:
                octave += 1
            octave += octs.count("'") - octs.count(",")
            prev_letter_idx = curr_letter_idx
            prev_octave = octave
        else:
            octave = 3 + octs.count("'") - octs.count(",")

        if octave < -2 or octave > 10:
            raise ValueError(f"octave out of range (-2..10) in lilypond token: {m.group(0)!r}")

        notes.append({
            "pc": pc,
            "octave": octave,
            "start": cursor,
            "duration": duration,
            "name": NAMES_FLAT[pc],
        })
        if len(notes) > MAX_NOTES:
            raise ValueError(f"melody exceeds maximum note count ({MAX_NOTES})")
        cursor += duration
    return notes


def parse_musicxml(path_or_xml: str, is_inline: bool = False) -> list[dict]:
    if is_inline:
        xml_text = path_or_xml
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
        divisions = max(1, int(div_el.text))
    notes: list[dict] = []
    cursor = 0.0
    last_note_start = 0.0
    step_to_pc = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}

    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "divisions" and elem.text:
            divisions = max(1, int(elem.text))
        elif tag == "backup":
            dur_el = elem.find("duration")
            if dur_el is not None and dur_el.text:
                cursor = max(0.0, cursor - (int(dur_el.text) / divisions))
        elif tag == "forward":
            dur_el = elem.find("duration")
            if dur_el is not None and dur_el.text:
                cursor += int(dur_el.text) / divisions
        elif tag == "note":
            is_rest = elem.find("rest") is not None
            is_chord = elem.find("chord") is not None
            dur_el = elem.find("duration")
            if dur_el is None or not dur_el.text:
                continue
            duration = _validate_duration(int(dur_el.text) / divisions, "musicxml note")
            note_start = last_note_start if is_chord else cursor
            if not is_chord:
                last_note_start = cursor
                cursor += duration
            if is_rest:
                continue
            pitch_el = elem.find("pitch")
            if pitch_el is None:
                continue
            step = pitch_el.findtext("step", default="C").lower()
            alter = int(pitch_el.findtext("alter", default="0"))
            octave = int(pitch_el.findtext("octave", default="4"))
            pc = (step_to_pc.get(step, 0) + alter) % 12
            notes.append({
                "pc": pc,
                "octave": octave,
                "start": note_start,
                "duration": duration,
                "name": NAMES_FLAT[pc],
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

    if not allow_files and (fmt == "midi" or _looks_like_filepath(input_arg)):
        raise ValueError("file path access is disabled in web mode; provide inline melody text, lilypond, or musicxml")

    # Not an existing file on disk: check if it looks like a missing file path vs inline content
    if fmt == "midi" or (fmt is None and _looks_like_filepath(input_arg)):
        raise FileNotFoundError(f"file not found: {input_arg}")

    resolved_fmt = fmt or "text"
    if resolved_fmt == "text":
        return parse_text(input_arg)
    elif resolved_fmt == "lilypond":
        return parse_lilypond(input_arg)
    elif resolved_fmt == "musicxml":
        if input_arg.strip().startswith("<"):
            return parse_musicxml(input_arg, is_inline=True)
        raise FileNotFoundError(f"file not found: {input_arg}")
    else:
        raise FileNotFoundError(f"file not found: {input_arg}")


def render(notes: list[dict]) -> str:
    lines = [
        "| i | pitch | octave | start (quarter notes) | duration | pitch class |",
        "|---|---|---|---|---|---|",
    ]
    for i, n in enumerate(notes):
        oct_str = str(n["octave"]) if n["octave"] is not None else "-"
        lines.append(
            f"| {i} | {n['name']} | {oct_str} | {n['start']:.3f} | {n['duration']:.3f} | {n['pc']} |"
        )
    return "\n".join(lines)


def format_parsed_melody(notes: list[dict]) -> str:
    lines = ["# parsed melody", "", f"note count: {len(notes)}"]
    if notes:
        total_dur = max(n["start"] + n["duration"] for n in notes)
        lines.append(f"total duration: {total_dur:.3f} quarter notes")
        pc_counts: dict[int, float] = {}
        for n in notes:
            pc_counts[n["pc"]] = pc_counts.get(n["pc"], 0.0) + n["duration"]
        ranked = sorted(pc_counts.items(), key=lambda kv: -kv[1])
        lines.append("pitch class weight (by total duration):")
        for pc, w in ranked[:6]:
            lines.append(f"  {NAMES_FLAT[pc]}: {w:.2f}")
    lines.append("")
    lines.append(render(notes))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="file path, or inline melody text")
    ap.add_argument("--format", choices=["text", "midi", "lilypond", "musicxml"], default=None)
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

    print(format_parsed_melody(notes))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return run_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
