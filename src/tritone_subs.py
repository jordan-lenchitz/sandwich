#!/usr/bin/env python3
"""
tritone_subs.py

Input a chord (pitches or root + quality) and optional resolution target.
Output candidate tritone substitution chords ranked by guide-tone tritone swap,
tritone preservation, root relation, resolution pull, and common tones.

Usage:
  python3 tritone_subs.py "ab c eb g"
  python3 tritone_subs.py --pitches "ab,c,eb,g"
  python3 tritone_subs.py --root ab --quality maj7
  python3 tritone_subs.py "g b d f" --target c --top 5
"""

import argparse
import json
import sys
from typing import Optional

from core import (
    QUALITIES,
    detect_enharmonic_preference,
    format_chord_symbol,
    format_table,
    get_spelled_pitch,
    identify_chord,
    infer_root,
    key_prefers_sharps,
    name_pitch,
    name_pitch_set,
    parse_pitch_class,
    spell_chord,
)

QUALITY_PRIORITY = {
    "7": 0, "7#11": 1, "9": 2, "13": 3, "7b9": 4, "7#9": 5, "7b13": 6, "aug7": 7,
    "9#11": 8, "13#11": 9, "7b9#11": 10,
    "m7": 11, "m7b5": 12, "m9b5": 13, "dim7": 14, "maj7": 15, "maj7#11": 16, "mmaj7": 17,
    "m9": 18, "maj9": 19, "maj9#11": 20, "augmaj7": 21, "7sus4": 22, "7sus2": 23, "maj7sus4": 24,
    "6": 25, "m6": 26, "6/9": 27, "m6/9": 28, "add9": 29, "madd9": 30,
    "m11": 31, "m13": 32, "maj13": 33,
    "maj": 34, "min": 35, "dim": 36, "aug": 37,
    "sus2": 38, "sus4": 39, "quartal3": 40, "quartal4": 41,
    "7shell": 42, "m7shell": 43, "maj7shell": 44,
}

# Idiomatic dominant tritone-sub extensions searched by default alongside 4-note / same-size chords
_DEFAULT_DOMINANT_EXTS = frozenset({"7#11", "9", "13", "7b9", "7#9", "7b13", "aug7"})


def parse_pitches(s: str) -> list[int]:
    if "," in s:
        toks = [t for t in s.split(",") if t.strip()]
    else:
        toks = s.split()
    if not toks:
        raise ValueError("no pitches provided")
    return [parse_pitch_class(t) for t in toks]


def chord_pitches(root: int, quality: str) -> tuple[int, ...]:
    if quality not in QUALITIES:
        raise ValueError(f"unknown quality: {quality}")
    return tuple(sorted({(root + iv) % 12 for iv in QUALITIES[quality]}))


def common_tones(a: set[int], b: set[int]) -> int:
    return len(a & b)


def has_tritone_relation(orig: set[int], cand: set[int]) -> bool:
    return any(((p + 6) % 12) in cand for p in orig)


def get_internal_tritones(pcs: set[int]) -> set[frozenset[int]]:
    """Find all pairs of pitch classes in the set that are a tritone (6 semitones) apart."""
    tritones = set()
    pcs_list = sorted(p % 12 for p in pcs)
    for i in range(len(pcs_list)):
        for j in range(i + 1, len(pcs_list)):
            if (pcs_list[j] - pcs_list[i]) % 12 == 6:
                tritones.add(frozenset((pcs_list[i], pcs_list[j])))
    return tritones


def _guide_tone_tritone(root: int, pcs: set[int]) -> Optional[frozenset[int]]:
    """Return the dominant 3rd-7th tritone {root+4, root+10} if both tones are present."""
    third = (root + 4) % 12
    seventh = (root + 10) % 12
    if third in pcs and seventh in pcs:
        return frozenset((third, seventh))
    return None


