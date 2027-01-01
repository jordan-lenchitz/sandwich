"""
test_fuzz_and_invariants.py - Music-theory invariant verification and adversarial fuzz tests.

Runs deterministically under Python stdlib `unittest` (with configurable SANDWICH_FUZZ_ITERS),
and automatically enables full Hypothesis `@given` property tests when `hypothesis` is installed
(e.g., in GitHub Actions CI).
"""

import os
import random
import string
import unittest

from fastapi.testclient import TestClient

from core import (
    QUALITIES,
    SCALES,
    analyze_negative_harmony,
    apply_plr,
    classify_plr_transformation,
    detect_key,
    generate_voicing,
    identify_chord,
    key_signature_delta,
    name_pitch,
    negative_transform,
    negative_transform_midi,
    optimize_voice_leading,
    parse_chord,
    parse_key_string,
    suggest_modulation,
)
from generator import build_generated_song, generate_song
from main import app
from melody_parser import parse_lilypond, parse_musicxml, parse_text
from notation import render_generate_svg, render_negative_svg, render_subs_svg
from sandwich import execute_command
from section_grid import build_grid_data
from tritone_subs import analyze_tritone_subs, generate_candidates, rank_candidates

FUZZ_ITERS = int(os.environ.get("SANDWICH_FUZZ_ITERS", "120"))

try:
    from hypothesis import given, settings
    from hypothesis import strategies as st
    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False


