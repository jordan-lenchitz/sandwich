#!/usr/bin/env python3
"""
sandwich.py - Unified CLI for the sandwich music theory toolkit.
100% Python standard library (zero mandatory external dependencies).
"""

import argparse
import contextlib
import io
import json
import os
import shlex
import sys
import threading
from typing import Optional, Union

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import melody_parser
import section_grid
import tritone_subs
from core import (
    detect_enharmonic_preference,
    detect_key,
    format_table,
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

ALLOWED_SUBCOMMANDS = (
    "parse", "grid", "subs", "key", "harmonize",
    "generate", "negative", "modulate",
)
MAX_COMMAND_LENGTH = 2000
MAX_COMMAND_TOKENS = 256
_EXEC_LOCK = threading.Lock()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sandwich.py",
        description="sandwich: a little music theory cli",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Parse subcommand
    parse_parser = subparsers.add_parser("parse", help="Parse a melody file or inline string")
    parse_parser.add_argument("input", help="File path or quoted inline text / LilyPond / MusicXML")
    parse_parser.add_argument("--format", choices=["text", "midi", "lilypond", "musicxml"], default=None)
    parse_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Grid subcommand
    grid_parser = subparsers.add_parser("grid", help="Generate a balanced recursive song structure grid")
    grid_parser.add_argument("--length-sec", type=float, required=True)
    grid_parser.add_argument("--tempo", type=float, required=True)
    grid_parser.add_argument("--meter", required=True)
    grid_parser.add_argument("--ostinato-bars", type=int, default=4)
    grid_parser.add_argument("--top", required=True)
    grid_parser.add_argument("--sub", default="")
    grid_parser.add_argument("--subsub", default="")
    grid_parser.add_argument("--sub3", default="")
    grid_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Subs subcommand
    subs_parser = subparsers.add_parser("subs", help="Find tritone substitutions with guide-tone analysis")
    subs_parser.add_argument("pitches_pos", nargs="?", help="Pitches (space or comma separated)")
    subs_parser.add_argument("--pitches", help="Pitches")
    subs_parser.add_argument("--root", help="Root pitch class")
    subs_parser.add_argument("--quality", help="Chord quality")
    subs_parser.add_argument("--target", default=None, help="Optional resolution target root (e.g. C, F#)")
    subs_parser.add_argument("--label", help="Optional label")
    subs_parser.add_argument("--top", type=int, default=10, help="Number of candidates")
    subs_parser.add_argument("--all-qualities", action="store_true", help="Include triads, 7ths, 9ths, and shells")
    subs_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Key subcommand
    key_parser = subparsers.add_parser("key", help="Detect key/scale using Krumhansl-Schmuckler + modal scoring")
    key_parser.add_argument("pitches", help="Pitches (space or comma separated)")
    key_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Harmonize subcommand
    harm_parser = subparsers.add_parser("harmonize", help="Viterbi functional harmonization for a melody")
    harm_parser.add_argument("input", help="File path or quoted text")
    harm_parser.add_argument("--format", choices=["text", "midi", "lilypond", "musicxml"], default=None)
    harm_parser.add_argument("--voicing", choices=["closed", "drop2", "drop3", "smooth"], help="Voicing style")
    harm_parser.add_argument("--sevenths", action="store_true", help="Use diatonic 7th chords")
    harm_parser.add_argument("--key", default=None, help="Override key detection (e.g. 'C major', 'a minor')")
    harm_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Generate subcommand
    gen_parser = subparsers.add_parser("generate", help="Procedurally generate a multi-section song from a vamp")
    gen_parser.add_argument("vamp", help="Vamp chords (separated by | or ,)")
    gen_parser.add_argument("--form", default="ABAB", help="Song form (e.g. ABACADA)")
    gen_parser.add_argument("--voicing", choices=["closed", "drop2", "drop3", "smooth"], help="Voicing style")
    gen_parser.add_argument("--seed", type=int, default=None, help="Optional random seed for reproducible output")
    gen_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Negative subcommand
    neg_parser = subparsers.add_parser("negative", help="Perform negative harmony reflection")
    neg_parser.add_argument("input", help="Pitches (space or comma separated) or melody text")
    neg_parser.add_argument("--key", required=True, help="Key root or key string (e.g. C, 'C major', 'a minor', Eb)")
    neg_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Modulate subcommand
    mod_parser = subparsers.add_parser("modulate", help="Analyze modulation & functional voice-leading between keys")
    mod_parser.add_argument("from_key", help="Starting key (e.g. 'C major', 'g# minor', 'bbm')")
    mod_parser.add_argument("to_key", help="Target key (e.g. 'G major', 'f#m')")
    mod_parser.add_argument("--picardy", action="store_true", help="Include Picardy third (#3) of a minor start key")
    mod_parser.add_argument("--harmonic-minor", action="store_true", help="Include harmonic-minor leading tone (#7)")
    mod_parser.add_argument("--all-24", action="store_true", help="Include exhaustive 24-key smoothness ranking")
    mod_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    return parser


_CLI_PARSER = build_parser()


def _json_safe_modulation(res: dict) -> dict:
    out = dict(res)
    if out.get("target_v7"):
        out["target_v7"] = {**out["target_v7"], "pcs": sorted(out["target_v7"]["pcs"])}
    if out.get("tritone_sub_v7"):
        out["tritone_sub_v7"] = {**out["tritone_sub_v7"], "pcs": sorted(out["tritone_sub_v7"]["pcs"])}
    if out.get("dim7_pivot"):
        out["dim7_pivot"] = {**out["dim7_pivot"], "pcs": sorted(out["dim7_pivot"]["pcs"])}
    return out


def dispatch(args: argparse.Namespace, allow_files: bool = True) -> int:
    if args.command == "parse":
        return melody_parser.run_from_args(args, allow_files=allow_files)

    elif args.command == "grid":
        return section_grid.run_from_args(args)

    elif args.command == "subs":
        return tritone_subs.run_from_args(args)

    elif args.command == "key":
        try:
            raw_pitches = args.pitches.replace(",", " ").split()
            if not raw_pitches:
                raise ValueError("no pitches provided")
            pcs = [parse_pitch_class(p) for p in raw_pitches]
            pref = detect_enharmonic_preference(raw_pitches)
            results = detect_key(pcs, prefer_sharps_hint=pref)
            if getattr(args, "as_json", False):
                print(json.dumps({"pitches": pcs, "candidates": results[:12]}, indent=2))
                return 0
            print("Key Detection Results")
            print()
            rows = [
                [r["name"], f"{r['score']:.3f}", f"{r['correlation']:+.2f}", f"{r['in_scale_ratio'] * 100:.0f}%"]
                for r in results[:10]
            ]
            print(format_table(["Key/Scale", "Score", "Correlation", "In-Scale Fit"], rows, right_align={1, 2, 3}))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0

    elif args.command == "harmonize":
        try:
            notes = melody_parser.load_melody(args.input, args.format, allow_files=allow_files)
            if not notes:
                raise ValueError("no notes found to harmonize")
            results = harmonize(
                notes,
                voicing_style=args.voicing,
                include_sevenths=getattr(args, "sevenths", False),
                key=getattr(args, "key", None),
            )
        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

        if getattr(args, "as_json", False):
            serializable = [{**r, "pcs": sorted(r["pcs"])} for r in results]
            print(json.dumps({
                "key": results[0].get("key", "unknown") if results else "unknown",
                "voicing_style": args.voicing,
                "events": serializable,
            }, indent=2))
            return 0

        detected_key = results[0].get("key", "unknown") if results else "unknown"
        print("Suggested Harmonization")
        print(f"Key: {detected_key}")
        if args.voicing:
            print(f"Voicing Style: {args.voicing}")
            print()
            rows = [
                [f"{r['start']:.2f}", r["melody_note"], r["chord"], r["roman"], r["voicing_name"]]
                for r in results
            ]
            print(format_table(["Start", "Note", "Chord", "Roman", "Voicing"], rows, right_align={0}))
        else:
            print()
            rows = [
                [f"{r['start']:.2f}", r["melody_note"], r["chord"], r["roman"]]
                for r in results
            ]
            print(format_table(["Start", "Note", "Chord", "Roman"], rows, right_align={0}))
        return 0

    elif args.command == "generate":
        try:
            vamp_pcs = parse_vamp(args.vamp)
            raw_tokens = [t for t in args.vamp.replace("|", " ").replace(",", " ").split() if t.strip()]
            pref = detect_enharmonic_preference(raw_tokens)
            prefer_sharps = bool(pref) if pref is not None else False
            song = generate_song(vamp_pcs, args.form, seed=args.seed)

            if getattr(args, "as_json", False):
                prev_voicing: list[int] = []
                out_sections = []
                for entry in song:
                    bars = []
                    for i, chord_pcs in enumerate(entry["vamp"]):
                        info = identify_chord(chord_pcs, prefer_sharps=prefer_sharps)
                        if args.voicing == "smooth":
                            voicing = optimize_voice_leading(prev_voicing, chord_pcs, root=info["root"])
                        elif args.voicing:
                            voicing = generate_voicing(chord_pcs, style=args.voicing, root=info["root"])
                        else:
                            voicing = None
                        if voicing:
                            prev_voicing = voicing
                        bars.append({
                            "bar": i + 1,
                            "symbol": info["symbol"],
                            "spelling": info.get("spelling") or name_pitch_set(chord_pcs, prefer_sharps=prefer_sharps),
                            "pcs": sorted(chord_pcs),
                            "voicing": voicing,
                            "voicing_name": name_voicing(voicing, prefer_sharps=prefer_sharps) if voicing else None,
                        })
                    out_sections.append({
                        "section": entry["section"],
                        "rules": entry["rules"],
                        "bars": bars,
                    })
                print(json.dumps({
                    "form": args.form.upper(),
                    "voicing": args.voicing,
                    "seed": args.seed,
                    "sections": out_sections,
                }, indent=2))
                return 0

            print(f"Generated Song: {args.form.upper()}")
            if args.voicing:
                print(f"Voicing Style: {args.voicing}")
            print()

            prev_voicing = []
            for entry in song:
                print(f"Section {entry['section']} ({', '.join(entry['rules'])})")
                cols = ["Bar", "Chord", "Pitches"]
                if args.voicing:
                    cols.append("Voicing")

                rows = []
                for i, chord_pcs in enumerate(entry["vamp"]):
                    info = identify_chord(chord_pcs, prefer_sharps=prefer_sharps)
                    pitches_str = info.get("spelling") or name_pitch_set(chord_pcs, prefer_sharps=prefer_sharps)
                    row = [f"{i + 1}", info["symbol"], pitches_str]

                    if args.voicing == "smooth":
                        voicing = optimize_voice_leading(prev_voicing, chord_pcs, root=info["root"])
                    elif args.voicing:
                        voicing = generate_voicing(chord_pcs, style=args.voicing, root=info["root"])
                    else:
                        voicing = None

                    if voicing:
                        prev_voicing = voicing
                        row.append(name_voicing(voicing, prefer_sharps=prefer_sharps))

                    rows.append(row)

                print(format_table(cols, rows, right_align={0}))
                print()
        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0

    elif args.command == "negative":
        try:
            key_info = parse_key_string(args.key)
            root = key_info["root"]
            prefer_sharps = key_prefers_sharps(root, key_info["scale"], key_info.get("root_name"))
            notes = melody_parser.parse_text(args.input)
            if not notes:
                raise ValueError("no pitches found in input")

            pcs = [n["pc"] for n in notes]
            neg_pcs = negative_transform(pcs, root)

            has_octaves = any(n["octave"] is not None for n in notes)
            orig_tokens = []
            neg_tokens = []
            orig_midis: list[Optional[int]] = []
            neg_midis_out: list[Optional[int]] = []

            if has_octaves:
                midi_notes = [
                    n["pc"] + 12 * ((n["octave"] if n["octave"] is not None else 4) + 1)
                    for n in notes
                ]
                neg_midis = negative_transform_midi(midi_notes, root)
                for n, om, neg_m, npc in zip(notes, midi_notes, neg_midis, neg_pcs, strict=True):
                    if n["octave"] is not None:
                        orig_tokens.append(f"{n['name']}{n['octave']}")
                        neg_tokens.append(name_pitch_with_octave(neg_m, prefer_sharps=prefer_sharps))
                        orig_midis.append(om)
                        neg_midis_out.append(neg_m)
                    else:
                        orig_tokens.append(n["name"])
                        neg_tokens.append(name_pitch(npc, prefer_sharps=prefer_sharps))
                        orig_midis.append(None)
                        neg_midis_out.append(None)
            else:
                for n, npc in zip(notes, neg_pcs, strict=True):
                    orig_tokens.append(n["name"])
                    neg_tokens.append(name_pitch(npc, prefer_sharps=prefer_sharps))
                    orig_midis.append(None)
                    neg_midis_out.append(None)

            unique_orig = set(pcs)
            unique_neg = set(neg_pcs)
            # Only label as a chord when pitch-class set is chord-sized (2..5 unique PCs)
            orig_label = identify_chord(unique_orig, prefer_sharps=prefer_sharps)["symbol"] if 2 <= len(unique_orig) <= 5 else None
            neg_label = identify_chord(unique_neg, prefer_sharps=prefer_sharps)["symbol"] if 2 <= len(unique_neg) <= 5 else None

            axis_low = name_pitch((root + 3) % 12, prefer_sharps=False)
            axis_high = name_pitch((root + 4) % 12, prefer_sharps=prefer_sharps)

            if getattr(args, "as_json", False):
                print(json.dumps({
                    "key": key_info["name"],
                    "root": root,
                    "axis": f"{axis_low} | {axis_high}",
                    "original": {
                        "tokens": orig_tokens,
                        "pcs": pcs,
                        "midis": orig_midis,
                        "chord": orig_label,
                    },
                    "negative": {
                        "tokens": neg_tokens,
                        "pcs": neg_pcs,
                        "midis": neg_midis_out,
                        "chord": neg_label,
                    },
                }, indent=2))
                return 0

            print(f"Negative Harmony (Key: {key_info['name']}, axis: {axis_low} | {axis_high})")
            orig_suffix = f" ({orig_label})" if orig_label else f" ({len(unique_orig)}-note collection)"
            neg_suffix = f" ({neg_label})" if neg_label else f" ({len(unique_neg)}-note collection)"
            print(f"Original: {' '.join(orig_tokens)}{orig_suffix}")
            print(f"Negative: {' '.join(neg_tokens)}{neg_suffix}")
        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0

    elif args.command == "modulate":
        try:
            k1 = parse_key_string(args.from_key)
            k2 = parse_key_string(args.to_key)

            mod_results = suggest_modulation(
                k1,
                k2,
                picardy_third=getattr(args, "picardy", False),
                include_harmonic_minor=getattr(args, "harmonic_minor", False),
            )
            all24 = rank_all_modulations(k1) if getattr(args, "all_24", False) else None

            if getattr(args, "as_json", False):
                payload = _json_safe_modulation(mod_results)
                if all24 is not None:
                    payload["all_24_ranking"] = all24
                print(json.dumps(payload, indent=2))
                return 0

            e_sharps = key_prefers_sharps(k2["root"], k2["scale"], k2.get("root_name"))
            print(f"Modulation: {k1['name']} -> {k2['name']}")
            print(f"Voice-Leading Profile: {mod_results['smoothness']}")
            meta_parts = [f"Smoothness Index: {mod_results['smoothness_score']:.2f}"]
            if mod_results.get("fifths"):
                f_info = mod_results["fifths"]
                meta_parts.append(f"Circle-of-Fifths Delta: {f_info['minimal_delta']:+d}# (dist {f_info['distance']})")
            meta_parts.append(
                f"Common Tones: {mod_results['common_tone_count']} "
                f"(primary preserved: {mod_results['primary_preserved']}, secondary overlap: {mod_results['secondary_overlap']})"
            )
            print(f"Metrics: {' | '.join(meta_parts)}")
            print()

            print("Pivot Chords")
            if mod_results["pivots"]:
                pivot_rows = [[p["name"], p["roman_start"], p["roman_end"]] for p in mod_results["pivots"]]
                print(format_table(["Chord", "Function in Start Key", "Function in Target Key"], pivot_rows))
            else:
                print("No direct diatonic pivot chords found.")

            print()
            print("Dominant, Tritone-Sub & Enharmonic Approaches")
            v7 = mod_results["target_v7"]
            tt = mod_results["tritone_sub_v7"]
            v7_pitches = v7.get("spelling") or name_pitch_set(v7["pcs"], prefer_sharps=e_sharps)
            tt_pitches = tt.get("spelling") or name_pitch_set(tt["pcs"], prefer_sharps=False)
            print(f"  Secondary Dominant (V7): {v7['name']} ({v7_pitches})")
            print(f"  Tritone Substitution (bII7): {tt['name']} ({tt_pitches})")
            if mod_results.get("dim7_pivot"):
                dp = mod_results["dim7_pivot"]
                print(
                    f"  Enharmonic vii°7 Pivot: {dp['start_name']} ({dp['start_spelling']}) "
                    f"== {dp['end_name']} ({dp['end_spelling']})"
                )
            if mod_results.get("shared_tritones"):
                tt_str = ", ".join(f"{a} / {b}" for a, b in mod_results["shared_tritones"])
                print(f"  Shared Common-Tone Tritone Axis: {tt_str}")

            if mod_results.get("common_tones") or mod_results.get("extra_common_tones"):
                print()
                print("Common-Tone Functional Voice-Leading")
                ct_rows = [
                    [
                        ct["pitch"],
                        f"^{ct['degree_start']} -> ^{ct['degree_end']}",
                        ct["func_start"],
                        ct["func_end"],
                        ct["shift"],
                    ]
                    for ct in mod_results["common_tones"]
                ]
                for ect in mod_results.get("extra_common_tones", []):
                    ct_rows.append([
                        f"{ect['pitch']} ({ect['source']})",
                        f"^{ect['degree_start']} -> ^{ect['degree_end']}",
                        ect["func_start"],
                        ect["func_end"],
                        ect["shift"],
                    ])
                print(format_table(["Pitch", "Degree", "Function (Start)", "Function (Target)", "Shift"], ct_rows))

            if all24 is not None:
                print()
                print(f"All 24 Major/Minor Targets from {k1['name']} (Least -> Most Smooth)")
                rank_rows = []
                for rank_idx, rank_row in enumerate(all24, start=1):
                    f_str = f"{rank_row['fifths_delta']:+d}" if rank_row["fifths_delta"] is not None else "-"
                    rank_rows.append([
                        str(rank_idx),
                        rank_row["target"],
                        str(rank_row["common_tones"]),
                        str(rank_row["primary_preserved"]),
                        str(rank_row["secondary_overlap"]),
                        rank_row["plr_word"],
                        f_str,
                        f"{rank_row['smoothness_score']:.2f}",
                    ])
                print(format_table(
                    ["Rank", "Target Key", "Common", "Preserved", "Sec. Overlap", "PLR", "Fifths", "Score"],
                    rank_rows,
                    right_align={0, 2, 3, 4, 6, 7},
                ))

        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0

    return 2


def normalize_cli_string(command_str: str) -> list[str]:
    """Normalize a user CLI string into an argv list, stripping optional leading 'python3 sandwich.py'."""
    cmd = command_str.strip()
    for prefix in (
        "python3.15 src/sandwich.py", "python3.15 sandwich.py",
        "python3 src/sandwich.py", "python src/sandwich.py",
        "python3 sandwich.py", "python sandwich.py",
        "./sandwich.py", "sandwich.py",
    ):
        if cmd.startswith(prefix):
            cmd = cmd[len(prefix):].strip()
            break
    return shlex.split(cmd)


def execute_command(command: Union[str, list[str]], allow_files: bool = True) -> tuple[int, str, str]:
    """
    Execute a sandwich CLI command in-process and capture (exit_code, stdout, stderr).
    Thread-safe and safe for web requests without spawning subprocesses.
    """
    if isinstance(command, str) and len(command) > MAX_COMMAND_LENGTH:
        return 2, "", f"Error: Command exceeds maximum length ({MAX_COMMAND_LENGTH} characters)."
    try:
        parts = normalize_cli_string(command) if isinstance(command, str) else list(command)
    except Exception as e:
        return 2, "", f"Error parsing command: {e}"

    if len(parts) > MAX_COMMAND_TOKENS:
        return 2, "", f"Error: Command exceeds maximum token count ({MAX_COMMAND_TOKENS})."

    if not parts or parts[0] not in ALLOWED_SUBCOMMANDS:
        return (
            2,
            "",
            f"Error: Invalid or disallowed command. Available: {', '.join(ALLOWED_SUBCOMMANDS)}",
        )

    out_buf = io.StringIO()
    err_buf = io.StringIO()

    with _EXEC_LOCK:
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            try:
                args = _CLI_PARSER.parse_args(parts)
                code = dispatch(args, allow_files=allow_files)
            except SystemExit as exc:
                code = int(exc.code) if isinstance(exc.code, int) else 2
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                code = 2

    return code, out_buf.getvalue(), err_buf.getvalue()


def main(argv: Optional[list[str]] = None) -> int:
    args = _CLI_PARSER.parse_args(argv)
    return dispatch(args, allow_files=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.exit(main())