# Precompute full chord catalog preserving ALL 12 roots (no symmetry-breaking drop of dim7/aug roots!)
_CHORD_CATALOG: list[dict] = []
for _q_name, _intervals in QUALITIES.items():
    _iv_len = len(_intervals)
    for _r in range(12):
        _pcs_frozen = frozenset((_r + iv) % 12 for iv in _intervals)
        _pcs_set = set(_pcs_frozen)
        _CHORD_CATALOG.append({
            "root": _r,
            "quality": _q_name,
            "interval_len": _iv_len,
            "pcs_frozen": _pcs_frozen,
            "pcs": _pcs_set,
            "tritones": frozenset(get_internal_tritones(_pcs_set)),
            "guide_tritone": _guide_tone_tritone(_r, _pcs_set),
        })


def _candidate_rank_key(c: dict, prioritize_target: bool = False) -> tuple:
    is_swap = bool(c["guide_tone_swap"])
    if prioritize_target:
        return (
            -c["target_pull"],
            -int(is_swap),
            -c["preserved_tritones"],
            -c["root_priority"],
            -int(c["tritone_root"]),
            0 if is_swap else -int(c.get("exact_size", False)),
            QUALITY_PRIORITY.get(c["quality"], 99) if is_swap else -c["common_tones"],
            -c["common_tones"],
            QUALITY_PRIORITY.get(c["quality"], 99),
            c["root"],
        )
    return (
        -int(is_swap),
        -c["preserved_tritones"],
        -c["target_pull"],
        -c["root_priority"],
        -int(c["tritone_root"]),
        0 if is_swap else -int(c.get("exact_size", False)),
        QUALITY_PRIORITY.get(c["quality"], 99) if is_swap else -c["common_tones"],
        -c["common_tones"],
        QUALITY_PRIORITY.get(c["quality"], 99),
        c["root"],
    )