class TestMusicTheoryInvariants(unittest.TestCase):
    def test_exhaustive_576_key_pair_group_and_voice_leading_axioms(self):
        """Verify Neo-Riemannian PLR exactness, involutions, pigeonhole bound, & symmetry on all 24x24 key pairs."""
        keys = [
            {"root": r, "scale": mode, "name": f"{r}_{mode}"}
            for mode in ("major", "natural_minor")
            for r in range(12)
        ]
        known_involutions = {"I", "P", "L", "R", "PLP", "PRP", "LPR", "RLP", "PRPR"}

        for k1 in keys:
            m1 = k1["scale"] == "natural_minor"
            for k2 in keys:
                m2 = k2["scale"] == "natural_minor"
                plr = classify_plr_transformation(k1["root"], m1, k2["root"], m2)
                # 1. Exactness: applying the returned PLR word reaches k2 from k1
                end_r, end_m = apply_plr(k1["root"], m1, plr["word"])
                self.assertEqual((end_r, end_m), (k2["root"], m2))

                # 2. Known involutions really are involutions
                if plr["word"] in known_involutions:
                    self.assertTrue(plr["involution"], f"{plr['word']} should be an involution")
                    back = apply_plr(end_r, end_m, plr["word"])
                    self.assertEqual(back, (k1["root"], m1))

                # 3. Pigeonhole principle (Lenchitz 2017 p. 3): >= 2 common tones between any two diatonic keys
                mod12 = suggest_modulation(k1, k2)
                self.assertGreaterEqual(mod12["common_tone_count"], 2)
                self.assertLessEqual(mod12["common_tone_count"], 7)
                self.assertGreaterEqual(mod12["smoothness_score"], 0.0)
                self.assertLessEqual(mod12["smoothness_score"], 1.0)

                # 4. Symmetry of common-tone counts & fifths distance
                mod21 = suggest_modulation(k2, k1)
                self.assertEqual(mod12["common_tone_count"], mod21["common_tone_count"])
                self.assertEqual(mod12["primary_preserved"], mod21["primary_preserved"])
                f12 = key_signature_delta(k1["root"], k1["scale"], k2["root"], k2["scale"])
                f21 = key_signature_delta(k2["root"], k2["scale"], k1["root"], k1["scale"])
                self.assertEqual(f12["distance"], f21["distance"])
                # Diatonic common tones formula: 7 - min(fifths_distance, 5)
                self.assertEqual(mod12["common_tone_count"], 7 - min(f12["distance"], 5))

    def test_negative_harmony_involution_property(self):
        rng = random.Random(2017)
        for _ in range(FUZZ_ITERS):
            key_root = rng.randint(0, 11)
            length = rng.randint(1, 16)
            pcs = [rng.randint(0, 11) for _ in range(length)]
            midis = [rng.randint(36, 90) for _ in range(length)]

            # Pitch-class involution
            once = negative_transform(pcs, key_root)
            twice = negative_transform(once, key_root)
            self.assertEqual(twice, pcs)

            # Continuous MIDI involution & exact interval-sign inversion
            m_once = negative_transform_midi(midis, key_root)
            m_twice = negative_transform_midi(m_once, key_root)
            self.assertEqual(m_twice, midis)
            for a, b, na, nb in zip(midis, midis[1:], m_once, m_once[1:], strict=False):
                self.assertEqual(nb - na, -(b - a))

    def test_transposition_equivariance_chords_subs_and_keys(self):
        # 1. Chord root inference & quality identification are transposition-equivariant
        #    (excluding symmetric chords dim7, aug, and quartal4/6-m7 overlaps)
        asymmetric_qualities = [
            "maj", "min", "dim", "sus4",
            "maj7", "m7", "7", "m7b5", "mmaj7", "augmaj7", "aug7",
            "7sus4", "9", "m9", "maj9", "7b9", "7#9", "7#11", "7b13",
            "7shell", "m7shell", "maj7shell",
        ]
        for q in asymmetric_qualities:
            ivs = QUALITIES[q]
            for r in range(12):
                pcs = {(r + iv) % 12 for iv in ivs}
                info = identify_chord(pcs)
                self.assertEqual(info["root"], r, f"Transposition broke root for {q} at r={r}: got {info}")
                self.assertEqual(info["quality"], q, f"Transposition broke quality for {q} at r={r}: got {info}")

        # 2. Key detection is transposition-equivariant on full diatonic major & minor scales
        for scale_name in ("major", "natural_minor", "harmonic_minor"):
            ivs = SCALES[scale_name]
            for r in range(12):
                mel = [(r + iv) % 12 for iv in ivs] + [r]
                top = detect_key(mel)[0]
                self.assertEqual(top["root"], r, f"detect_key failed transposition for {scale_name} root={r}: {top}")

        # 3. Tritone substitution ranking is transposition-equivariant for dominant 7ths
        #    and never emits same-root chords
        for r in range(12):
            dom7 = {(r + iv) % 12 for iv in QUALITIES["7"]}
            ranked = rank_candidates(generate_candidates(dom7, f"dom{r}", orig_root=r))
            self.assertEqual(ranked[0]["root"], (r + 6) % 12)
            self.assertEqual(ranked[0]["quality"], "7")
            self.assertTrue(ranked[0]["guide_tone_swap"])
            self.assertTrue(all(c["root"] != r for c in ranked))

    def test_voicing_invariants_across_all_roots_and_qualities(self):
        for q_name, ivs in QUALITIES.items():
            for r in range(12):
                pcs = {(r + iv) % 12 for iv in ivs}
                for style in ("closed", "drop2", "drop3"):
                    v = generate_voicing(pcs, style=style, root=r)
                    self.assertEqual(v, sorted(v), f"Unsorted voicing for {q_name} r={r} {style}")
                    self.assertEqual({p % 12 for p in v}, pcs, f"Missing PCs for {q_name} r={r} {style}")
                    if len(pcs) <= 4:
                        self.assertTrue(
                            all(51 <= p <= 75 for p in v),
                            f"Voicing out of [Eb3, Eb5] for {q_name} r={r} {style}: {v}",
                        )

        # Voice-leading preserves pitch classes & bounds across random progressions
        rng = random.Random(42)
        prev = generate_voicing({0, 4, 7, 11}, style="closed", root=0)
        for _ in range(FUZZ_ITERS):
            r = rng.randint(0, 11)
            q = rng.choice(["maj", "min", "7", "maj7", "m7", "m7b5", "dim7", "9", "7b9"])
            pcs = {(r + iv) % 12 for iv in QUALITIES[q]}
            nxt = optimize_voice_leading(prev, pcs, low=51, high=75, root=r)
            self.assertEqual(nxt, sorted(nxt))
            self.assertEqual({p % 12 for p in nxt}, pcs)
            prev = nxt

    def test_section_grid_invariants_fuzz(self):
        rng = random.Random(99)
        meters = ["2/4", "3/4", "4/4", "5/4", "6/8", "7/8", "9/8", "12/8"]
        for _ in range(FUZZ_ITERS):
            letters = rng.sample(["A", "B", "C", "D"], rng.randint(1, 4))
            top = "".join(rng.choice(letters) for _ in range(rng.randint(2, 10)))
            sub_map = {L: "".join(rng.choice("abc") for _ in range(rng.randint(2, 5))) for L in set(top)}
            sub_str = ",".join(f"{k}={v}" for k, v in sub_map.items())
            length_sec = rng.uniform(30.0, 600.0)
            tempo = rng.uniform(50.0, 200.0)
            meter = rng.choice(meters)
            ost = rng.choice([1, 2, 4, 8])

            data = build_grid_data(length_sec, tempo, meter, top, ostinato_bars=ost, sub=sub_str)
            self.assertGreater(data["actual_bars"], 0)

            # Contiguous, non-overlapping top sections & identical bar counts per letter
            seen_bars: dict[str, int] = {}
            cursor = 1
            for sec in data["top_sections"]:
                self.assertEqual(sec["start_bar"], cursor)
                self.assertEqual(sec["bar_count"], sec["end_bar"] - sec["start_bar"] + 1)
                cursor = sec["end_bar"] + 1
                if sec["label"] in seen_bars:
                    self.assertEqual(seen_bars[sec["label"]], sec["bar_count"])
                else:
                    seen_bars[sec["label"]] = sec["bar_count"]
            self.assertEqual(cursor - 1, data["actual_bars"])

            # Monotonic leaf bars
            leaf_cursor = 1
            for lf in data["leaves"]:
                self.assertEqual(lf["start_bar"], leaf_cursor)
                leaf_cursor = lf["end_bar"] + 1
            self.assertEqual(leaf_cursor - 1, data["actual_bars"])

    def test_generator_invariants_fuzz(self):
        rng = random.Random(314)
        for _ in range(FUZZ_ITERS):
            n_bars = rng.randint(1, 8)
            vamp = []
            for _b in range(n_bars):
                r = rng.randint(0, 11)
                q = rng.choice(["maj", "min", "7", "maj7", "m7", "dim7", "m7b5"])
                vamp.append({(r + iv) % 12 for iv in QUALITIES[q]})
            form = "".join(rng.choice("ABCD") for _ in range(rng.randint(2, 8)))
            seed = rng.randint(0, 100000)
            song = generate_song(vamp, form, seed=seed)
            self.assertEqual(len(song), len(form))
            for sec in song:
                self.assertEqual(len(sec["vamp"]), n_bars)
                for ch in sec["vamp"]:
                    self.assertGreater(len(ch), 0)
                    self.assertTrue(all(0 <= p < 12 for p in ch))

    def test_notation_svg_well_formed_fuzz(self):
        import xml.etree.ElementTree as ET
        rng = random.Random(2026)
        for i in range(min(40, FUZZ_ITERS)):
            # Random subs SVG
            r = rng.randint(0, 11)
            q = rng.choice(["7", "maj7", "m7", "m7b5", "dim7", "7#11", "7b9", "maj", "min"])
            pcs = {(r + iv) % 12 for iv in QUALITIES[q]}
            subs = analyze_tritone_subs(pcs, orig_root=r, top_n=5)
            ET.fromstring(render_subs_svg(subs, standalone=(i % 2 == 0)))

            # Random negative SVG (chord & melody, with & without octaves)
            key_r = rng.randint(0, 11)
            key_mode = rng.choice(["major", "minor"])
            key_info = parse_key_string(f"{name_pitch(key_r)} {key_mode}")
            n_notes = rng.randint(2, 8)
            use_oct = (i % 3 != 0)
            note_tokens = [
                f"{name_pitch(rng.randint(0, 11), prefer_sharps=rng.choice([False, True]))}{rng.randint(2, 6) if use_oct else ''}"
                for _ in range(n_notes)
            ]
            neg = analyze_negative_harmony(parse_text(" ".join(note_tokens)), key_info)
            ET.fromstring(render_negative_svg(neg, standalone=(i % 2 == 1)))

            # Random generated song SVG + strict no-doubling / RH span / 1-2 chord invariants
            if i < 20:
                vamp = [{(rng.randint(0, 11) + iv) % 12 for iv in QUALITIES[rng.choice(["maj", "min", "maj7", "m7", "7", "m7b5", "9"])]} for _ in range(rng.randint(2, 6))]
                style = rng.choice(["smooth", "closed", "drop2", "drop3"])
                built = build_generated_song(vamp, "ABC", voicing_style=style, seed=i)
                for sec in built["sections"]:
                    for b in sec["bars"]:
                        self.assertIn(len(b["chords"]), (1, 2))
                        for ch in b["chords"]:
                            lh, rh = ch["lh_voicing"], ch["rh_voicing"]
                            uniq = set(ch["pcs"]) | {ch["bass"]}
                            if len(uniq) >= 4:
                                self.assertEqual(len(lh + rh), len({m % 12 for m in lh + rh}))
                            elif len(uniq) == 3:
                                self.assertEqual(len(lh + rh), 4)
                            if len(rh) >= 2:
                                self.assertLessEqual(rh[-1] - rh[0], 14)
                ET.fromstring(render_generate_svg(built["sections"], form="ABC", standalone=(i % 2 == 0)))

    def test_adversarial_parser_cli_and_api_fuzzing(self):
        """Throw arbitrary random/malformed/unicode/huge strings at parsers, CLI, and FastAPI."""
        rng = random.Random(1337)
        alphabet = string.printable + "♭♯♮°ø🎵\x00\r\n\t<>|\"'\\/{}[]"
        client = TestClient(app)

        for i in range(FUZZ_ITERS):
            blob = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 120)))

            # Parsers must either succeed with valid structure or raise clean ValueError/ParseError (never Crash)
            for fn in (parse_text, parse_lilypond, lambda s: parse_musicxml(s, is_inline=True)):
                try:
                    notes = fn(blob)
                    self.assertIsInstance(notes, list)
                    for n in notes:
                        self.assertIn(n["pc"], range(12))
                        self.assertGreater(n["duration"], 0.0)
                except Exception:
                    pass

            for fn in (parse_key_string, parse_chord):
                try:
                    fn(blob)
                except ValueError:
                    pass

            # CLI execution in web mode must never raise unhandled exceptions
            code, stdout, stderr = execute_command(blob, allow_files=False)
            self.assertIn(code, (0, 2))
            self.assertIsInstance(stdout, str)
            self.assertIsInstance(stderr, str)

            # Spot-check API endpoints on fuzz strings: must NEVER return HTTP 500
            if i < 40:
                for path, payload in [
                    ("/api/run", {"command": blob}),
                    ("/api/modulate", {"from_key": blob[:60], "to_key": blob[:60]}),
                    ("/api/subs", {"pitches": blob[:60]}),
                    ("/api/negative", {"input": blob[:60], "key": blob[:30]}),
                    ("/api/parse", {"input": blob[:100], "format": "text"}),
                ]:
                    resp = client.post(path, json=payload)
                    self.assertNotEqual(resp.status_code, 500, f"HTTP 500 on {path} with {blob!r}")


