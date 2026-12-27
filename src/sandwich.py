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
    KAPUSTIN_OP82_KEYS,
    KAPUSTIN_OP82_PICARDY_INDICES,
    RHYTHMS,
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

ALLOWED_SUBCOMMANDS = (
    "parse", "grid", "subs", "key", "harmonize",
    "generate", "negative", "modulate", "cycle",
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
    harm_parser.add_argument(
        "--rhythm",
        choices=["auto", "note", "beat", "half", "bar"],
        default="auto",
        help="Harmonic rhythm granularity (default: auto)",
    )
    harm_parser.add_argument("--sevenths", action="store_true", help="Use diatonic 7th chords")
    harm_parser.add_argument("--key", default=None, help="Override key detection (e.g. 'C major', 'a minor')")
    harm_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # Generate subcommand
    gen_parser = subparsers.add_parser("generate", help="Procedurally generate a multi-section song from a vamp")
    gen_parser.add_argument("vamp", help="Vamp chords (separated by | or ,)")
    gen_parser.add_argument("--form", default="ABAB", help="Song form (e.g. ABACADA)")
    gen_parser.add_argument("--voicing", choices=["closed", "drop2", "drop3", "smooth"], help="Voicing style")
    gen_parser.add_argument("--rhythm", choices=["four-on-the-floor", "bossa", "swing", "waltz"], help="Rhythmic pattern")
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

    # Cycle subcommand (multi-key functional voice-leading & 4-piece groups, per Lenchitz 2017)
    cyc_parser = subparsers.add_parser(
        "cycle",
        help="Analyze a multi-key cycle (Kapustin Op. 82, Shostakovich Op. 87, or custom sequence)",
    )
    cyc_parser.add_argument("--preset", choices=["kapustin", "shostakovich"], default=None)
    cyc_parser.add_argument("--keys", default=None, help="Comma-separated key sequence (e.g. 'C major, g# minor, F major, c# minor')")
    cyc_parser.add_argument("--picardy-at", default="", help="Comma-separated 1-based indices with Picardy thirds (e.g. '4,8,16')")
    cyc_parser.add_argument("--group-size", type=int, default=4, help="Group size for shared-pitch trajectory analysis (default 4)")
    cyc_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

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
            print("# Key Detection Results")
            print("| Key/Scale | Score | Correlation | In-Scale Fit |")
            print("|---|---|---|---|")
            for r in results[:10]:
                fit_pct = f"{r['in_scale_ratio'] * 100:.0f}%"
                print(f"| {r['name']} | {r['score']:.3f} | {r['correlation']:+.2f} | {fit_pct} |")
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
                harmonic_rhythm=getattr(args, "rhythm", "auto"),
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
                "harmonic_rhythm": getattr(args, "rhythm", "auto"),
                "events": serializable,
            }, indent=2))
            return 0

        detected_key = results[0].get("key", "unknown") if results else "unknown"
        print("# Suggested Harmonization")
        print(f"Key: {detected_key} | Harmonic Rhythm: {getattr(args, 'rhythm', 'auto')}")
        if args.voicing:
            print(f"Voicing Style: {args.voicing}")
            print()
            print("| Start | Note | Chord | Roman | Voicing |")
            print("|---|---|---|---|---|")
            for r in results:
                print(f"| {r['start']:.2f} | {r['melody_note']} | {r['chord']} | {r['roman']} | {r['voicing_name']} |")
        else:
            print()
            print("| Start | Note | Chord | Roman |")
            print("|---|---|---|---|")
            for r in results:
                print(f"| {r['start']:.2f} | {r['melody_note']} | {r['chord']} | {r['roman']} |")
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
                            "rhythm": RHYTHMS[args.rhythm] if args.rhythm else None,
                        })
                    out_sections.append({
                        "section": entry["section"],
                        "rules": entry["rules"],
                        "bars": bars,
                    })
                print(json.dumps({
                    "form": args.form.upper(),
                    "voicing": args.voicing,
                    "rhythm": args.rhythm,
                    "seed": args.seed,
                    "sections": out_sections,
                }, indent=2))
                return 0

            print(f"# Generated Song: {args.form.upper()}")
            if args.voicing:
                print(f"Voicing Style: {args.voicing}")
            if args.rhythm:
                print(f"Rhythmic Pattern: {args.rhythm}")
            print()

            prev_voicing = []
            for entry in song:
                print(f"## Section {entry['section']}")
                print(f"Applied Rules: {', '.join(entry['rules'])}")

                cols = ["Bar", "Chord", "Pitches"]
                if args.voicing:
                    cols.append("Voicing")
                if args.rhythm:
                    cols.append("Rhythm (Offsets)")

                print(f"| {' | '.join(cols)} |")
                print(f"| {' | '.join(['---'] * len(cols))} |")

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

                    if args.rhythm:
                        pattern = RHYTHMS[args.rhythm]
                        row.append(", ".join(str(p[0]) for p in pattern))

                    print(f"| {' | '.join(row)} |")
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

            print(f"# Negative Harmony (Key: {key_info['name']}, axis: {axis_low} | {axis_high})")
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
            print(f"# Modulation: {k1['name']} -> {k2['name']}")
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

            print("## Pivot Chords")
            if mod_results["pivots"]:
                print("| Chord | Function in Start Key | Function in Target Key |")
                print("|---|---|---|")
                for p in mod_results["pivots"]:
                    print(f"| {p['name']} | {p['roman_start']} | {p['roman_end']} |")
            else:
                print("No direct diatonic pivot chords found.")

            print()
            print("## Dominant, Tritone-Sub & Enharmonic Approaches")
            v7 = mod_results["target_v7"]
            tt = mod_results["tritone_sub_v7"]
            v7_pitches = v7.get("spelling") or name_pitch_set(v7["pcs"], prefer_sharps=e_sharps)
            tt_pitches = tt.get("spelling") or name_pitch_set(tt["pcs"], prefer_sharps=False)
            print(f"- Secondary Dominant (V7): {v7['name']} ({v7_pitches})")
            print(f"- Tritone Substitution (bII7): {tt['name']} ({tt_pitches})")
            if mod_results.get("dim7_pivot"):
                dp = mod_results["dim7_pivot"]
                print(
                    f"- Enharmonic vii°7 Pivot: {dp['start_name']} ({dp['start_spelling']}) "
                    f"== {dp['end_name']} ({dp['end_spelling']})"
                )
            if mod_results.get("shared_tritones"):
                tt_str = ", ".join(f"{a} / {b}" for a, b in mod_results["shared_tritones"])
                print(f"- Shared Common-Tone Tritone Axis: {tt_str}")

            if mod_results.get("common_tones") or mod_results.get("extra_common_tones"):
                print()
                print("## Common-Tone Functional Voice-Leading")
                print("| Pitch | Degree (Start -> Target) | Function (Start) | Function (Target) | Shift |")
                print("|---|---|---|---|---|")
                for ct in mod_results["common_tones"]:
                    deg_str = f"^{ct['degree_start']} -> ^{ct['degree_end']}"
                    print(f"| {ct['pitch']} | {deg_str} | {ct['func_start']} | {ct['func_end']} | {ct['shift']} |")
                for ect in mod_results.get("extra_common_tones", []):
                    deg_str = f"^{ect['degree_start']} -> ^{ect['degree_end']}"
                    print(f"| {ect['pitch']} ({ect['source']}) | {deg_str} | {ect['func_start']} | {ect['func_end']} | {ect['shift']} |")

            if all24 is not None:
                print()
                print(f"## All 24 Major/Minor Targets from {k1['name']} (Least -> Most Smooth)")
                print("| Rank | Target Key | Common Tones | Preserved | Sec. Overlap | PLR | Fifths | Score |")
                print("|---|---|---|---|---|---|---|---|")
                for rank_idx, rank_row in enumerate(all24, start=1):
                    f_str = f"{rank_row['fifths_delta']:+d}" if rank_row["fifths_delta"] is not None else "-"
                    print(
                        f"| {rank_idx} | {rank_row['target']} | {rank_row['common_tones']} | "
                        f"{rank_row['primary_preserved']} | {rank_row['secondary_overlap']} | "
                        f"{rank_row['plr_word']} | {f_str} | {rank_row['smoothness_score']:.2f} |"
                    )

        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0

    elif args.command == "cycle":
        try:
            preset = getattr(args, "preset", None)
            keys_arg = getattr(args, "keys", None)
            picardy_arg = getattr(args, "picardy_at", "") or ""
            group_size = getattr(args, "group_size", 4)
            if group_size < 2 or group_size > 12:
                raise ValueError("--group-size must be between 2 and 12")

            picardy_indices: set[int] = set()
            if preset == "kapustin":
                key_list = list(KAPUSTIN_OP82_KEYS)
                picardy_indices = set(KAPUSTIN_OP82_PICARDY_INDICES)
                title = "Kapustin Op. 82 (24 Preludes and Fugues)"
            elif preset == "shostakovich":
                key_list = list(SHOSTAKOVICH_OP87_KEYS)
                title = "Shostakovich Op. 87 (24 Preludes and Fugues)"
            elif keys_arg:
                key_list = [k.strip() for k in keys_arg.split(",") if k.strip()]
                title = f"Custom Key Sequence ({len(key_list)} keys)"
            else:
                key_list = list(KAPUSTIN_OP82_KEYS)
                picardy_indices = set(KAPUSTIN_OP82_PICARDY_INDICES)
                title = "Kapustin Op. 82 (24 Preludes and Fugues)"

            if picardy_arg.strip():
                picardy_indices = set()
                for tok in picardy_arg.split(","):
                    tok = tok.strip()
                    if tok:
                        idx1 = int(tok)
                        if idx1 < 1 or idx1 >= len(key_list):
                            raise ValueError(f"Picardy index out of range: {idx1}")
                        picardy_indices.add(idx1 - 1)

            analysis = analyze_key_sequence(key_list, picardy_indices=picardy_indices, group_size=group_size)

            if getattr(args, "as_json", False):
                print(json.dumps({"title": title, **analysis}, indent=2, default=lambda x: sorted(x) if isinstance(x, set) else str(x)))
                return 0

            print(f"# Key Cycle Analysis: {title}")
            plr_summary = ", ".join(f"{w}: {cnt}" for w, cnt in sorted(analysis["plr_counts"].items()))
            print(
                f"Transitions: {analysis['transition_count']} | "
                f"Avg Common Tones: {analysis['avg_common_tones']:.2f} | "
                f"Avg Smoothness: {analysis['avg_smoothness']:.2f} | "
                f"PLR Counts: {plr_summary}"
            )
            print()
            print("## Adjacent Transitions")
            print("| # | From | To | PLR | Fifths | Common Tones | Shifts | Smoothness |")
            print("|---|---|---|---|---|---|---|---|")
            for tr in analysis["transitions"]:
                shifts = ", ".join(f"{ct['pitch']} ({ct['shift']})" for ct in tr["common_tones"])
                if tr["picardy"]:
                    shifts += " [+Picardy]"
                f_str = f"{tr['fifths_delta']:+d}" if tr["fifths_delta"] is not None else "-"
                print(
                    f"| {tr['index']} | {tr['from']} | {tr['to']} | {tr['plr_word']} | "
                    f"{f_str} | {tr['common_tone_count']} | {shifts} | {tr['smoothness_score']:.2f} |"
                )

            if analysis["groups"]:
                print()
                print(f"## Groups of {group_size}: Shared-Pitch Functional Trajectories")
                print("| Group | Keys | Shared Pitch | Degree Path | Function Path |")
                print("|---|---|---|---|---|")
                for grp in analysis["groups"]:
                    keys_str = ", ".join(grp["keys"])
                    if grp["shared_trajectories"]:
                        for traj in grp["shared_trajectories"]:
                            print(
                                f"| {grp['group_index']} (#{grp['range']}) | {keys_str} | "
                                f"{traj['pitch']} | {traj['degree_path']} | {traj['function_path']} |"
                            )
                    else:
                        print(f"| {grp['group_index']} (#{grp['range']}) | {keys_str} | (none) | - | - |")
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