def generate_candidates(
    orig_pcs: set[int],
    orig_label: str,
    orig_root: Optional[int] = None,
    all_qualities: bool = False,
    target_root: Optional[int] = None,
    prefer_sharps: bool = False,
) -> list[dict]:
    """
    Enumerate candidate tritone substitutions from the full 12-root catalog.
    Deduplicates enharmonically identical pitch-class sets of the same quality by keeping
    the highest-priority functional root relative to the input chord (ensuring transposition
    equivariance for symmetric chords like dim7 and aug).
    """
    orig_frozen = frozenset(p % 12 for p in orig_pcs)
    orig_set = set(orig_frozen)
    orig_tritones = get_internal_tritones(orig_set)
    orig_tritone_partners = frozenset((p + 6) % 12 for p in orig_frozen)
    orig_size = len(orig_frozen)

    actual_root = (orig_root % 12) if orig_root is not None else infer_root(orig_set)
    orig_guide = _guide_tone_tritone(actual_root, orig_set)
    tritone_of_root = (actual_root + 6) % 12
    tritone_of_fifth = (actual_root + 7 + 6) % 12

    # When an explicit target is given that the input chord's own tritone does NOT resolve to
    # (e.g. G7 with target E), prioritize candidates that actually pull into the requested target.
    orig_resolves_to_target = (
        target_root is not None
        and orig_guide is not None
        and (target_root % 12) in ((actual_root + 5) % 12, (actual_root - 1) % 12)
    )
    prioritize_target = (target_root is not None) and (not orig_resolves_to_target)

    # Deduplicate by (quality, pcs_frozen) choosing the functionally best root for this input!
    best_by_q_pcs: dict[tuple[str, frozenset[int]], dict] = {}

    for entry in _CHORD_CATALOG:
        q = entry["quality"]
        r = entry["root"]
        # Same-root chords (e.g. Gaug7 or G7#11 for G7) are recolorings/extensions, never substitutions
        if r == actual_root:
            continue
        if not all_qualities:
            allowed_ext = _DEFAULT_DOMINANT_EXTS if orig_guide is not None else frozenset({"7#11", "7b9"})
            if entry["interval_len"] not in (4, orig_size) and q not in allowed_ext:
                continue
            if q.endswith("shell") and orig_size >= 4:
                continue

        pcs_frozen = entry["pcs_frozen"]
        if pcs_frozen == orig_frozen:
            continue
        if not (orig_tritone_partners & pcs_frozen):
            continue

        if r == tritone_of_root:
            root_priority = 2
        elif r == tritone_of_fifth:
            root_priority = 1
        else:
            root_priority = 0

        preserved = len(orig_tritones & entry["tritones"])
        cand_guide = entry["guide_tritone"]
        guide_swap = (
            orig_guide is not None
            and cand_guide is not None
            and orig_guide == cand_guide
            and r == tritone_of_root
        )

        # Resolution pull toward optional target tonic/chord root
        target_pull = 0
        if target_root is not None:
            t_r = target_root % 12
            if r == (t_r + 1) % 12 and cand_guide is not None:
                target_pull = 2  # bII7 resolving down by half-step to target
            elif r == (t_r + 7) % 12 and cand_guide is not None:
                target_pull = 2  # V7 resolving down by 5th to target
            elif r == (t_r - 1) % 12 and q in ("dim7", "dim", "m7b5"):
                target_pull = 1  # vii°7 leading-tone approach

        # Choose clean root spelling:
        # - Leading-tone approaches (target_pull == 1) use the target key's 7th degree (e.g. f#dim7 -> G)
        # - Diminished / half-diminished chords on C#, F#, G# and minor chords on F# avoid double-flat spellings
        # - Dominant bII7 subs stay flat unless sharp input dictates otherwise
        _dim_like = q in ("dim", "dim7", "m7b5", "m9b5")
        _min_like = q.startswith("m") and not q.startswith("maj")
        if target_pull == 1 and target_root is not None:
            t_name = name_pitch(target_root % 12, prefer_sharps=key_prefers_sharps(target_root % 12, "major"))
            r_name = get_spelled_pitch(t_name, 6, r)
            if len(r_name) > 2:
                r_name = name_pitch(r, prefer_sharps=(r in (1, 6, 8)))
        elif _dim_like and r in (1, 6, 8):
            r_name = name_pitch(r, prefer_sharps=True)
        elif _min_like and r == 6:
            r_name = "f#"
        else:
            cand_sharps = prefer_sharps and r not in (10, 3, 8)
            r_name = name_pitch(r, prefer_sharps=cand_sharps)

        cand = {
            "label": format_chord_symbol(r, q, root_name=r_name),
            "spelling": spell_chord(r_name, q, entry["pcs"]),
            "root": r,
            "quality": q,
            "pcs": set(pcs_frozen),
            "common_tones": len(orig_frozen & pcs_frozen),
            "exact_size": len(pcs_frozen) == orig_size and not q.endswith("shell"),
            "preserved_tritones": preserved,
            "guide_tone_swap": guide_swap,
            "target_pull": target_pull,
            "tritone_root": r in orig_tritone_partners,
            "root_priority": root_priority,
        }

        dedup_key = (q, pcs_frozen)
        prev = best_by_q_pcs.get(dedup_key)
        if prev is None or _candidate_rank_key(cand, prioritize_target) < _candidate_rank_key(prev, prioritize_target):
            best_by_q_pcs[dedup_key] = cand

    return list(best_by_q_pcs.values())


def rank_candidates(cands: list[dict], prioritize_target: bool = False) -> list[dict]:
    return sorted(cands, key=lambda c: _candidate_rank_key(c, prioritize_target=prioritize_target))