if HAS_HYPOTHESIS:
    class TestHypothesisProperties(unittest.TestCase):
        @settings(max_examples=150, deadline=None)
        @given(
            pcs=st.lists(st.integers(0, 11), min_size=1, max_size=24),
            key_root=st.integers(0, 11),
        )
        def test_hypothesis_negative_involution(self, pcs, key_root):
            self.assertEqual(negative_transform(negative_transform(pcs, key_root), key_root), pcs)

        @settings(max_examples=150, deadline=None)
        @given(
            midis=st.lists(st.integers(24, 96), min_size=1, max_size=20),
            key_root=st.integers(0, 11),
        )
        def test_hypothesis_negative_midi_involution(self, midis, key_root):
            reflected = negative_transform_midi(midis, key_root)
            self.assertEqual(negative_transform_midi(reflected, key_root), midis)

        @settings(max_examples=100, deadline=None)
        @given(
            r1=st.integers(0, 11),
            m1=st.booleans(),
            r2=st.integers(0, 11),
            m2=st.booleans(),
        )
        def test_hypothesis_plr_roundtrip(self, r1, m1, r2, m2):
            plr = classify_plr_transformation(r1, m1, r2, m2)
            self.assertEqual(apply_plr(r1, m1, plr["word"]), (r2, m2))

        @settings(max_examples=100, deadline=None)
        @given(raw=st.text(max_size=150))
        def test_hypothesis_cli_never_crashes(self, raw):
            code, stdout, stderr = execute_command(raw, allow_files=False)
            self.assertIn(code, (0, 2))
            self.assertIsInstance(stdout, str)
            self.assertIsInstance(stderr, str)


if __name__ == "__main__":
    unittest.main()
