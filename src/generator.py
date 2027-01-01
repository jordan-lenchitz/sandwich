"""
generator.py - Procedural jazz / Neo-Riemannian / Kapustin song generation (100% stdlib).

Features:
- Section-role architecture: A (original vamp), B (contrasting departure + turnaround),
  C/D+ (distinct bridge/climax: chromatic bass walk, PLR walk, Coltrane axis,
  constant-structure planing, or rare off-tonic V/IV/bII pedal point).
- Variable harmonic rhythm: 1 chord (whole bar) or 2 chords (half-bar split), with
  high turnaround split probability on section-ending bars and occasional passing/approach
  splits earlier in sections.
- Deterministic seeded PRNG (random.Random) with anti-ping-pong chord variety guards.
"""

import inspect
import random
from types import ModuleType
from typing import Callable, Optional, Union

from core import (
    QUALITIES,
    SCALES,
    apply_plr,
    identify_chord,
    infer_root,
    name_pitch,
    name_pitch_set,
    name_voicing,
    spell_midi_pitch,
    voice_keyboard_bar,
)

RNGType = Union[random.Random, ModuleType]

# Alias kept for backward compatibility
detect_chord_root = infer_root


def resolve_seed(seed: Optional[int] = None) -> int:
    """Return an explicit integer seed, generating a replayable 6-digit seed if None."""
    if seed is not None:
        return int(seed)
    return random.SystemRandom().randint(1, 999999)


def _chord_pcs(root: int, quality: str) -> set[int]:
    r = root % 12
    return {(r + iv) % 12 for iv in QUALITIES[quality]}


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


def _enrich_jazz_color(pcs: set[int], rng: random.Random, prob: float = 0.65) -> set[int]:
    """Add avoid-note-safe jazz color (9th, Lydian #11 on major/dom, 13th) probabilistically."""
    if rng.random() > prob or len(pcs) >= 5:
        return set(pcs)
    root = infer_root(pcs)
    rel = {(p - root) % 12 for p in pcs}
    out = set(pcs)
    if 4 in rel and 11 in rel:  # maj7 -> maj9 or maj7#11
        out.add((root + rng.choice((2, 6))) % 12)
    elif 4 in rel and 10 in rel:  # dom7 -> 9, 7#11, 7b9, or 13
        out.add((root + rng.choice((2, 6, 1, 9))) % 12)
    elif 3 in rel and 10 in rel and 7 in rel:  # m7 -> m9
        out.add((root + 2) % 12)
    elif 3 in rel and 6 in rel and 10 in rel:  # m7b5 -> m9b5 (optional)
        if rng.random() < 0.4:
            out.add((root + 2) % 12)
    return out


# =============================================================================
# Standalone Composable Rules (preserved for API & test compatibility)
# =============================================================================

def rule_tritone_subs(vamp: list[set[int]]) -> list[set[int]]:
    """
    Substitute cadential / alternating bars with a tritone substitution.
    - Dominant / tritone-containing chords transpose by 6 semitones (preserving the tritone).
    - Symmetric dim7 chords lower a tone by half-step to reveal a resolving dominant 7th.
    - Non-tritone chords substitute a bII7 dominant resolving by half-step into the next chord.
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
                new_pcs = _chord_pcs(sub_root, "7")
            elif _has_tritone(pcs):
                new_pcs = {(p + 6) % 12 for p in pcs}
            else:
                if n > 1:
                    next_root = infer_root(vamp[(i + 1) % n])
                    sub_root = (next_root + 1) % 12
                else:
                    sub_root = (infer_root(pcs) + 6) % 12
                new_pcs = _chord_pcs(sub_root, "7")
            new_vamp.append(new_pcs)
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_relative_key(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """
    Shift the vamp to its true relative major/minor (preserving the shared diatonic collection).
    """
    if not vamp:
        return []
    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    rel_major_root = (tonic + 3) % 12 if is_minor else tonic
    scale = [(rel_major_root + iv) % 12 for iv in SCALES["major"]]
    scale_idx = {pc: idx for idx, pc in enumerate(scale)}
    deg_shift = 2 if is_minor else -2

    new_vamp = []
    for pcs in vamp:
        mapped = set()
        for p in pcs:
            pc = p % 12
            if pc in scale_idx:
                mapped.add(scale[(scale_idx[pc] + deg_shift) % 7])
            else:
                mapped.add((pc + (3 if is_minor else -3)) % 12)
        new_vamp.append(mapped)
    return new_vamp


def rule_chromatic_mediant(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Transpose the harmony by a chromatic mediant (±3 or ±4 semitones)."""
    r = rng or random
    shift = r.choice((-4, -3, 3, 4))
    return [{(p + shift) % 12 for p in pcs} for pcs in vamp]