def analyze_tritone_subs(
    orig_pcs: set[int],
    orig_label: Optional[str] = None,
    orig_root: Optional[int] = None,
    all_qualities: bool = False,
    target_root: Optional[int] = None,
    target_name: Optional[str] = None,
    prefer_sharps: Optional[bool] = None,
    top_n: int = 10,
) -> dict:
    """Return structured tritone-substitution analysis for CLI and web API."""
    norm_pcs = {p % 12 for p in orig_pcs}
    resolved_prefer_sharps = bool(prefer_sharps) if prefer_sharps is not None else False
    info = identify_chord(norm_pcs, preferred_root=orig_root, prefer_sharps=resolved_prefer_sharps)
    actual_root = (orig_root % 12) if orig_root is not None else info["root"]
    label = orig_label or info["symbol"]

    orig_guide = _guide_tone_tritone(actual_root, norm_pcs)
    orig_resolves_to_target = (
        target_root is not None
        and orig_guide is not None
        and (target_root % 12) in ((actual_root + 5) % 12, (actual_root - 1) % 12)
    )
    prioritize_target = (target_root is not None) and (not orig_resolves_to_target)

    cands = rank_candidates(
        generate_candidates(
            norm_pcs,
            label,
            orig_root=actual_root,
            all_qualities=all_qualities,
            target_root=target_root,
            prefer_sharps=resolved_prefer_sharps,
        ),
        prioritize_target=prioritize_target,
    )

    # Related ii-V tritone substitution hint when input has a dominant 3rd-7th tritone
    # and target_root (if provided) matches either V7->I or bII7->I resolution.
    ii_v_pair = None
    if orig_guide is not None:
        v_tonic = (actual_root + 5) % 12
        b2_tonic = (actual_root - 1) % 12
        resolved_tonic: Optional[int] = None
        if target_root is None or (target_root % 12) == v_tonic:
            resolved_tonic = v_tonic
        elif (target_root % 12) == b2_tonic:
            resolved_tonic = b2_tonic

        if resolved_tonic is not None:
            sub_root = (actual_root + 6) % 12
            rel_ii_orig = (actual_root + 7) % 12
            rel_ii_sub = (sub_root + 7) % 12

            # Preserve explicit flat/sharp preference from input (e.g. gb7 -> dbm7 -> gb7 -> cb),
            # while letting neutral inputs (e.g. b7 -> e) follow the resolved tonic's key signature.
            if prefer_sharps is False:
                tonic_sharps = False if resolved_tonic in (11, 6, 1) else key_prefers_sharps(resolved_tonic, "major")
                orig_root_name = name_pitch(actual_root, prefer_sharps=False)
            elif prefer_sharps is True:
                tonic_sharps = True
                orig_root_name = name_pitch(actual_root, prefer_sharps=True)
            else:
                tonic_sharps = key_prefers_sharps(resolved_tonic, "major")
                orig_root_name = name_pitch(actual_root, prefer_sharps=tonic_sharps)

            rel_ii_orig_name = get_spelled_pitch(orig_root_name, 4, rel_ii_orig)
            if len(rel_ii_orig_name) > 2:
                rel_ii_orig_name = name_pitch(rel_ii_orig, prefer_sharps=tonic_sharps)

            sub_prefer_sharps = tonic_sharps if resolved_tonic == b2_tonic else False
            sub_root_name = name_pitch(sub_root, prefer_sharps=sub_prefer_sharps)
            rel_ii_sub_name = get_spelled_pitch(sub_root_name, 4, rel_ii_sub)
            if len(rel_ii_sub_name) > 2:
                rel_ii_sub_name = name_pitch(rel_ii_sub, prefer_sharps=sub_prefer_sharps)

            if target_name and (target_root is not None) and (target_root % 12) == resolved_tonic:
                tonic_name = target_name.strip().lower()
            elif resolved_tonic == v_tonic:
                tonic_name = get_spelled_pitch(orig_root_name, 3, resolved_tonic)
                if len(tonic_name) > 2:
                    tonic_name = name_pitch(resolved_tonic, prefer_sharps=tonic_sharps)
            else:
                tonic_name = get_spelled_pitch(sub_root_name, 3, resolved_tonic)
                if len(tonic_name) > 2:
                    tonic_name = name_pitch(resolved_tonic, prefer_sharps=tonic_sharps)

            ii_v_pair = {
                "original_ii_v": (
                    f"{format_chord_symbol(rel_ii_orig, 'm7', root_name=rel_ii_orig_name)} -> "
                    f"{format_chord_symbol(actual_root, '7', root_name=orig_root_name)} -> {tonic_name}"
                ),
                "tritone_ii_v": (
                    f"{format_chord_symbol(rel_ii_sub, 'm7', root_name=rel_ii_sub_name)} -> "
                    f"{format_chord_symbol(sub_root, '7', root_name=sub_root_name)} -> {tonic_name}"
                ),
                "shared_guide_tones": [
                    get_spelled_pitch(orig_root_name, 2, (actual_root + 4) % 12),
                    get_spelled_pitch(orig_root_name, 6, (actual_root + 10) % 12),
                ],
            }

    annotated = []
    for c in cands[:top_n]:
        notes = []
        if c["guide_tone_swap"]:
            notes.append("3rd<->7th guide-tone swap")
        elif c["preserved_tritones"] > 0:
            notes.append("preserves tritone")

        if c["target_pull"] == 2:
            notes.append("resolves to target")
        elif c["target_pull"] == 1:
            notes.append("leading-tone approach to target")

        if c["root_priority"] == 2:
            notes.append("tritone of root")
        elif c["root_priority"] == 1:
            notes.append("tritone of fifth")
        elif c["tritone_root"]:
            notes.append("tritone of chord member")

        if c["common_tones"] >= 3:
            notes.append("smooth")
        elif c["common_tones"] == 2:
            notes.append("classic chromatic")
        elif c["common_tones"] == 1:
            notes.append("strict tritone feel")
        else:
            notes.append("jarring; structural use")

        annotated.append({
            **c,
            "pcs_list": sorted(c["pcs"]),
            "notes": notes,
        })

    resolved_target_name: Optional[str] = None
    if target_root is not None:
        if target_name and target_name.strip():
            resolved_target_name = target_name.strip().lower()
        else:
            t_sharps = key_prefers_sharps(target_root % 12, "major")
            resolved_target_name = name_pitch(target_root % 12, prefer_sharps=t_sharps)

    return {
        "original": {
            "label": label,
            "root": actual_root,
            "symbol": info["symbol"],
            "spelling": info["spelling"],
            "pcs": sorted(norm_pcs),
            "has_guide_tritone": orig_guide is not None,
            "internal_tritones": [sorted(t) for t in get_internal_tritones(norm_pcs)],
        },
        "target_root": target_root % 12 if target_root is not None else None,
        "target_name": resolved_target_name,
        "ii_v_pair": ii_v_pair,
        "candidates": annotated,
    }


