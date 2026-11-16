#!/usr/bin/env python3
"""
tritone_subs.py

input a chord
output candidate tritone substitution chords ranked by common tones with the original

usage:
  python3 tritone_subs.py "ab c eb g"
  python3 tritone_subs.py --pitches "ab,c,eb,g"
  python3 tritone_subs.py --root ab --quality maj7
  python3 tritone_subs.py --pitches "ab,c,eb,g" --top 5

output:
  a text-style table of candidates with pitch class set, common-tone count,
  tritone-relation note, and a brief comment.
"""

import argparse
import sys
from typing import Optional

from core import (
    NAMES_FLAT,
    QUALITIES,
    format_chord_symbol,
    infer_root,
    name_pitch_set,
    parse_pitch_class,
    spell_chord,
)

QUALITY_PRIORITY = {
    "7": 0, "m7": 1, "m7b5": 2, "dim7": 3, "maj7": 4, "mmaj7": 5,
    "9": 6, "m9": 7, "maj9": 8, "augmaj7": 9, "aug7": 10, "7sus4": 11,
    "6": 12, "m6": 13, "maj": 14, "min": 15, "dim": 16, "aug": 17,
    "sus2": 18, "sus4": 19, "quartal3": 20, "quartal4": 21,
}


def parse_pitches(s: str) -> list[int]:
    if "," in s:
        toks = [t for t in s.split(",") if t.strip()]
    else:
        toks = s.split()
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
    """Find all pairs of pitches in the set that are a tritone apart."""
    tritones = set()
    pcs_list = list(pcs)
    for i in range(len(pcs_list)):
        for j in range(i + 1, len(pcs_list)):
            if (pcs_list[i] - pcs_list[j]) % 12 == 6:
                tritones.add(frozenset((pcs_list[i], pcs_list[j])))
    return tritones


# Precompute chord catalog once at import time for fast candidate generation
_CHORD_CATALOG: list[dict] = []
_seen_catalog_keys: set[tuple[str, frozenset[int]]] = set()
for _q_name, _intervals in QUALITIES.items():
    _iv_len = len(_intervals)
    for _r in range(12):
        _pcs_frozen = frozenset((_r + iv) % 12 for iv in _intervals)
        _cat_key = (_q_name, _pcs_frozen)
        if _cat_key in _seen_catalog_keys:
            continue
        _seen_catalog_keys.add(_cat_key)
        _pcs_set = set(_pcs_frozen)
        _root_name = NAMES_FLAT[_r]
        _CHORD_CATALOG.append({
            "root": _r,
            "quality": _q_name,
            "interval_len": _iv_len,
            "label": format_chord_symbol(_r, _q_name),
            "spelling": spell_chord(_root_name, _q_name, _pcs_set),
            "pcs_frozen": _pcs_frozen,
            "pcs": _pcs_set,
            "tritones": frozenset(get_internal_tritones(_pcs_set)),
        })


def generate_candidates(
    orig_pcs: set[int],
    orig_label: str,
    orig_root: Optional[int] = None,
    all_qualities: bool = False,
) -> list[dict]:
    """
    Enumerate candidate substitutions from the precomputed chord catalog.
    Filters out the literal original pitch set and requires a tritone relation.
    """
    orig_frozen = frozenset(p % 12 for p in orig_pcs)
    orig_tritones = get_internal_tritones(set(orig_frozen))
    orig_tritone_partners = frozenset((p + 6) % 12 for p in orig_frozen)
    orig_size = len(orig_frozen)

    actual_root = orig_root if orig_root is not None else infer_root(set(orig_frozen))
    tritone_of_root = (actual_root + 6) % 12
    tritone_of_fifth = (actual_root + 7 + 6) % 12

    candidates = []
    for entry in _CHORD_CATALOG:
        if not all_qualities and entry["interval_len"] not in (4, orig_size):
            continue
        pcs_frozen = entry["pcs_frozen"]
        if pcs_frozen == orig_frozen:
            continue
        if not (orig_tritone_partners & pcs_frozen):
            continue

        r = entry["root"]
        if r == tritone_of_root:
            root_priority = 2
        elif r == tritone_of_fifth:
            root_priority = 1
        else:
            root_priority = 0

        candidates.append({
            "label": entry["label"],
            "spelling": entry["spelling"],
            "root": r,
            "quality": entry["quality"],
            "pcs": set(pcs_frozen),
            "common_tones": len(orig_frozen & pcs_frozen),
            "preserved_tritones": len(orig_tritones & entry["tritones"]),
            "tritone_root": r in orig_tritone_partners,
            "root_priority": root_priority,
        })
    return candidates


def rank_candidates(cands: list[dict]) -> list[dict]:
    return sorted(
        cands,
        key=lambda c: (
            -c["preserved_tritones"],
            -c["root_priority"],
            -int(c["tritone_root"]),
            -c["common_tones"],
            QUALITY_PRIORITY.get(c["quality"], 99),
            c["root"],
        ),
    )


def render_table(orig_label: str, orig_pcs: set[int], cands: list[dict], top_n: int) -> str:
    lines = [
        f"# tritone substitution candidates for {orig_label}",
        "",
        f"original pitch classes: {name_pitch_set(orig_pcs)}",
        "",
        "| candidate | pitches | common tones | notes |",
        "|---|---|---|---|",
    ]
    for c in cands[:top_n]:
        notes = []
        if c["preserved_tritones"] > 0:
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

        lines.append(
            f"| {c['label']} | {c.get('spelling') or name_pitch_set(c['pcs'])} | {c['common_tones']} | {'; '.join(notes)} |"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pitches_pos", nargs="?", help="positional pitches, space or comma separated")
    ap.add_argument("--pitches", help="comma or space separated pitch class names")
    ap.add_argument("--root", help="root pitch class name (used with --quality)")
    ap.add_argument("--quality", help="chord quality from the library (e.g. maj7, m7, 7, m7b5, dim7)")
    ap.add_argument("--label", default=None, help="optional human label for the original chord")
    ap.add_argument("--top", type=int, default=10, help="how many candidates to return (default 10)")
    ap.add_argument("--all-qualities", action="store_true", help="include triads, 7ths, and 9ths regardless of input size")
    return ap


def run_from_args(args: argparse.Namespace) -> int:
    if args.top <= 0 or args.top > 100:
        print("error: --top must be between 1 and 100", file=sys.stderr)
        return 2
    if args.root and args.quality:
        try:
            r = parse_pitch_class(args.root)
            pcs = set(chord_pitches(r, args.quality))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        label = args.label or f"{args.root.lower()}{args.quality}"
        cands = generate_candidates(pcs, label, orig_root=r, all_qualities=getattr(args, "all_qualities", False))
    else:
        raw = args.pitches or args.pitches_pos
        if not raw:
            build_parser().print_help()
            return 2
        try:
            pcs_list = parse_pitches(raw)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        pcs = set(pcs_list)
        label = args.label or " ".join(NAMES_FLAT[p] for p in sorted(pcs))
        cands = generate_candidates(pcs, label, all_qualities=getattr(args, "all_qualities", False))

    cands = rank_candidates(cands)
    print(render_table(label, pcs, cands, args.top))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return run_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
