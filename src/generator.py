"""
generator.py - Procedural song generation rules (100% pure Python).
"""

import inspect
import random
from typing import Callable, Optional, Union
from core import QUALITIES, infer_root

RNGType = Union[random.Random, random]

# Alias kept for backward compatibility
detect_chord_root = infer_root


def _has_tritone(pcs: set[int]) -> bool:
    return any(((p + 6) % 12) in pcs for p in pcs)


def rule_tritone_subs(vamp: list[set[int]]) -> list[set[int]]:
    """
    Substitute cadential / alternating bars with a tritone substitution.
    If the chord already contains a tritone, transposes by 6 semitones (preserving the tritone);
    otherwise substitutes a bII7 dominant resolving by half-step into the following chord.
    """
    if not vamp:
        return []
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if n == 1 or i % 2 == 1:
            if _has_tritone(pcs):
                new_pcs = {(p + 6) % 12 for p in pcs}
            else:
                if n > 1:
                    next_root = infer_root(vamp[(i + 1) % n])
                    sub_root = (next_root + 1) % 12
                else:
                    sub_root = (infer_root(pcs) + 6) % 12
                new_pcs = {(sub_root + iv) % 12 for iv in QUALITIES["7"]}
            new_vamp.append(new_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_relative_key(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Shift the harmony to the relative major/minor (up or down 3 semitones)."""
    r = rng or random
    shift = 3 if r.random() > 0.5 else -3
    return [{(p + shift) % 12 for p in pcs} for pcs in vamp]


def rule_modal_mixture(vamp: list[set[int]]) -> list[set[int]]:
    """
    Borrow chords from the parallel key by inflecting the 3rd between major and minor
    (and adjusting a major 7th to a minor 7th when borrowing from parallel minor).
    """
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel = {(p - root) % 12 for p in pcs}
        if 4 in rel:
            rel.remove(4)
            rel.add(3)
            if 11 in rel:
                rel.remove(11)
                rel.add(10)
        elif 3 in rel:
            rel.remove(3)
            rel.add(4)
        new_vamp.append({(r + root) % 12 for r in rel})
    return new_vamp


def rule_pedal_point(vamp: list[set[int]]) -> list[set[int]]:
    """Force the first chord's root to be present across all chords."""
    if not vamp:
        return []
    pedal = infer_root(vamp[0])
    new_vamp = []
    for pcs in vamp:
        new_pcs = set(pcs)
        new_pcs.add(pedal)
        new_vamp.append(new_pcs)
    return new_vamp


def rule_secondary_dominants(vamp: list[set[int]]) -> list[set[int]]:
    """Replace weak-beat chords with the secondary dominant (V7) of the following chord."""
    if len(vamp) < 2:
        return [set(c) for c in vamp]
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if i % 2 == 1:
            target_pcs = vamp[(i + 1) % n]
            target_root = infer_root(target_pcs)
            dom_root = (target_root + 7) % 12
            dom_pcs = {(dom_root + iv) % 12 for iv in QUALITIES["7"]}
            new_vamp.append(dom_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_chromatic_passing(vamp: list[set[int]]) -> list[set[int]]:
    """Create chromatic planing/passing approach on weak bars toward the next structural chord."""
    if len(vamp) < 2:
        return [set(c) for c in vamp]
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if i % 2 == 1:
            next_pcs = vamp[(i + 1) % n]
            r_curr = infer_root(pcs)
            r_next = infer_root(next_pcs)
            step = -1 if ((r_next - r_curr) % 12) <= 6 else 1
            passing_pcs = {(p + step) % 12 for p in next_pcs}
            new_vamp.append(passing_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_backdoor_sub(vamp: list[set[int]]) -> list[set[int]]:
    """Replace cadential/even-numbered bars with bVII7 backdoor dominant chords."""
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if i % 2 == 1:
            target_root = infer_root(vamp[(i + 1) % n])
            bvii_root = (target_root + 10) % 12
            new_pcs = {(bvii_root + iv) % 12 for iv in QUALITIES["7"]}
            new_vamp.append(new_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_diminished_approach(vamp: list[set[int]]) -> list[set[int]]:
    """Substitute weak-beat chords with a leading-tone dim7 approach a half-step below the next root."""
    if not vamp:
        return []
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if n == 1 or i % 2 == 1:
            target_root = infer_root(vamp[(i + 1) % n])
            dim_root = (target_root - 1) % 12
            dim_pcs = {(dim_root + iv) % 12 for iv in QUALITIES["dim7"]}
            new_vamp.append(dim_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_sus_substitution(vamp: list[set[int]]) -> list[set[int]]:
    """Convert major/minor thirds to sus4 voicings."""
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel = {(p - root) % 12 for p in pcs}
        rel.discard(3)
        rel.discard(4)
        rel.add(5)  # Perfect fourth
        new_vamp.append({(r + root) % 12 for r in rel})
    return new_vamp


def rule_harmonic_extensions(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Add 9ths (and occasional 11ths/13ths) for extended jazz harmony."""
    r = rng or random
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        new_pcs = set(pcs)
        new_pcs.add((root + 2) % 12)  # 9th
        if r.random() > 0.5:
            new_pcs.add((root + 5) % 12)  # 11th
        new_vamp.append(new_pcs)
    return new_vamp


def rule_coltrane_changes(vamp: list[set[int]]) -> list[set[int]]:
    """
    Cycle tonic centers by major thirds (Giant Steps augmented triad axis),
    alternating Imaj7 tonic centers with V7 preparation chords to the next center.
    """
    if not vamp:
        return []
    root = infer_root(vamp[0])
    centers = (root, (root + 8) % 12, (root + 4) % 12)
    new_vamp = []
    for i in range(len(vamp)):
        if i % 2 == 0:
            c_root = centers[(i // 2) % 3]
            new_vamp.append({(c_root + iv) % 12 for iv in QUALITIES["maj7"]})
        else:
            next_center = centers[((i // 2) + 1) % 3]
            dom_root = (next_center + 7) % 12
            new_vamp.append({(dom_root + iv) % 12 for iv in QUALITIES["7"]})
    return new_vamp


def rule_neapolitan(vamp: list[set[int]]) -> list[set[int]]:
    """Introduce a Neapolitan (bII major) chord at cadential / turnaround bars."""
    if not vamp:
        return []
    new_vamp = [set(pcs) for pcs in vamp]
    tonic_root = infer_root(vamp[0])
    b2_root = (tonic_root + 1) % 12
    b2_pcs = {(b2_root + iv) % 12 for iv in QUALITIES["maj"]}

    # Place Neapolitan on the penultimate bar (or final bar if length <= 2)
    target_idx = max(0, len(new_vamp) - 2) if len(new_vamp) > 2 else len(new_vamp) - 1
    new_vamp[target_idx] = b2_pcs
    return new_vamp


def rule_constant_structure(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Plane a uniform chord quality across all chord roots in the vamp."""
    r = rng or random
    preferred_qualities = ("maj7", "m7", "7", "m9", "maj9", "7sus4", "m7b5", "quartal4")
    quality = r.choice(preferred_qualities)
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        new_pcs = {(root + iv) % 12 for iv in QUALITIES[quality]}
        new_vamp.append(new_pcs)
    return new_vamp


RULES: list[tuple[str, Callable]] = [
    ("Tritone Subs", rule_tritone_subs),
    ("Relative Key", rule_relative_key),
    ("Modal Mixture", rule_modal_mixture),
    ("Pedal Point", rule_pedal_point),
    ("Secondary Dominants", rule_secondary_dominants),
    ("Chromatic Passing", rule_chromatic_passing),
    ("Backdoor Substitution", rule_backdoor_sub),
    ("Diminished Approach", rule_diminished_approach),
    ("Sus Substitution", rule_sus_substitution),
    ("Harmonic Extensions", rule_harmonic_extensions),
    ("Coltrane Changes", rule_coltrane_changes),
    ("Neapolitan Chord", rule_neapolitan),
    ("Constant Structure", rule_constant_structure),
]

_RULES_ACCEPTING_RNG = {
    func for _, func in RULES if "rng" in inspect.signature(func).parameters
}


def generate_section(
    vamp: list[set[int]],
    rng: Optional[random.Random] = None,
) -> tuple[list[set[int]], list[str]]:
    """Pick 2 distinct harmonic rules and apply them sequentially."""
    r = rng or random
    selected = r.sample(RULES, 2)
    current_vamp = [set(c) for c in vamp]
    applied_names = []
    for name, func in selected:
        if func in _RULES_ACCEPTING_RNG:
            current_vamp = func(current_vamp, rng=r)
        else:
            current_vamp = func(current_vamp)
        applied_names.append(name)
    return current_vamp, applied_names


def generate_song(vamp: list[set[int]], form: str, seed: Optional[int] = None) -> list[dict]:
    """Generate a full song based on arbitrary section form letters (e.g. ABACABA)."""
    if not vamp or len(vamp) > 64:
        raise ValueError("Vamp must contain between 1 and 64 chords")
    rng = random.Random(seed)

    clean_form = [ch.upper() for ch in form if ch.isalpha()]
    if not clean_form:
        raise ValueError(f"Invalid song form: {form!r}")
    if len(clean_form) > 64:
        raise ValueError("Song form exceeds maximum length (64 sections)")

    sections = {"A": ([set(c) for c in vamp], ["Original Vamp"])}
    unique_sections = sorted(set(clean_form) - {"A"})
    for s in unique_sections:
        sections[s] = generate_section(vamp, rng=rng)

    return [
        {
            "section": char,
            "vamp": sections[char][0],
            "rules": sections[char][1],
        }
        for char in clean_form
    ]