def rule_modal_mixture(vamp: list[set[int]]) -> list[set[int]]:
    """Borrow chords from the parallel mode of the vamp's tonic while keeping V dominant."""
    if not vamp:
        return []
    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel_root = (root - tonic) % 12
        rel = {(p - root) % 12 for p in pcs}

        if rel_root == 7:
            new_vamp.append(set(pcs))
            continue

        if not is_minor:
            if rel_root in (0, 5) and 4 in rel:
                rel.remove(4)
                rel.add(3)
                if 11 in rel:
                    rel.remove(11)
                    rel.add(10)
                new_vamp.append({(root + iv) % 12 for iv in rel})
            elif rel_root == 9:
                b6 = (tonic + 8) % 12
                q = "maj7" if len(pcs) >= 4 else "maj"
                new_vamp.append(_chord_pcs(b6, q))
            elif rel_root == 4:
                b3 = (tonic + 3) % 12
                q = "maj7" if len(pcs) >= 4 else "maj"
                new_vamp.append(_chord_pcs(b3, q))
            elif rel_root == 2:
                q = "m7b5" if len(pcs) >= 4 else "dim"
                new_vamp.append(_chord_pcs(root, q))
            else:
                new_vamp.append(set(pcs))
        else:
            if rel_root in (0, 5) and 3 in rel:
                rel.remove(3)
                rel.add(4)
                new_vamp.append({(root + iv) % 12 for iv in rel})
            elif rel_root == 8:
                n6 = (tonic + 9) % 12
                q = "m7" if len(pcs) >= 4 else "min"
                new_vamp.append(_chord_pcs(n6, q))
            elif rel_root == 3:
                n3 = (tonic + 4) % 12
                q = "m7" if len(pcs) >= 4 else "min"
                new_vamp.append(_chord_pcs(n3, q))
            else:
                new_vamp.append(set(pcs))
    return new_vamp


def rule_pedal_point(vamp: list[set[int]]) -> list[set[int]]:
    """Preserve upper-structure chord sets; off-tonic pedal pitch is tracked on the section."""
    return [set(pcs) for pcs in vamp]


def rule_secondary_dominants(vamp: list[set[int]]) -> list[set[int]]:
    """Replace weak-beat chords with the secondary dominant (V7) of the following chord."""
    if len(vamp) < 2:
        return [set(c) for c in vamp]
    new_vamp = []
    n = len(vamp)
    for i, pcs in enumerate(vamp):
        if i % 2 == 1:
            target_root = infer_root(vamp[(i + 1) % n])
            dom_root = (target_root + 7) % 12
            new_vamp.append(_chord_pcs(dom_root, "7"))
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
            new_vamp.append({(p + step) % 12 for p in next_pcs})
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
            new_vamp.append(_chord_pcs(bvii_root, "7"))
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
            new_vamp.append(_chord_pcs(dim_root, "dim7"))
        else:
            new_vamp.append(set(pcs))
    return new_vamp


def rule_sus_substitution(vamp: list[set[int]]) -> list[set[int]]:
    """Convert major/minor thirds to clean sus4 / 7sus4 / maj7sus4 voicings."""
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel = {(p - root) % 12 for p in pcs}
        if 11 in rel:
            new_vamp.append(_chord_pcs(root, "maj7sus4"))
        elif 10 in rel:
            new_vamp.append(_chord_pcs(root, "7sus4"))
        else:
            new_vamp.append(_chord_pcs(root, "sus4"))
    return new_vamp


