#!/usr/bin/env python3
"""
section_grid.py

Input length, tempo, meter, ostinato cycle length, and a recursive structure pattern.
Output a bar grid with timestamps for every section node in the tree, preserving
identical shapes for repeated top-level section letters while balancing proportions
across sections.
"""

import argparse
import json
import math
import sys
from dataclasses import dataclass, field
from typing import Optional

from core import format_duration as fmt_time
from core import format_table

GREEK_LOWER = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]
ROMAN_NUMERALS = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii"]

MAX_TOP_SECTIONS = 64
MAX_TREE_LEAVES = 512
MAX_LENGTH_SEC = 36000.0
MAX_TEMPO = 1000.0
MAX_OSTINATO_BARS = 256
MAX_TOTAL_BARS = 50000


@dataclass
class Node:
    label: str          # display label, e.g. "A", "a", "alpha", "i"
    path: str           # full path from root, e.g. "A.a.alpha"
    children: list = field(default_factory=list)
    start_bar: int = 0
    end_bar: int = 0    # exclusive

    def is_leaf(self) -> bool:
        return not self.children


def parse_meter(s: str) -> tuple[int, int]:
    if "/" not in s:
        raise ValueError(f"bad meter (expected N/D, e.g. 4/4): {s!r}")
    n, d = s.split("/", 1)
    num, den = int(n), int(d)
    if num <= 0 or den <= 0 or num > 64 or den > 64:
        raise ValueError(f"meter values must be between 1 and 64: {s!r}")
    return num, den


def parse_kv_csv(s: str) -> dict[str, str]:
    """Parse 'A=aaba,B=aabc' into {'A': 'aaba', 'B': 'aabc'}."""
    out: dict[str, str] = {}
    for chunk in s.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise ValueError(f"bad assignment: {chunk!r}")
        k, v = chunk.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def parse_subsub(s: str) -> dict[str, list[str]]:
    """Parse 'a=alpha beta,b=alpha beta gamma' into {'a': ['alpha','beta'], ...}."""
    out: dict[str, list[str]] = {}
    for chunk in s.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise ValueError(f"bad assignment: {chunk!r}")
        k, v = chunk.split("=", 1)
        out[k.strip()] = [t for t in v.strip().split() if t]
    return out


def build_tree(
    top: str,
    subs: dict[str, str],
    subsubs: Optional[dict[str, list[str]]] = None,
    sub3s: Optional[dict[str, list[str]]] = None,
) -> Node:
    """Build the recursive section tree with bounded node/leaf counts."""
    clean_top = [ch for ch in top if ch.strip()]
    if not clean_top:
        raise ValueError("top structure must contain at least one section letter")
    if len(clean_top) > MAX_TOP_SECTIONS:
        raise ValueError(f"top structure exceeds maximum length ({MAX_TOP_SECTIONS})")

    root = Node(label="root", path="root")
    leaf_count = 0
    for top_letter in clean_top:
        upper = top_letter.upper()
        node = Node(label=upper, path=f"{upper}")
        sub_pattern = subs.get(upper) or subs.get(top_letter)
        if sub_pattern:
            for sub_letter in sub_pattern:
                if not sub_letter.strip():
                    continue
                lower = sub_letter.lower()
                sub_node = Node(label=lower, path=f"{node.path}.{lower}")
                if subsubs and lower in subsubs:
                    for greek in subsubs[lower]:
                        greek_node = Node(label=greek, path=f"{sub_node.path}.{greek}")
                        if sub3s and greek in sub3s:
                            for rn in sub3s[greek]:
                                greek_node.children.append(
                                    Node(label=rn, path=f"{greek_node.path}.{rn}")
                                )
                                leaf_count += 1
                                if leaf_count > MAX_TREE_LEAVES:
                                    raise ValueError(f"section tree exceeds maximum leaf count ({MAX_TREE_LEAVES})")
                        else:
                            leaf_count += 1
                            if leaf_count > MAX_TREE_LEAVES:
                                raise ValueError(f"section tree exceeds maximum leaf count ({MAX_TREE_LEAVES})")
                        sub_node.children.append(greek_node)
                else:
                    leaf_count += 1
                    if leaf_count > MAX_TREE_LEAVES:
                        raise ValueError(f"section tree exceeds maximum leaf count ({MAX_TREE_LEAVES})")
                node.children.append(sub_node)
        else:
            leaf_count += 1
            if leaf_count > MAX_TREE_LEAVES:
                raise ValueError(f"section tree exceeds maximum leaf count ({MAX_TREE_LEAVES})")
        root.children.append(node)
    return root


def collect_leaves(node: Node) -> list[Node]:
    if node.is_leaf():
        return [node]
    out: list[Node] = []
    for c in node.children:
        out.extend(collect_leaves(c))
    return out