def render_table(
    orig_label: str,
    orig_pcs: set[int],
    cands: list[dict],
    top_n: int,
    ii_v_pair: Optional[dict] = None,
    prefer_sharps: bool = False,
    orig_spelling: Optional[str] = None,
) -> str:
    pitches_disp = orig_spelling or name_pitch_set(orig_pcs, prefer_sharps=prefer_sharps)
    lines = [
        f"Tritone substitution candidates for {orig_label}",
        "",
        f"Original pitch classes: {pitches_disp}",
    ]
    if ii_v_pair:
        lines.append(
            f"Related ii-V pair: {ii_v_pair['original_ii_v']}  =>  {ii_v_pair['tritone_ii_v']}"
        )
    rows: list[list[str]] = []
    for c in cands[:top_n]:
        notes = c.get("notes")
        if notes is None:
            notes = []
            if c.get("guide_tone_swap"):
                notes.append("3rd<->7th guide-tone swap")
            elif c["preserved_tritones"] > 0:
                notes.append("preserves tritone")
            if c["root_priority"] == 2:
                notes.append("tritone of root")
            elif c["root_priority"] == 1:
                notes.append("tritone of fifth")
            elif c["tritone_root"]:
                notes.append("tritone of input chord member")
            if c["common_tones"] >= 3:
                notes.append("smooth")
            elif c["common_tones"] == 2:
                notes.append("classic chromatic")
            elif c["common_tones"] == 1:
                notes.append("strict tritone feel")
            else:
                notes.append("jarring; structural use")

        rows.append([
            str(c["label"]),
            c.get("spelling") or name_pitch_set(c["pcs"]),
            str(c["common_tones"]),
            "; ".join(notes),
        ])
    lines.append("")
    lines.append(format_table(["Candidate", "Pitches", "Common Tones", "Notes"], rows, right_align={2}))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pitches_pos", nargs="?", help="positional pitches, space or comma separated")
    ap.add_argument("--pitches", help="comma or space separated pitch class names")
    ap.add_argument("--root", help="root pitch class name (used with --quality)")
    ap.add_argument("--quality", help="chord quality from the library (e.g. maj7, m7, 7, m7b5, dim7)")
    ap.add_argument("--target", default=None, help="optional resolution target root (e.g. C, F#)")
    ap.add_argument("--label", default=None, help="optional human label for the original chord")
    ap.add_argument("--top", type=int, default=10, help="how many candidates to return (default 10)")
    ap.add_argument("--all-qualities", action="store_true", help="include triads, 7ths, 9ths, and shells regardless of input size")
    ap.add_argument("--svg", default=None, metavar="PATH", help="write keyboard grand-staff SVG to PATH (or '-' for stdout)")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON output")
    return ap