def rule_harmonic_extensions(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """
    Add idiomatic jazz extensions without avoid-note clashes:
    - Always adds a 9th (+2)
    - Adds #11 (+6) on major/dominant chords (never natural 11 avoid-note!)
    - Adds natural 11 (+5) on minor chords
    """
    r = rng or random
    new_vamp = []
    for pcs in vamp:
        root = infer_root(pcs)
        rel = {(p - root) % 12 for p in pcs}
        new_pcs = set(pcs)
        new_pcs.add((root + 2) % 12)
        if r.random() > 0.45:
            if 4 in rel:
                new_pcs.add((root + 6) % 12)
            elif 3 in rel:
                new_pcs.add((root + 5) % 12)
        new_vamp.append(new_pcs)
    return new_vamp


def rule_coltrane_changes(vamp: list[set[int]]) -> list[set[int]]:
    """Cycle tonic centers by major thirds (Giant Steps augmented triad axis)."""
    if not vamp:
        return []
    root = infer_root(vamp[0])
    centers = (root, (root + 8) % 12, (root + 4) % 12)
    new_vamp = []
    for i in range(len(vamp)):
        if i % 2 == 0:
            c_root = centers[(i // 2) % 3]
            new_vamp.append(_chord_pcs(c_root, "maj7"))
        else:
            next_center = centers[((i // 2) + 1) % 3]
            dom_root = (next_center + 7) % 12
            new_vamp.append(_chord_pcs(dom_root, "7"))
    return new_vamp


def rule_neapolitan(vamp: list[set[int]]) -> list[set[int]]:
    """Introduce a Neapolitan (bII major) chord at cadential / turnaround bars."""
    if not vamp:
        return []
    new_vamp = [set(pcs) for pcs in vamp]
    tonic_root = infer_root(vamp[0])
    b2_root = (tonic_root + 1) % 12
    target_idx = max(0, len(new_vamp) - 2) if len(new_vamp) > 2 else len(new_vamp) - 1
    new_vamp[target_idx] = _chord_pcs(b2_root, "maj")
    return new_vamp


def rule_constant_structure(vamp: list[set[int]], rng: Optional[random.Random] = None) -> list[set[int]]:
    """Plane a uniform chord quality across all chord roots in the vamp."""
    r = rng or random
    preferred_qualities = ("maj7", "m7", "7", "m9", "maj9", "7sus4", "m7b5", "quartal4")
    quality = r.choice(preferred_qualities)
    return [_chord_pcs(infer_root(pcs), quality) for pcs in vamp]


RULE_SPECS: list[tuple[str, Callable, str]] = [
    ("Tritone Subs", rule_tritone_subs, "cadential"),
    ("Relative Key", rule_relative_key, "key_shift"),
    ("Chromatic Mediant", rule_chromatic_mediant, "key_shift"),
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

RULES: list[tuple[str, Callable]] = [(name, fn) for name, fn, _ in RULE_SPECS]

_RULES_ACCEPTING_RNG = {
    func for _, func, _ in RULE_SPECS if "rng" in inspect.signature(func).parameters
}
_STAGE_ORDER = {"key_shift": 0, "structural": 0, "cadential": 1, "color": 2}


def generate_section(
    vamp: list[set[int]],
    rng: Optional[random.Random] = None,
) -> tuple[list[set[int]], list[str]]:
    """Legacy 2-rule section generator (preserved for backward compatibility)."""
    r = rng or random
    first = r.choice(RULE_SPECS)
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


# =============================================================================
# Jazz / Neo-Riemannian / Kapustin Section Engine (Variable 1-2 Chords / Bar)
# =============================================================================

def _make_turnaround(
    target_root: int,
    target_is_minor: bool,
    rng: random.Random,
    split_two: bool,
) -> tuple[list[set[int]], str]:
    """
    Build a musical turnaround bar pulling cleanly into `target_root` (typically A[0]):
    - split_two=True (2 half-bar chords): ii9 | bII7#11, ii9 | V7b9, iiø7 | V7b9, V7 | bII7#11, bVII9 | V7#11
    - split_two=False (1 whole-bar chord): bII7#11, V7b9, V13, or bVII9
    """
    ii_r = (target_root + 2) % 12
    v_r = (target_root + 7) % 12
    b2_r = (target_root + 1) % 12
    b7_r = (target_root + 10) % 12

    if split_two:
        if target_is_minor:
            options = [
                ([_chord_pcs(ii_r, "m7b5"), _chord_pcs(v_r, "7b9")], "ii-V Turnaround"),
                ([_chord_pcs(ii_r, "m7b5"), _chord_pcs(b2_r, "7#11")], "Tritone Turnaround"),
                ([_chord_pcs(v_r, "7sus4"), _chord_pcs(b2_r, "7#11")], "Tritone Turnaround"),
                ([_chord_pcs((target_root + 5) % 12, "m9"), _chord_pcs(v_r, "7b9")], "Minor Turnaround"),
            ]
        else:
            options = [
                ([_chord_pcs(ii_r, "m9"), _chord_pcs(b2_r, "7#11")], "Tritone Turnaround"),
                ([_chord_pcs(ii_r, "m9"), _chord_pcs(v_r, "7b9")], "ii-V Turnaround"),
                ([_chord_pcs(ii_r, "m7b5"), _chord_pcs(b2_r, "7#11")], "Borrowed Tritone Turnaround"),
                ([_chord_pcs(v_r, "7sus4"), _chord_pcs(b2_r, "7#11")], "Sus-to-Tritone Turnaround"),
                ([_chord_pcs(b7_r, "9"), _chord_pcs(b2_r, "7#11")], "Backdoor-to-Tritone Turnaround"),
            ]
        return rng.choice(options)

    single_opts = [
        ([_chord_pcs(b2_r, "7#11")], "Tritone-Sub Cadence"),
        ([_chord_pcs(v_r, "7b9" if target_is_minor else "13")], "Dominant Cadence"),
        ([_chord_pcs(b7_r, "9")], "Backdoor Cadence"),
        ([_chord_pcs(v_r, "7#11")], "Lydian-Dom Cadence"),
    ]
    return rng.choice(single_opts)


def _make_approach_chord(
    curr_pcs: set[int],
    next_pcs: set[int],
    rng: random.Random,
) -> Optional[set[int]]:
    """
    Build a beat-3 passing / approach chord bridging `curr_pcs` -> `next_pcs`.
    Returns None if it would duplicate either neighbor.
    """
    curr_r = infer_root(curr_pcs)
    next_r = infer_root(next_pcs)
    curr_rel = {(p - curr_r) % 12 for p in curr_pcs}
    next_rel = {(p - next_r) % 12 for p in next_pcs}
    next_is_minor = 3 in next_rel and 4 not in next_rel

    candidates: list[set[int]] = []
    # 1. Tritone sub (bII7#11) resolving by half-step into next bar (only if distinct root)
    b2_r = (next_r + 1) % 12
    if b2_r != curr_r:
        candidates.append(_chord_pcs(b2_r, "7#11"))
    # 2. Secondary dominant V7 (or 7b9 if resolving to minor) with distinct root
    v_r = (next_r + 7) % 12
    if v_r != curr_r:
        candidates.append(_chord_pcs(v_r, "7b9" if next_is_minor else "9"))
    # 3. Chromatic passing chord halfway / half-step above next bar
    if (curr_r - next_r) % 12 == 2:
        candidates.append(_chord_pcs(b2_r, "m7" if next_is_minor else "7#11"))
    # 4. Line-cliché / quality intensification on same root (pure m7 -> mmaj7, not m7b5!)
    if 3 in curr_rel and 7 in curr_rel and 10 in curr_rel:
        candidates.append(_chord_pcs(curr_r, "mmaj7"))
    elif 4 in curr_rel and 10 in curr_rel:
        candidates.append(_chord_pcs((curr_r + 6) % 12, "7#11"))
    elif 4 in curr_rel and 11 in curr_rel:
        candidates.append(_chord_pcs(curr_r, "maj7#11"))

    valid = [c for c in candidates if c != curr_pcs and c != next_pcs]
    if not valid:
        return None
    return rng.choice(valid)


def _apply_harmonic_rhythm(
    base_bars: list[set[int]],
    target_root: int,
    target_is_minor: bool,
    rng: random.Random,
    force_turnaround: bool = True,
    allow_earlier_splits: bool = True,
) -> tuple[list[list[set[int]]], Optional[str]]:
    """
    Convert a 1-chord-per-bar skeleton into variable 1-or-2 chords per bar:
    - Final bar: ~80% probability of a 2-chord turnaround pulling into target_root (A[0]).
    - Earlier bars: ~25% probability each (capped at max 2 earlier splits in a section)
      when a musically distinct approach/passing chord bridges into the next bar.
    """
    n = len(base_bars)
    if n == 0:
        return [], None

    bar_chords: list[list[set[int]]] = [[set(c)] for c in base_bars]
    turnaround_label: Optional[str] = None

    # 1. Final bar turnaround pulling home into returning A[0]
    if force_turnaround and n >= 2:
        split_final = rng.random() < 0.80
        turn_chords, turnaround_label = _make_turnaround(target_root, target_is_minor, rng, split_two=split_final)
        # Avoid repeating the bar immediately before the turnaround
        if turn_chords[0] == base_bars[-2] and len(turn_chords) == 1:
            turn_chords, turnaround_label = _make_turnaround(target_root, target_is_minor, rng, split_two=True)
        bar_chords[-1] = turn_chords
    elif n == 1 and force_turnaround:
        split_final = rng.random() < 0.75
        if split_final:
            turn_chords, turnaround_label = _make_turnaround(target_root, target_is_minor, rng, split_two=False)
            if turn_chords[0] != base_bars[0]:
                bar_chords[0] = [set(base_bars[0]), turn_chords[0]]

    # 2. Occasional musically motivated splits on earlier bars (at most 2 per section)
    if allow_earlier_splits and n >= 3:
        earlier_splits = 0
        max_earlier = 2 if n >= 4 else 1
        for i in range(n - 1):
            if earlier_splits >= max_earlier:
                break
            if len(bar_chords[i]) >= 2:
                continue
            if rng.random() < 0.25:
                next_downbeat = bar_chords[i + 1][0]
                approach = _make_approach_chord(bar_chords[i][0], next_downbeat, rng)
                if approach is not None:
                    bar_chords[i].append(approach)
                    earlier_splits += 1

    return bar_chords, turnaround_label


# -----------------------------------------------------------------------------
# Section B Families (Contrasting Departure + Turnaround to A)
# -----------------------------------------------------------------------------

def _build_b_tritone_backcycle(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Kapustin / jazz descending chromatic tritone-sub chain into A[0]."""
    n = len(vamp)
    # Build a chain ending 1-2 semitones above tonic so bar n pulls straight into A[0]
    bars: list[set[int]] = []
    start_offset = (n + 1) % 12 if n <= 6 else 5
    start_r = (tonic + start_offset) % 12
    for i in range(n):
        r = (start_r - i) % 12
        if i % 2 == 0:
            bars.append(_chord_pcs(r, rng.choice(("m9", "m7", "m7b5"))))
        else:
            bars.append(_chord_pcs(r, rng.choice(("7#11", "9", "7b9"))))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Tritone-Sub Chain"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 3


def _build_b_relative_jazz(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Shift to relative minor/major with rich jazz extensions and varied inner motion."""
    rel_bars = rule_relative_key(vamp, rng=rng)
    enriched: list[set[int]] = []
    for idx, c in enumerate(rel_bars):
        # Prevent repeated bars inside the vamp from staying identical in B
        if idx >= 2 and c == rel_bars[idx - 2]:
            r = infer_root(c)
            # Substitute relative mediant / IV lift on bar 3
            alt_r = (r + rng.choice((5, 8, 3))) % 12
            alt_q = rng.choice(("maj9", "m9", "maj7#11"))
            enriched.append(_chord_pcs(alt_r, alt_q))
        else:
            enriched.append(_enrich_jazz_color(c, rng, prob=0.80))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(enriched, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Relative Key", "Jazz Extensions"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 3


def _build_b_chromatic_mediant(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Transpose by chromatic mediant (±3 or ±4) with Lydian/9th color and turnaround home."""
    shift = rng.choice((-4, -3, 3, 4))
    transposed = [{(p + shift) % 12 for p in c} for c in vamp]
    enriched: list[set[int]] = []
    for idx, c in enumerate(transposed):
        if idx >= 2 and c == transposed[idx - 2]:
            # Lift bar 3 up a fourth or relative minor for genuine 4-bar arc
            r = infer_root(c)
            enriched.append(_chord_pcs((r + rng.choice((5, 9))) % 12, rng.choice(("m9", "maj9"))))
        else:
            enriched.append(_enrich_jazz_color(c, rng, prob=0.75))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(enriched, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Chromatic Mediant", "Jazz Extensions"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 3


def _build_b_modal_mixture_arc(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Parallel-mode departure (iv9, bVImaj9#11, bVII9, iiø7) avoiding static tonic loop."""
    n = len(vamp)
    if not is_minor:
        arc_specs = [
            ((tonic + 5) % 12, "m9"),          # iv9
            ((tonic + 10) % 12, "9"),          # bVII9
            ((tonic + 8) % 12, "maj7#11"),     # bVImaj7#11
            ((tonic + 2) % 12, "m7b5"),        # iiø7
            ((tonic + 3) % 12, "maj9"),        # bIIImaj9
        ]
    else:
        arc_specs = [
            ((tonic + 5) % 12, "13"),          # IV13 (Dorian lift)
            ((tonic + 9) % 12, "m7b5"),        # viø7
            ((tonic + 3) % 12, "maj7#11"),     # bIIImaj7#11
            ((tonic + 2) % 12, "m9"),          # ii9
            ((tonic + 8) % 12, "maj9"),        # bVImaj9
        ]
    bars = [_chord_pcs(arc_specs[i % len(arc_specs)][0], arc_specs[i % len(arc_specs)][1]) for i in range(n)]
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Modal Mixture Arc"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 3


def _build_b_secondary_ii_v(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Build contrasting ii-V pairs toward IV / vi / bVI pillars, finishing into A[0]."""
    n = len(vamp)
    pillar = (tonic + rng.choice((5, 9, 8, 3))) % 12
    pillar_minor = rng.choice((False, True))
    bars: list[set[int]] = []
    if n >= 4:
        bars.append(_chord_pcs((pillar + 2) % 12, "m7b5" if pillar_minor else "m9"))
        bars.append(_chord_pcs((pillar + 7) % 12, "7b9" if pillar_minor else "7#11"))
        bars.append(_chord_pcs(pillar, "m9" if pillar_minor else "maj9"))
        for i in range(3, n):
            r = (pillar + 2 * (i - 2)) % 12
            bars.append(_chord_pcs(r, "m9"))
    else:
        for i in range(n):
            r = (pillar + (5 * i)) % 12
            bars.append(_chord_pcs(r, "m9" if i % 2 == 0 else "7#11"))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Secondary ii-V Chain"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 3


# -----------------------------------------------------------------------------
# Section C / D+ Families (Bridge / Climax — Distinct from B; Rare Off-Tonic Pedal)
# -----------------------------------------------------------------------------

def _build_c_chromatic_bass_walk(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Kapustin / jazz ballad chromatic descending bass line into A[0]."""
    n = len(vamp)
    # Start on vi (relative minor, +9) or IV (+5) and walk chromatically down each bar
    start_r = (tonic + rng.choice((9, 5, 4))) % 12
    walk_qualities = ("m9", "7#11", "maj9", "m7b5", "7b9", "maj7#11")
    bars: list[set[int]] = []
    for i in range(n):
        r = (start_r - i) % 12
        q = walk_qualities[i % len(walk_qualities)]
        bars.append(_chord_pcs(r, q))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Chromatic Bass Walk"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, -2


def _build_c_plr_walk(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Neo-Riemannian PLR transformation walk (Lenchitz 2017) with jazz 9th/#11 color."""
    n = len(vamp)
    # Choose an evocative multi-step PLR path starting away from A[0]
    paths = [
        ("PL", "R", "L", "P"),
        ("PR", "L", "P", "R"),
        ("L", "P", "R", "PL"),
        ("PLP", "R", "L", "P"),
    ]
    path = rng.choice(paths)
    cur_r, cur_m = tonic, is_minor
    bars: list[set[int]] = []
    for i in range(n):
        op = path[i % len(path)]
        cur_r, cur_m = apply_plr(cur_r, cur_m, op)
        if cur_m:
            q = rng.choice(("m9", "m7"))
        else:
            q = rng.choice(("maj9", "maj7#11", "maj9#11"))
        bars.append(_chord_pcs(cur_r, q))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Neo-Riemannian PLR Walk"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 4


def _build_c_coltrane_axis(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """Major-thirds Coltrane axis starting off-tonic with maj9 / 7#11 colorings."""
    n = len(vamp)
    # Start on major-3rd mediant (+4 or +8) so Section C departs immediately from A[0]
    offset = rng.choice((4, 8))
    centers = ((tonic + offset) % 12, (tonic + 2 * offset) % 12, tonic)
    bars: list[set[int]] = []
    for i in range(n):
        if i % 2 == 0:
            c_root = centers[(i // 2) % 3]
            bars.append(_chord_pcs(c_root, rng.choice(("maj9", "maj7#11"))))
        else:
            next_c = centers[((i // 2) + 1) % 3]
            dom_r = (next_c + 7) % 12
            bars.append(_chord_pcs(dom_r, rng.choice(("7#11", "7b9", "13"))))
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = ["Coltrane Axis"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 4


def _build_c_constant_structure_bridge(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """McCoy Tyner / Kapustin constant-structure planing over contrasting roots + turnaround."""
    n = len(vamp)
    q = rng.choice(("m9", "maj7#11", "7sus4", "maj9"))
    step_pattern = rng.choice(((3, 5, 8, 10), (4, 7, 10, 1), (2, 5, 9, 1)))
    bars = [_chord_pcs((tonic + step_pattern[i % len(step_pattern)]) % 12, q) for i in range(n)]
    bar_chords, turn_lbl = _apply_harmonic_rhythm(bars, tonic, is_minor, rng, force_turnaround=True)
    rules = [f"Constant Structure ({q})"] + ([turn_lbl] if turn_lbl else [])
    return bar_chords, rules, None, None, 4


def _build_c_off_tonic_pedal(
    vamp: list[set[int]], tonic: int, is_minor: bool, rng: random.Random
) -> tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]:
    """
    Rare C/D+ off-tonic pedal point over V, IV, or bII relative to A[0],
    moving rich upper-structure chords over the pedal and releasing into A[0].
    """
    n = len(vamp)
    pedal_choice = rng.choice(("V", "IV", "bII"))
    if pedal_choice == "V":
        pedal_pc = (tonic + 7) % 12
        # Upper structures over V pedal: IVmaj7/V -> iii7/V -> ii9/V -> V7b9 (classic tension build!)
        specs = [
            ((tonic + 5) % 12, "maj7"),
            ((tonic + 4) % 12, "m7"),
            ((tonic + 2) % 12, "m9"),
            (pedal_pc, "7b9"),
        ]
    elif pedal_choice == "IV":
        pedal_pc = (tonic + 5) % 12
        # Upper structures over IV pedal: v7/IV -> Imaj7/IV -> viiø7/IV -> III7#11/IV
        specs = [
            ((tonic + 7) % 12, "m7"),
            (tonic, "maj7"),
            ((tonic + 11) % 12, "m7b5"),
            ((tonic + 4) % 12, "7#11"),
        ]
    else:  # bII pedal (tritone-sub / Phrygian-dominant tension resolving down a half-step to A[0]!)
        pedal_pc = (tonic + 1) % 12
        specs = [
            ((tonic + 3) % 12, "maj7"),
            ((tonic + 11) % 12, "m7"),
            ((tonic + 8) % 12, "maj7#11"),
            (pedal_pc, "7#11"),
        ]

    bars = [_chord_pcs(specs[i % len(specs)][0], specs[i % len(specs)][1]) for i in range(n)]
    # Final bar can split into 2 half-bar chords over the pedal releasing into A[0]
    bar_chords: list[list[set[int]]] = [[set(c)] for c in bars]
    if n >= 2 and rng.random() < 0.75:
        penult = _chord_pcs((pedal_pc + 7) % 12 if pedal_choice != "V" else pedal_pc, "7sus4")
        if penult == bars[-2]:
            penult = _chord_pcs((tonic + 5) % 12, "m9")
        release = _chord_pcs(pedal_pc, "7b9" if pedal_choice == "V" else "7#11")
        if penult != release:
            bar_chords[-1] = [penult, release]
    rules = [f"Pedal Point ({pedal_choice})"]
    return bar_chords, rules, pedal_pc, pedal_choice, -2


_B_FAMILIES: list[tuple[str, Callable]] = [
    ("tritone_backcycle", _build_b_tritone_backcycle),
    ("relative_jazz", _build_b_relative_jazz),
    ("chromatic_mediant", _build_b_chromatic_mediant),
    ("modal_mixture", _build_b_modal_mixture_arc),
    ("secondary_ii_v", _build_b_secondary_ii_v),
]

# C/D+ families with explicit weights (Off-Tonic Pedal is rare ~12%, never in B!)
_C_FAMILIES: list[tuple[str, Callable, float]] = [
    ("chromatic_bass", _build_c_chromatic_bass_walk, 0.28),
    ("plr_walk", _build_c_plr_walk, 0.26),
    ("coltrane_axis", _build_c_coltrane_axis, 0.18),
    ("constant_structure", _build_c_constant_structure_bridge, 0.16),
    ("off_tonic_pedal", _build_c_off_tonic_pedal, 0.12),
]


def _weighted_choice(
    items: list[tuple[str, Callable, float]],
    rng: random.Random,
) -> tuple[str, Callable]:
    total = sum(w for _, _, w in items)
    pick = rng.random() * total
    acc = 0.0
    for name, fn, w in items:
        acc += w
        if pick <= acc:
            return name, fn
    return items[-1][0], items[-1][1]


def _count_unique_chords(bar_chords: list[list[set[int]]]) -> int:
    return len({frozenset(c) for bar in bar_chords for c in bar})


def generate_song(vamp: list[set[int]], form: str, seed: Optional[int] = None) -> list[dict]:
    """
    Generate a full multi-section song with jazz / Neo-Riemannian / Kapustin harmonic arcs:
    - Section A preserves the original vamp (1 chord/bar).
    - Section B delivers a contrasting departure + turnaround into A (never Pedal Point).
    - Section C/D+ delivers a deeper bridge/climax distinct from B (rare off-tonic V/IV/bII pedal).
    - Variable 1-or-2 chords per bar (high split chance on final turnaround bar, occasional earlier).
    """
    if not vamp or len(vamp) > 64:
        raise ValueError("Vamp must contain between 1 and 64 chords")
    rng = random.Random(seed)

    clean_form = [ch.upper() for ch in form if ch.isalpha()]
    if not clean_form:
        raise ValueError(f"Invalid song form: {form!r}")
    if len(clean_form) > 64:
        raise ValueError("Song form exceeds maximum length (64 sections)")

    tonic, is_minor = _vamp_tonic_and_mode(vamp)
    min_unique_target = min(3, len({frozenset(c) for c in vamp}))

    # Section dict stores: (bar_chords, rules, pedal_pc, pedal_degree, register_shift)
    section_defs: dict[str, tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int]] = {
        "A": ([[set(c)] for c in vamp], ["Original Vamp"], None, None, 0),
    }

    used_families: set[str] = set()
    used_open_roots: set[int] = {tonic}

    unique_sections = sorted(set(clean_form) - {"A"})
    for s in unique_sections:
        best_result: Optional[tuple[list[list[set[int]]], list[str], Optional[int], Optional[str], int, str]] = None

        for _attempt in range(6):
            if s == "B":
                fam_name, fam_fn = rng.choice(_B_FAMILIES)
            else:
                eligible = [item for item in _C_FAMILIES if item[0] not in used_families]
                if not eligible:
                    eligible = list(_C_FAMILIES)
                fam_name, fam_fn = _weighted_choice(eligible, rng)

            bar_chords, rules, pedal_pc, pedal_deg, reg_shift = fam_fn(vamp, tonic, is_minor, rng)
            uniq_cnt = _count_unique_chords(bar_chords)
            open_r = infer_root(bar_chords[0][0]) if bar_chords and bar_chords[0] else tonic

            best_result = (bar_chords, rules, pedal_pc, pedal_deg, reg_shift, fam_name)
            # Accept immediately if chord variety & tonal contrast goals are met
            if uniq_cnt >= min_unique_target and (open_r not in used_open_roots or _attempt >= 3):
                break

        assert best_result is not None
        bar_chords, rules, pedal_pc, pedal_deg, reg_shift, fam_name = best_result
        used_families.add(fam_name)
        if bar_chords and bar_chords[0]:
            used_open_roots.add(infer_root(bar_chords[0][0]))
        section_defs[s] = (bar_chords, rules, pedal_pc, pedal_deg, reg_shift)

    return [
        {
            "section": char,
            "vamp": [bar[0] for bar in section_defs[char][0]],
            "bar_chords": [[set(c) for c in bar] for bar in section_defs[char][0]],
            "rules": list(section_defs[char][1]),
            "pedal": section_defs[char][2],
            "pedal_degree": section_defs[char][3],
            "register_shift": section_defs[char][4],
        }
        for char in clean_form
    ]


def build_generated_song(
    vamp_pcs: list[set[int]],
    form: str,
    prefer_sharps: bool = False,
    voicing_style: Optional[str] = None,
    seed: Optional[int] = None,
) -> dict:
    """
    Generate and voice a full multi-section song with 1-or-2 chords per bar,
    off-tonic C-section pedals, section register contrast, and exact LH/RH voicings
    shared cleanly across CLI, Web API, and SVG notation.
    """
    resolved_seed = resolve_seed(seed)
    song = generate_song(vamp_pcs, form, seed=resolved_seed)

    prev_rh: list[int] = []
    out_sections: list[dict] = []

    for entry in song:
        pedal_pc = entry.get("pedal")
        pedal_name: Optional[str] = None
        if pedal_pc is not None:
            pedal_name = name_pitch(pedal_pc, prefer_sharps=prefer_sharps)

        reg_shift = int(entry.get("register_shift", 0) or 0)
        sec_center = 66.0 + reg_shift
        sec_low = max(55, 56 + min(reg_shift, 3))
        sec_high = min(82, 78 + max(reg_shift, 0))

        bars: list[dict] = []
        bar_chords_list = entry.get("bar_chords") or [[c] for c in entry["vamp"]]
        for bar_idx, chord_list in enumerate(bar_chords_list):
            is_split = len(chord_list) >= 2
            dur = 2 if is_split else 4
            chord_objs: list[dict] = []

            for c_idx, chord_pcs in enumerate(chord_list[:2]):
                info = identify_chord(chord_pcs, prefer_sharps=prefer_sharps)
                sp = info.get("spelling") or name_pitch_set(chord_pcs, prefer_sharps=prefer_sharps)
                sp_toks = sp.split()
                root_name = sp_toks[0] if sp_toks else name_pitch(info["root"], prefer_sharps=prefer_sharps)

                if pedal_pc is not None and pedal_name is not None and pedal_pc != info["root"]:
                    symbol = f"{info['symbol']}/{pedal_name}"
                    bass_pc = pedal_pc
                    bass_name = pedal_name
                else:
                    symbol = info["symbol"]
                    bass_pc = info["root"]
                    bass_name = root_name

                if voicing_style:
                    lh, rh = voice_keyboard_bar(
                        chord_pcs,
                        info["root"],
                        bass_pc=bass_pc,
                        prev_rh=prev_rh,
                        style=voicing_style,
                        low_rh=sec_low,
                        high_rh=sec_high,
                        center_rh=sec_center,
                    )
                    if rh:
                        prev_rh = rh
                    v: Optional[list[int]] = lh + rh
                    lh_sp = f"{bass_name} {sp}" if bass_name else sp
                    lh_str = " ".join(
                        spell_midi_pitch(m, bass_name)
                        if (m % 12) == bass_pc
                        else name_voicing([m], prefer_sharps=prefer_sharps, spelling=lh_sp)
                        for m in lh
                    )
                    rh_str = name_voicing(rh, prefer_sharps=prefer_sharps, spelling=info.get("spelling"))
                    sep = ": " if is_split else " | "
                    v_name: Optional[str] = f"{lh_str}{sep}{rh_str}" if (lh_str and rh_str) else (lh_str or rh_str)
                else:
                    lh, rh, v, v_name = None, None, None, None

                chord_objs.append({
                    "beat": 1 if c_idx == 0 else 3,
                    "duration": dur,
                    "root": info["root"],
                    "bass": bass_pc,
                    "bass_name": bass_name,
                    "symbol": symbol,
                    "spelling": sp,
                    "pcs": sorted(chord_pcs),
                    "voicing": v,
                    "lh_voicing": lh,
                    "rh_voicing": rh,
                    "voicing_name": v_name,
                })

            c0 = chord_objs[0]
            combined_sym = " | ".join(c["symbol"] for c in chord_objs)
            combined_sp = " | ".join(c["spelling"] for c in chord_objs)
            v_names = [c["voicing_name"] for c in chord_objs if c.get("voicing_name")]
            combined_vn = " | ".join(v_names) if v_names else None

            bars.append({
                "bar": bar_idx + 1,
                "root": c0["root"],
                "bass": c0["bass"],
                "bass_name": c0["bass_name"],
                "symbol": combined_sym,
                "spelling": combined_sp,
                "pcs": c0["pcs"],
                "voicing": c0["voicing"],
                "lh_voicing": c0["lh_voicing"],
                "rh_voicing": c0["rh_voicing"],
                "voicing_name": combined_vn,
                "chords": chord_objs,
            })

        out_sections.append({
            "section": entry["section"],
            "rules": entry["rules"],
            "pedal": pedal_name,
            "pedal_degree": entry.get("pedal_degree"),
            "register_shift": reg_shift,
            "bars": bars,
        })

    return {
        "form": form.upper(),
        "seed": resolved_seed,
        "voicing": voicing_style,
        "sections": out_sections,
    }