def assign_bars(root: Node, total_bars: int, ostinato_bars: int) -> tuple[int, int]:
    """
    Distribute total_bars among leaves while:
    1. Preserving identical leaf counts and bar lengths for identical top-level section letters.
    2. Scaling all section letters proportionally first (so rare sections like C don't absorb
       all spare bars and explode relative to A/B).
    3. Distributing any remaining cycles evenly across eligible letters to minimize |delta|.
    """
    if ostinato_bars <= 0 or ostinato_bars > MAX_OSTINATO_BARS:
        raise ValueError(f"ostinato_bars must be between 1 and {MAX_OSTINATO_BARS}")
    if total_bars < 0 or total_bars > MAX_TOTAL_BARS:
        raise ValueError(f"total_bars exceeds maximum allowed ({MAX_TOTAL_BARS})")

    leaves = collect_leaves(root)
    if not leaves or root.is_leaf():
        return 0, 0

    occurrences_by_letter: dict[str, list[Node]] = {}
    K_by_letter: dict[str, int] = {}
    for top_node in root.children:
        L = top_node.label
        leaves_here = collect_leaves(top_node)
        if L in K_by_letter and K_by_letter[L] != len(leaves_here):
            raise ValueError(
                f"shape mismatch: letter {L} has occurrences with different "
                f"leaf counts ({K_by_letter[L]} vs {len(leaves_here)})."
            )
        K_by_letter[L] = len(leaves_here)
        occurrences_by_letter.setdefault(L, []).append(top_node)
    N_by_letter = {L: len(v) for L, v in occurrences_by_letter.items()}

    weight: dict[str, int] = {L: N_by_letter[L] * K_by_letter[L] for L in N_by_letter}
    min_cycles_needed = sum(weight.values())

    # Step down ostinato_bars (e.g. 4 -> 2 -> 1) if needed so the tree fits total_bars
    effective_ostinato = ostinato_bars
    while effective_ostinato > 1 and (total_bars // effective_ostinato) < min_cycles_needed:
        effective_ostinato -= 1
    total_cycles = total_bars // effective_ostinato

    # Step 1: Uniform proportional base scaling across ALL section letters
    base_mult = max(1, total_cycles // min_cycles_needed) if min_cycles_needed > 0 else 1
    cpl: dict[str, int] = {L: base_mult for L in N_by_letter}
    current = base_mult * min_cycles_needed

    # Step 2: Balanced round-robin distribution of remaining cycles.
    # Prioritize letters with the lowest current cpl, breaking ties by largest fitting weight
    # so we approach total_cycles tightly without blowing up any single rare section.
    while True:
        remaining = total_cycles - current
        eligible = [L for L in weight if 0 < weight[L] <= remaining]
        if not eligible:
            break
        # Pick the eligible letter with minimum cpl first, then largest weight
        best_L = min(eligible, key=lambda L: (cpl[L], -weight[L], L))
        cpl[best_L] += 1
        current += weight[best_L]

    bar_cursor = 0
    for top_node in root.children:
        L = top_node.label
        leaves_here = collect_leaves(top_node)
        for leaf in leaves_here:
            bars = cpl[L] * effective_ostinato
            leaf.start_bar = bar_cursor
            leaf.end_bar = bar_cursor + bars
            bar_cursor += bars

    def propagate(n: Node) -> tuple[int, int]:
        if n.is_leaf():
            return n.start_bar, n.end_bar
        starts, ends = [], []
        for c in n.children:
            s, e = propagate(c)
            starts.append(s)
            ends.append(e)
        n.start_bar = min(starts)
        n.end_bar = max(ends)
        return n.start_bar, n.end_bar

    propagate(root)

    actual_total_bars = bar_cursor
    bar_mismatch = actual_total_bars - total_bars
    return actual_total_bars, bar_mismatch


def bar_to_seconds(bar: int, sec_per_bar: float) -> float:
    return bar * sec_per_bar


def render_tree(root: Node, sec_per_bar: float, indent: int = 0, lines: Optional[list[str]] = None) -> list[str]:
    if lines is None:
        lines = []
    if root.label != "root":
        prefix = "  " * indent
        t1 = fmt_time(bar_to_seconds(root.start_bar, sec_per_bar))
        t2 = fmt_time(bar_to_seconds(root.end_bar, sec_per_bar))
        bar_range = f"bars {root.start_bar + 1} to {root.end_bar}"
        lines.append(f"{prefix}{root.label} ({bar_range}, {t1} to {t2})")
    for c in root.children:
        next_indent = indent if root.label == "root" else indent + 1
        render_tree(c, sec_per_bar, next_indent, lines)
    return lines


def render_leaves(root: Node, sec_per_bar: float) -> list[str]:
    leaves = collect_leaves(root)
    rows: list[list[str]] = []
    for n in leaves:
        if n.label == "root":
            continue
        t1 = fmt_time(bar_to_seconds(n.start_bar, sec_per_bar))
        t2 = fmt_time(bar_to_seconds(n.end_bar, sec_per_bar))
        bar_range = f"{n.start_bar + 1} to {n.end_bar}"
        rows.append([n.path, bar_range, f"{t1} to {t2}"])
    return format_table(["Leaf Path", "Bars", "Time"], rows).splitlines()


def build_grid_data(
    length_sec: float,
    tempo: float,
    meter: str,
    top: str,
    ostinato_bars: int = 4,
    sub: str = "",
    subsub: str = "",
    sub3: str = "",
) -> dict:
    """Compute structured section grid data for both CLI and web visualization."""
    if not math.isfinite(tempo) or not math.isfinite(length_sec):
        raise ValueError("tempo and length-sec must be finite numbers")
    if tempo <= 0 or tempo > MAX_TEMPO:
        raise ValueError(f"tempo must be between 0 and {MAX_TEMPO:g}")
    if length_sec <= 0 or length_sec > MAX_LENGTH_SEC:
        raise ValueError(f"length-sec must be between 0 and {MAX_LENGTH_SEC:g}")
    bps, denom = parse_meter(meter)
    sec_per_bar = (60.0 / tempo) * bps * (4.0 / denom)
    total_bars = round(length_sec / sec_per_bar)

    subs = parse_kv_csv(sub) if sub else {}
    subsubs = parse_subsub(subsub) if subsub else None
    sub3s = parse_subsub(sub3) if sub3 else None

    root = build_tree(top, subs, subsubs, sub3s)
    actual_bars, bar_mismatch = assign_bars(root, total_bars, ostinato_bars)

    def _node_dict(n: Node) -> dict:
        return {
            "label": n.label,
            "path": n.path,
            "start_bar": n.start_bar + 1,
            "end_bar": n.end_bar,
            "bar_count": n.end_bar - n.start_bar,
            "start_sec": round(bar_to_seconds(n.start_bar, sec_per_bar), 3),
            "end_sec": round(bar_to_seconds(n.end_bar, sec_per_bar), 3),
            "start_time": fmt_time(bar_to_seconds(n.start_bar, sec_per_bar)),
            "end_time": fmt_time(bar_to_seconds(n.end_bar, sec_per_bar)),
            "children": [_node_dict(c) for c in n.children],
        }

    leaves = [
        {
            "path": n.path,
            "label": n.label,
            "top_section": n.path.split(".")[0],
            "start_bar": n.start_bar + 1,
            "end_bar": n.end_bar,
            "bar_count": n.end_bar - n.start_bar,
            "start_time": fmt_time(bar_to_seconds(n.start_bar, sec_per_bar)),
            "end_time": fmt_time(bar_to_seconds(n.end_bar, sec_per_bar)),
        }
        for n in collect_leaves(root)
        if n.label != "root"
    ]

    return {
        "target_bars": total_bars,
        "target_duration": fmt_time(length_sec),
        "actual_bars": actual_bars,
        "actual_duration": fmt_time(bar_to_seconds(actual_bars, sec_per_bar)),
        "delta_bars": bar_mismatch,
        "sec_per_bar": round(sec_per_bar, 4),
        "top_sections": [_node_dict(c) for c in root.children],
        "tree_lines": render_tree(root, sec_per_bar),
        "leaves": leaves,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--length-sec", type=float, required=True)
    ap.add_argument("--tempo", type=float, required=True)
    ap.add_argument("--meter", required=True)
    ap.add_argument("--ostinato-bars", type=int, default=4)
    ap.add_argument("--top", required=True)
    ap.add_argument("--sub", default="")
    ap.add_argument("--subsub", default="")
    ap.add_argument("--sub3", default="")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON output")
    return ap


def run_from_args(args: argparse.Namespace) -> int:
    try:
        data = build_grid_data(
            length_sec=args.length_sec,
            tempo=args.tempo,
            meter=args.meter,
            top=args.top,
            ostinato_bars=args.ostinato_bars,
            sub=args.sub,
            subsub=args.subsub,
            sub3=args.sub3,
        )
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if getattr(args, "as_json", False):
        print(json.dumps(data, indent=2))
        return 0

    print("Section Grid")
    print(
        f"Target bars: {data['target_bars']} ({data['target_duration']}) | "
        f"Actual bars: {data['actual_bars']} ({data['actual_duration']}) | "
        f"Delta: {data['delta_bars']:+d} bars"
    )
    print()
    print("Tree")
    for line in data["tree_lines"]:
        print(line)
    print()
    print("Leaf Breakdown")
    rows = [
        [lf["path"], f"{lf['start_bar']} to {lf['end_bar']}", f"{lf['start_time']} to {lf['end_time']}"]
        for lf in data["leaves"]
    ]
    print(format_table(["Leaf Path", "Bars", "Time"], rows))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return run_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