def run_from_args(args: argparse.Namespace, allow_files: bool = True) -> int:
    if args.top <= 0 or args.top > 100:
        print("error: --top must be between 1 and 100", file=sys.stderr)
        return 2

    target_root: Optional[int] = None
    target_name: Optional[str] = getattr(args, "target", None)
    if target_name:
        try:
            target_root = parse_pitch_class(target_name)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

    prefer_sharps: Optional[bool] = None
    if args.root and args.quality:
        try:
            r = parse_pitch_class(args.root)
            pcs = set(chord_pitches(r, args.quality))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        root_low = args.root.strip().lower()
        if "#" in root_low or "x" in root_low:
            prefer_sharps = True
        elif len(root_low) > 1 and "b" in root_low[1:]:
            prefer_sharps = False
        label = args.label or f"{root_low}{args.quality}"
        analysis = analyze_tritone_subs(
            pcs,
            orig_label=label,
            orig_root=r,
            all_qualities=getattr(args, "all_qualities", False),
            target_root=target_root,
            target_name=target_name,
            prefer_sharps=prefer_sharps,
            top_n=args.top,
        )
    else:
        raw = args.pitches or args.pitches_pos
        if not raw:
            build_parser().print_help()
            return 2
        try:
            toks = [t for t in raw.replace(",", " ").split() if t.strip()]
            pcs_list = parse_pitches(raw)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        prefer_sharps = detect_enharmonic_preference(toks)
        pcs = set(pcs_list)
        label = args.label or " ".join(
            name_pitch(p, prefer_sharps=bool(prefer_sharps)) for p in sorted(pcs)
        )
        analysis = analyze_tritone_subs(
            pcs,
            orig_label=label,
            all_qualities=getattr(args, "all_qualities", False),
            target_root=target_root,
            target_name=target_name,
            prefer_sharps=prefer_sharps,
            top_n=args.top,
        )

    svg_dest = getattr(args, "svg", None)
    if svg_dest:
        from notation import emit_svg_output, render_subs_svg
        try:
            svg_str = render_subs_svg(analysis, standalone=True, max_candidates=min(args.top, 7))
            out_svg = emit_svg_output(svg_str, svg_dest, allow_files=allow_files)
        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        if out_svg is not None:
            print(out_svg, end="")
            return 0
        print(f"Wrote SVG notation to {svg_dest}")

    if getattr(args, "as_json", False):
        serializable = {
            **analysis,
            "candidates": [
                {k: v for k, v in c.items() if k != "pcs"}
                for c in analysis["candidates"]
            ],
        }
        print(json.dumps(serializable, indent=2))
    else:
        print(
            render_table(
                analysis["original"]["label"],
                pcs,
                analysis["candidates"],
                args.top,
                ii_v_pair=analysis["ii_v_pair"],
                prefer_sharps=bool(prefer_sharps),
                orig_spelling=analysis["original"]["spelling"],
            )
        )
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return run_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
