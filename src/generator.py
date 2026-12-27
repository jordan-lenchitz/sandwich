"""
generator.py - Procedural song generation rules (100% pure Python stdlib).

Each rule belongs to a compatibility category so `generate_section` composes two
rules that genuinely layer together without the second rule overwriting the first.
"""

import inspect
import random
from types import ModuleType
from typing import Callable, Optional, Union

from core import QUALITIES, SCALES, apply_plr, infer_root

RNGType = Union[random.Random, ModuleType]

# Alias kept for backward compatibility
detect_chord_root = infer_root


def _has_tritone(pcs: set[int]) -> bool:
    return any(((p + 6) % 12) in pcs for p in pcs)


def _is_dim7(pcs: set[int]) -> bool:
    norm = {p % 12 for p in pcs}
    if len(norm) != 4:
        return False
    r = min(norm)
    return {(p - r) % 12 for p in norm} == {0, 3, 6, 9}


def _vamp_tonic_and_mode(vamp: list[set[int]]) -> tuple[int, bool]:
    """Infer the tonic root and whether the vamp's opening chord is minor."""
    if not vamp:
        return 0, False
    r0 = infer_root(vamp[0])
    rel = {(p - r0) % 12 for p in vamp[0]}
    is_minor = 3 in rel and 4 not in rel
    return r0, is_minor


def rule_tritone_subs(vamp: list[set[int]]) -> list[set[int]]:
    """
    Substitute cadential / alternating bars with a tritone substitution.
    - Dominant / tritone-containing chords transpose by 6 semitones (preserving the tritone).
    - Symmetric dim7 chords (where +6 is a no-op) lower a tone by a half-step to reveal
      a tritone-related dominant 7th resolving into the next chord.
    - Non-tritone chords substitute a bII7 dominant resolving by half-step into the following chord.
    """
    if not vamp:
        return []
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if n == 1 or i % 2 == 1:
            if _is_dim7(pcs):
                next_root = infer_root(vamp[(i + 1) % n]) if n > 1 else (infer_root(pcs) + 1) % 12
                sub_root = (next_root + 1) % 12
                new_pcs = {(sub_root + iv) % 12 for iv in QUALITIES["7"]}
            elif _has_tritone(pcs):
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
    """
    Shift the vamp to its true relative major/minor (preserving the shared diatonic collection):
    - Major tonic (e.g. C major) reharmonizes into the relative minor (A natural minor) by
      mapping each chord's scale degrees down two diatonic steps within the same collection
      (I -> vi, IV -> ii, V -> iii, etc.).
    - Minor tonic (e.g. A minor) maps up two diatonic steps into the relative major (C major).
    """
    if not vamp:
        return []
    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    # Parent major scale pitch classes (in order of diatonic degrees 0..6)
    rel_major_root = (tonic + 3) % 12 if is_minor else tonic
    scale = [(rel_major_root + iv) % 12 for iv in SCALES["major"]]
    scale_idx = {pc: idx for idx, pc in enumerate(scale)}
    # Moving from major -> relative minor shifts diatonic degree by -2 (C->A, E->C, G->E);
    # moving from minor -> relative major shifts diatonic degree by +2 (A->C, C->E, E->G).
    deg_shift = 2 if is_minor else -2

    new_vamp = []
    for pcs in vamp:
        mapped = set()
        for p in pcs:
            pc = p % 12
            if pc in scale_idx:
                mapped.add(scale[(scale_idx[pc] + deg_shift) % 7])
            else:
                # Preserve chromatic inflection relative to nearest diatonic neighbor
                mapped.add((pc + (3 if is_minor else -3)) % 12)
        new_vamp.append(mapped)
    return new_vamp


def rule_chromatic_mediant(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Transpose the harmony by a chromatic mediant (±3 or ±4 semitones)."""
    r = rng or random
    shift = r.choice((-4, -3, 3, 4))
    return [{(p + shift) % 12 for p in pcs} for pcs in vamp]


def rule_kapustin_shift(vamp: list[set[int]]) -> list[set[int]]:
    """
    Apply a Kapustin Op. 82 minimally smooth key-area shift (Lenchitz 2017):
    - If the opening tonic is major, apply PLP (hexatonic pole: down a M3 + mode flip).
    - If the opening tonic is minor, apply PRP (tritone-axis exchange: down a m3 + mode flip).
    """
    if not vamp:
        return []
    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    word = "PRP" if is_minor else "PLP"
    new_tonic, new_minor = apply_plr(tonic, is_minor, word)
    semitone_shift = (new_tonic - tonic) % 12

    new_vamp = []
    for pcs in vamp:
        shifted = {(p + semitone_shift) % 12 for p in pcs}
        r = infer_root(shifted)
        rel = {(p - r) % 12 for p in shifted}
        # Flip the tonic quality to match the target modality while preserving extensions
        if r == new_tonic:
            if new_minor and 4 in rel:
                rel.remove(4)
                rel.add(3)
                if 11 in rel:
                    rel.remove(11)
                    rel.add(10)
            elif not new_minor and 3 in rel:
                rel.remove(3)
                rel.add(4)
        new_vamp.append({(r + iv) % 12 for iv in rel})
    return new_vamp


def rule_modal_mixture(vamp: list[set[int]]) -> list[set[int]]:
    """
    Borrow chords from the parallel mode of the vamp's tonic:
    - In major keys: borrows from parallel minor (I->i, IV->iv, vi->bVI, ii->ii°7, iii->bIII),
      while keeping V / V7 dominant so tonal pull stays intact.
    - In minor keys: borrows from parallel major (i->I, iv->IV, bVI->vi, bIII->iii).
    """
    if not vamp:
        return []
    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel_root = (root - tonic) % 12
        rel = {(p - root) % 12 for p in pcs}

        # Keep V (dominant) intact!
        if rel_root == 7:
            new_vamp.append(set(pcs))
            continue

        if not is_minor:
            # Major key -> borrow from parallel natural minor (lower ^3, ^6, ^7)
            if rel_root in (0, 5) and 4 in rel:  # I -> i, IV -> iv
                rel.remove(4)
                rel.add(3)
                if 11 in rel:
                    rel.remove(11)
                    rel.add(10)
                new_vamp.append({(root + iv) % 12 for iv in rel})
            elif rel_root == 9:  # vi -> bVI major
                b6 = (tonic + 8) % 12
                q = "maj7" if len(pcs) >= 4 else "maj"
                new_vamp.append({(b6 + iv) % 12 for iv in QUALITIES[q]})
            elif rel_root == 4:  # iii -> bIII major
                b3 = (tonic + 3) % 12
                q = "maj7" if len(pcs) >= 4 else "maj"
                new_vamp.append({(b3 + iv) % 12 for iv in QUALITIES[q]})
            elif rel_root == 2:  # ii -> ii° / iiø7
                q = "m7b5" if len(pcs) >= 4 else "dim"
                new_vamp.append({(root + iv) % 12 for iv in QUALITIES[q]})
            else:
                new_vamp.append(set(pcs))
        else:
            # Minor key -> borrow from parallel major (Picardy I, major IV, vi, iii)
            if rel_root in (0, 5) and 3 in rel:  # i -> I, iv -> IV
                rel.remove(3)
                rel.add(4)
                new_vamp.append({(root + iv) % 12 for iv in rel})
            elif rel_root == 8:  # bVI -> vi minor
                n6 = (tonic + 9) % 12
                q = "m7" if len(pcs) >= 4 else "min"
                new_vamp.append({(n6 + iv) % 12 for iv in QUALITIES[q]})
            elif rel_root == 3:  # bIII -> iii minor
                n3 = (tonic + 4) % 12
                q = "m7" if len(pcs) >= 4 else "min"
                new_vamp.append({(n3 + iv) % 12 for iv in QUALITIES[q]})
            else:
                new_vamp.append(set(pcs))
    return new_vamp


def rule_pedal_point(vamp: list[set[int]]) -> list[set[int]]:
    """Anchor the first chord's tonic pitch across every bar in the vamp."""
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
    if len(vamp) < 2:
        return [set(c) for c in vamp]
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
    """
    Add idiomatic jazz extensions without avoid-note clashes:
    - Always adds a 9th (+2)
    - Adds #11 (+6) on major/dominant chords (avoiding natural 11 against a major 3rd!)
    - Adds natural 11 (+5) on minor chords (where minor 3rd is consonant with 11th)
    """
    r = rng or random
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel = {(p - root) % 12 for p in pcs}
        new_pcs = set(pcs)
        new_pcs.add((root + 2) % 12)  # 9th
        if r.random() > 0.45:
            if 4 in rel:
                # Major/dominant chord -> Lydian #11 (never natural 11 avoid-note!)
                new_pcs.add((root + 6) % 12)
            elif 3 in rel:
                # Minor chord -> consonant natural 11
                new_pcs.add((root + 5) % 12)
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


# Rules tagged with (name, func, category) for constructive non-clobbering composition:
# - key_shift: transforms tonal center / mode (runs first)
# - structural: replaces chord qualities / progression skeleton (runs first)
# - cadential: substitutes weak/turnaround bars (only one per section!)
# - color: adds extensions, sus, pedal, or modal mixture (runs second!)
RULE_SPECS: list[tuple[str, Callable, str]] = [
    ("Tritone Subs", rule_tritone_subs, "cadential"),
    ("Relative Key", rule_relative_key, "key_shift"),
    ("Chromatic Mediant", rule_chromatic_mediant, "key_shift"),
    ("Kapustin Shift (PLP/PRP)", rule_kapustin_shift, "key_shift"),
    ("Modal Mixture", rule_modal_mixture, "color"),
    ("Pedal Point", rule_pedal_point, "color"),
    ("Secondary Dominants", rule_secondary_dominants, "cadential"),
    ("Chromatic Passing", rule_chromatic_passing, "cadential"),
    ("Backdoor Substitution", rule_backdoor_sub, "cadential"),
    ("Diminished Approach", rule_diminished_approach, "cadential"),
    ("Sus Substitution", rule_sus_substitution, "color"),
    ("Harmonic Extensions", rule_harmonic_extensions, "color"),
    ("Coltrane Changes", rule_coltrane_changes, "structural"),
    ("Neapolitan Chord", rule_neapolitan, "cadential"),
    ("Constant Structure", rule_constant_structure, "structural"),
]

# Backward-compatible flat RULES list
RULES: list[tuple[str, Callable]] = [(name, fn) for name, fn, _ in RULE_SPECS]

_RULES_ACCEPTING_RNG = {
    func for _, func, _ in RULE_SPECS if "rng" in inspect.signature(func).parameters
}

# Stage ordering so structural/key-shift rules precede cadential/color rules (no clobbering!)
_STAGE_ORDER = {"key_shift": 0, "structural": 0, "cadential": 1, "color": 2}


def generate_section(
    vamp: list[set[int]],
    rng: Optional[random.Random] = None,
) -> tuple[list[set[int]], list[str]]:
    """
    Pick 2 compatible harmonic rules from distinct categories and apply them in
    constructive stage order (key_shift/structural -> cadential -> color) so the
    second rule enhances rather than overwrites the first.
    """
    r = rng or random
    first = r.choice(RULE_SPECS)
    # Disallow picking two rules from the same category (and disallow pairing structural + key_shift)
    compatible = [
        spec for spec in RULE_SPECS
        if spec[2] != first[2]
        and not ({first[2], spec[2]} == {"structural", "key_shift"})
    ]
    second = r.choice(compatible)
    ordered = sorted([first, second], key=lambda spec: _STAGE_ORDER[spec[2]])

    current_vamp = [set(c) for c in vamp]
    applied_names = []
    for name, func, _ in ordered:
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
