import asyncio
import json
import os
import re
import tempfile
import unittest
import zipfile

from fastapi.testclient import TestClient

from core import (
    PARSE_MAP,
    apply_plr,
    classify_plr_transformation,
    detect_key,
    format_duration,
    format_table,
    generate_voicing,
    get_spelled_pitch,
    harmonize,
    identify_chord,
    infer_root,
    key_signature_delta,
    name_pitch,
    name_voicing,
    negative_transform,
    negative_transform_midi,
    optimize_voice_leading,
    parse_key_string,
    parse_pitch_class,
    rank_all_modulations,
    spell_chord,
    spell_midi_pitch,
    spelled_to_midi,
    suggest_modulation,
)
from generator import (
    RULES,
    build_generated_song,
    generate_song,
    rule_harmonic_extensions,
    rule_modal_mixture,
    rule_relative_key,
    rule_sus_substitution,
    rule_tritone_subs,
)
from main import (
    CommandRequest,
    _render_page,
    app,
    get_index,
    healthz,
    render_markdown_to_html,
    run_command_api,
    run_command_form,
)
from melody_parser import load_melody, parse_lilypond, parse_musicxml, parse_text
from sandwich import execute_command
from section_grid import assign_bars, build_grid_data, build_tree, parse_kv_csv


class TestCore(unittest.TestCase):
    def test_parse_pitch_class(self):
        self.assertEqual(parse_pitch_class("C"), 0)
        self.assertEqual(parse_pitch_class("C#"), 1)
        self.assertEqual(parse_pitch_class("Db"), 1)
        self.assertEqual(parse_pitch_class("B"), 11)
        self.assertEqual(parse_pitch_class("Cb"), 11)
        self.assertEqual(parse_pitch_class("c4"), 0)
        with self.assertRaises(ValueError):
            parse_pitch_class("H")

    def test_name_pitch_and_safe_spelling(self):
        self.assertEqual(name_pitch(0), "c")
        self.assertEqual(name_pitch(1), "db")
        self.assertEqual(name_pitch(1, prefer_sharps=True), "c#")
        # Never emit '???' even on extreme double-flat roots
        spelled = get_spelled_pitch("dbb", 6, 9)
        self.assertNotIn("?", spelled)

        # Ensure spelled_to_midi <-> spell_midi_pitch is an exact inverse for every pitch in PARSE_MAP
        for name in PARSE_MAP:
            norm_name = name.replace("##", "x")
            for octv in (-1, 0, 3, 4, 5, 8):
                m = spelled_to_midi(name, octv)
                self.assertEqual(spell_midi_pitch(m, norm_name), f"{norm_name}{octv}")

    def test_format_duration(self):
        self.assertEqual(format_duration(60), "1:00")
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_duration(120.5), "2:00.50")

    def test_negative_transform_and_midi_reflection(self):
        self.assertEqual(negative_transform([0, 4, 7], 0), [7, 3, 0])
        self.assertEqual(negative_transform([7, 11, 2], 7), [2, 10, 7])

        # Ascending C major scale (C4..C5) reflects to descending G natural minor (G4..G3)
        c_scale_midi = [60, 62, 64, 65, 67, 69, 71, 72]
        neg_midi = negative_transform_midi(c_scale_midi, key_root=0)
        self.assertEqual(neg_midi, [67, 65, 63, 62, 60, 58, 56, 55])

        # Full key string supported in CLI
        code, stdout, _ = execute_command('negative "c4 e4 g4 b4" --key "C major"')
        self.assertEqual(code, 0)
        self.assertIn("g4 eb4 c4 ab3 (abmaj7)", stdout)

        # 7-note scale does not get mislabeled as a single chord
        code2, stdout2, _ = execute_command('negative "c4 d4 e4 f4 g4 a4 b4" --key C')
        self.assertEqual(code2, 0)
        self.assertIn("7-note collection", stdout2)

        # Parallel-mode & chord-aware spelling (no d#5 in Am7b5, no a#5 in Em7b5, clean c | c# axis in A minor)
        code3, stdout3, _ = execute_command('negative "d4 f#4 a4 c5" --key "G major"')
        self.assertEqual(code3, 0)
        self.assertIn("axis: bb | b", stdout3)
        self.assertIn("g5 eb5 c5 a4 (am7b5)", stdout3)

        code4, stdout4, _ = execute_command('negative "e4 g#4 b4 d5" --key "A minor"')
        self.assertEqual(code4, 0)
        self.assertIn("axis: c | c#", stdout4)
        self.assertIn("a5 f5 d5 b4 (bm7b5)", stdout4)

        code5, stdout5, _ = execute_command('negative "c#4 e#4 g#4" --key "F# major"')
        self.assertEqual(code5, 0)
        self.assertIn("Original: c#4 e#4 g#4 (c#)", stdout5)
        self.assertIn("f#5 d5 b4 (bm)", stdout5)

        # Cb / B# / Cbb / Bx octave boundary accuracy (regression #1)
        self.assertEqual(spelled_to_midi("cb", 4), 59)
        self.assertEqual(spelled_to_midi("b#", 3), 60)
        self.assertEqual(spelled_to_midi("cbb", 4), 58)
        self.assertEqual(spelled_to_midi("bx", 3), 61)
        self.assertEqual(spelled_to_midi("b##", 3), 61)

        code6, stdout6, _ = execute_command('negative "cb4 eb4 gb4" --key "Cb major" --json')
        self.assertEqual(code6, 0)
        neg_cb = json.loads(stdout6)
        self.assertEqual(neg_cb["original"]["midis"], [59, 63, 66])
        # Strictly monotonically descending reflection of ascending triad
        self.assertEqual(neg_cb["negative"]["midis"], [66, 62, 59])
        self.assertEqual(neg_cb["negative"]["tokens"], ["f#4", "d4", "b3"])

        code7, stdout7, _ = execute_command('negative "b#3 d#4 f#4" --key "C major" --json')
        self.assertEqual(code7, 0)
        neg_bs = json.loads(stdout7)
        self.assertEqual(neg_bs["original"]["midis"], [60, 63, 66])
        self.assertEqual(neg_bs["negative"]["midis"], [67, 64, 61])
        self.assertEqual(neg_bs["negative"]["tokens"], ["g4", "e4", "c#4"])

    def test_generate_voicing_root_stacked_tertian_and_drops(self):
        pcs = {0, 4, 7}
        closed = generate_voicing(pcs, style="closed", base_octave=4)
        self.assertEqual(closed, [60, 64, 67])

        drop2 = generate_voicing(pcs, style="drop2", base_octave=4)
        self.assertEqual(drop2, [52, 60, 67])

        # Non-C root: F major {5, 9, 0} stacked from F
        f_closed = generate_voicing({0, 5, 9}, style="closed", base_octave=4)
        self.assertEqual(f_closed, [53, 57, 60])

        # Extended chord C9 {0, 2, 4, 7, 10}: 9th (D) MUST stack above the 7th, never as C-D-E cluster
        c9_closed = generate_voicing({0, 2, 4, 7, 10}, style="closed", base_octave=4, root=0)
        self.assertEqual(c9_closed, [60, 64, 67, 70, 74])

        # Every root (0..11) maj7 in closed, drop2, drop3 stays within [51 (Eb3), 75 (Eb5)]
        for r in range(12):
            chord_pcs = {(r + iv) % 12 for iv in (0, 4, 7, 11)}
            for style in ("closed", "drop2", "drop3"):
                v = generate_voicing(chord_pcs, style=style)
                self.assertTrue(
                    all(51 <= p <= 75 for p in v),
                    f"Voicing out of [Eb3, Eb5] for root {r} ({style}): {v}",
                )

    def test_optimize_voice_leading_mixed_cardinality_and_custom_range(self):
        prev = [48, 52, 55]
        next_voicing = optimize_voice_leading(prev, {7, 11, 2, 5})
        self.assertEqual(len(next_voicing), 4)
        self.assertEqual({p % 12 for p in next_voicing}, {7, 11, 2, 5})

        # Custom high register (C5..C7 = 72..96) works dynamically
        high_v = optimize_voice_leading([72, 76, 79], {5, 9, 0}, low=72, high=96)
        self.assertTrue(all(72 <= p <= 96 for p in high_v))
        self.assertEqual({p % 12 for p in high_v}, {5, 9, 0})

    def test_infer_root_and_identify_chord_including_shells_and_alterations(self):
        self.assertEqual(identify_chord({8, 0, 3, 7})["symbol"], "abmaj7")
        self.assertEqual(infer_root({11, 2, 5, 9}), 11)
        self.assertEqual(identify_chord({11, 2, 5, 9})["symbol"], "bm7b5")
        self.assertEqual(infer_root({11, 2, 5}), 11)
        self.assertEqual(identify_chord({11, 2, 5})["symbol"], "bdim")

        # Cm7 shell {C, Eb, Bb} MUST be cm7(no5), never Eb major!
        cm7_shell = identify_chord({0, 3, 10})
        self.assertEqual(cm7_shell["root"], 0)
        self.assertEqual(cm7_shell["quality"], "m7shell")

        # C7b9 {C, E, G, Bb, Db} preserves b9
        c7b9 = identify_chord({0, 4, 7, 10, 1})
        self.assertEqual(c7b9["symbol"], "c7b9")

        # C7#11 {C, E, G, Bb, F#} preserves #11
        c7s11 = identify_chord({0, 4, 7, 10, 6})
        self.assertEqual(c7s11["symbol"], "c7#11")

        # D9#11 {D, F#, A, C, E, G#} and F#m9b5 {F#, A, C, E, G#} identify cleanly
        d9s11 = identify_chord({2, 6, 9, 0, 4, 8}, prefer_sharps=True)
        self.assertEqual(d9s11["symbol"], "d9#11")
        self.assertEqual(d9s11["spelling"], "d f# a c e g#")

        fsm9b5 = identify_chord({6, 9, 0, 4, 8}, prefer_sharps=True)
        self.assertEqual(fsm9b5["symbol"], "f#m9b5")

        # Double-sharp '##' notation parses cleanly; explicit spell_chord preserves d#7's fx,
        # while identify_chord avoids double-accidental chord roots when a clean enharmonic exists
        self.assertEqual(parse_pitch_class("f##"), 7)
        self.assertEqual(spell_chord("d#", "7"), "d# fx a# c#")
        self.assertEqual(identify_chord({3, 7, 10, 1}, prefer_sharps=True)["symbol"], "eb7")
        self.assertEqual(identify_chord({3, 7, 10, 1}, prefer_sharps=True)["spelling"], "eb g bb db")
        self.assertEqual(identify_chord({10, 2, 5, 9}, prefer_sharps=True)["symbol"], "bbmaj7")
        self.assertEqual(identify_chord({6, 9, 1, 4}, prefer_sharps=False)["symbol"], "f#m7")
        self.assertEqual(identify_chord({6, 9, 0, 4}, prefer_sharps=False)["symbol"], "f#m7b5")
        self.assertEqual(identify_chord({1, 4, 7, 11}, prefer_sharps=False)["symbol"], "c#m7b5")
        self.assertEqual(identify_chord({8, 11, 2, 6}, prefer_sharps=False)["symbol"], "g#m7b5")

        # Voicing spelling follows chord tertian spelling (no gb4 in gmaj13, cb5 in db9!)
        self.assertEqual(name_voicing([64, 67, 71, 74, 78], prefer_sharps=False, spelling="g b d f# a e"), "e4 g4 b4 d5 f#5")
        self.assertEqual(name_voicing([61, 65, 68, 71], prefer_sharps=False, spelling="db f ab cb"), "db4 f4 ab4 cb5")

    def test_neo_riemannian_plr_and_prp_fix(self):
        # Major -> Minor PRP is diff == 3 (C major -> eb minor), NOT diff == 1!
        plr_c_ebm = classify_plr_transformation(0, False, 3, True)
        self.assertEqual(plr_c_ebm["word"], "PRP")
        self.assertTrue(plr_c_ebm["involution"])

        # Major -> Minor diff == 1 (C major -> c# minor) is SLIDE (LPR)
        plr_c_csm = classify_plr_transformation(0, False, 1, True)
        self.assertEqual(plr_c_csm["word"], "LPR")
        self.assertEqual(apply_plr(0, False, "LPR"), (1, True))

        # Minor -> Major PRP (bb minor -> G major)
        plr_bbm_g = classify_plr_transformation(10, True, 7, False)
        self.assertEqual(plr_bbm_g["word"], "PRP")
        self.assertEqual(apply_plr(10, True, "PRP"), (7, False))

        # Major -> Minor PLP (C major -> g# minor)
        plr_c_gsm = classify_plr_transformation(0, False, 8, True)
        self.assertEqual(plr_c_gsm["word"], "PLP")
        self.assertEqual(apply_plr(0, False, "PLP"), (8, True))

        # Key signature delta checks
        d_c_gsm = key_signature_delta(0, "major", 8, "natural_minor", "c", "g#")
        self.assertEqual(d_c_gsm["minimal_delta"], 5)

        # Riemannian dualism: on minor keys, RL is +1 fifth (dominant) and LR is -1 fifth (subdominant)
        plr_am_em = classify_plr_transformation(9, True, 4, True)
        self.assertEqual(plr_am_em["word"], "RL")
        self.assertIn("+1 fifth", plr_am_em["description"])
        plr_am_dm = classify_plr_transformation(9, True, 2, True)
        self.assertEqual(plr_am_dm["word"], "LR")
        self.assertIn("-1 fifth", plr_am_dm["description"])

    def test_format_table_alignment(self):
        tbl = format_table(
            ["Key/Scale", "Score", "Fit"],
            [["a melodic_minor", "1.058", "100%"], ["a major", "0.910", "86%"]],
            right_align={1, 2},
        )
        lines = tbl.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0], "Key/Scale        Score   Fit")
        self.assertEqual(lines[1], "---------------  -----  ----")
        self.assertEqual(lines[2], "a melodic_minor  1.058  100%")
        self.assertEqual(lines[3], "a major          0.910   86%")

    def test_modulation_voice_leading_and_all_24(self):
        # Relative keys: C major -> a minor (7 common tones, modal relabeling)
        k_c = parse_key_string("C major")
        k_am = parse_key_string("a minor")
        ex1 = suggest_modulation(k_c, k_am)
        self.assertEqual(len(ex1["pivots"]), 7)
        self.assertEqual(ex1["common_tone_count"], 7)
        self.assertEqual(ex1["primary_preserved"], 4)
        self.assertEqual(ex1["secondary_overlap"], 2)
        self.assertEqual(ex1["plr"]["word"], "R")

        # Minimally smooth hexatonic pole: C major -> g# minor (PLP)
        k_gsm = parse_key_string("g# minor")
        ex4 = suggest_modulation(k_c, k_gsm)
        self.assertEqual(ex4["common_tone_count"], 2)
        shifts4 = {ct["pitch"]: ct["shift"] for ct in ex4["common_tones"]}
        self.assertEqual(shifts4["E"], "T -> P")
        self.assertEqual(shifts4["B"], "D -> T")
        self.assertEqual(ex4["target_v7"]["name"], "d#7")
        self.assertEqual(ex4["plr"]["word"], "PLP")
        self.assertIn("minimally smooth", ex4["smoothness"])

        # Exhaustive 24-key comparison: exactly 6 keys have 2 common tones
        all24 = rank_all_modulations(k_c)
        self.assertEqual(len(all24), 24)
        two_ct = [r for r in all24 if r["common_tones"] == 2]
        self.assertEqual(len(two_ct), 6)

        # Tritone-axis exchange: bb minor -> G major (PRP)
        k_bbm = parse_key_string("bb minor")
        k_gmaj = parse_key_string("G major")
        ex5 = suggest_modulation(k_bbm, k_gmaj, include_harmonic_minor=True)
        self.assertEqual(ex5["common_tone_count"], 2)
        self.assertEqual(ex5["plr"]["word"], "PRP")
        pitches5 = {ct["pitch"] for ct in ex5["common_tones"]}
        self.assertIn("Gb -> F#", pitches5)
        self.assertIn("C", pitches5)
        self.assertIsNotNone(ex5["dim7_pivot"])
        self.assertEqual(ex5["dim7_pivot"]["pcs"], {9, 0, 3, 6})
        self.assertEqual(len(ex5["shared_tritones"]), 1)

        # Picardy third + harmonic minor leading tone bridging: g minor -> E major
        k_gm = parse_key_string("g minor")
        k_emaj = parse_key_string("E major")
        ex6 = suggest_modulation(k_gm, k_emaj, picardy_third=True, include_harmonic_minor=True)
        extra_pitches = {x["pitch"] for x in ex6["extra_common_tones"]}
        self.assertIn("B", extra_pitches)
        self.assertIn("F#", extra_pitches)
        self.assertIn("bridged minimal overlap", ex6["smoothness"])

        # Flat-key pivots preserve flat spelling (Gb major -> Eb minor uses gb, abm, cb, NOT f#, g#min, b)
        ex_gb = suggest_modulation(parse_key_string("Gb major"), parse_key_string("Eb minor"))
        pivot_names = [p["name"] for p in ex_gb["pivots"]]
        self.assertIn("gb", pivot_names)
        self.assertIn("cb", pivot_names)
        self.assertNotIn("f#", pivot_names)

        # Parallel same-tonic modulation does not report a trivial bdim7 == bdim7 pivot
        ex_par = suggest_modulation(parse_key_string("C major"), parse_key_string("c minor"))
        self.assertIsNone(ex_par["dim7_pivot"])

    def test_detect_key_krumhansl_robustness(self):
        # Basic triad
        self.assertEqual(detect_key([0, 4, 7])[0]["name"], "c major")

        # Open diatonic scale collection c d e f g a b MUST detect c major (never b locrian!)
        self.assertEqual(detect_key([0, 2, 4, 5, 7, 9, 11])[0]["name"], "c major")

        # Whole-tone scale starting on C detects c whole_tone (not a# whole_tone)
        self.assertEqual(detect_key([0, 2, 4, 6, 8, 10])[0]["name"], "c whole_tone")

        # Chromatic passing tone F# in a heavily C-major melody MUST stay in C major (not G major!)
        mel = [0, 4, 7, 0, 4, 7, 0, 2, 4, 5, 6, 7, 4, 2, 0]
        top = detect_key(mel)[0]
        self.assertEqual((top["root"], top["scale"]), (0, "major"))

        # Leading-tone G# -> A cadence resolves to A minor
        a_min_mel = [9, 11, 0, 2, 4, 5, 8, 9]
        top_min = detect_key(a_min_mel)[0]
        self.assertEqual(top_min["root"], 9)
        self.assertIn("minor", top_min["scale"])

        # 3-note augmented triad c e g# picks c whole_tone (regression #5),
        # while 3-note cadence g b c still resolves to c major
        self.assertEqual(detect_key([0, 4, 8], prefer_sharps_hint=True)[0]["name"], "c whole_tone")
        self.assertEqual(detect_key([4, 8, 0])[0]["name"], "e whole_tone")
        self.assertEqual(detect_key([7, 11, 0])[0]["name"], "c major")

    def test_harmonize_viterbi_arpeggio_and_chromatic(self):
        # Diatonic scale (voicings dropped from harmonize)
        notes = parse_text("c4 d4 e4 f4 g4 a4 b4 c5")
        harm = harmonize(notes)
        romans = [h["roman"] for h in harm]
        self.assertEqual(romans[0], "I")
        self.assertEqual(romans[-1], "I")
        self.assertTrue(any(r in ("IV", "V", "vi") for r in romans))
        self.assertTrue(all("voicing_name" not in h for h in harm))
        # Pure diatonic scale should not inject spurious secondary dominants
        self.assertTrue(all(not r.startswith("V7/") for r in romans))

        # Sub-beat C major arpeggio should hold I instead of thrashing chords every eighth note
        arp = parse_text("c4e e4e g4e c5e")
        arp_harm = harmonize(arp)
        self.assertEqual(arp_harm[0]["roman"], "I")
        self.assertEqual(arp_harm[1]["roman"], "I")

        # Chromatic F# resolving to G in C major invokes V7/V (D7) and spells melody note as f# (never gb!)
        chrom = parse_text("c4q e4q f#4q g4h")
        chrom_harm = harmonize(chrom, key="C major")
        self.assertEqual(chrom_harm[2]["roman"], "V7/V")
        self.assertEqual(chrom_harm[2]["chord"], "d7")
        self.assertEqual(chrom_harm[2]["melody_note"], "f#")
        self.assertEqual(chrom_harm[3]["roman"], "V")
        self.assertEqual(chrom_harm[1]["chord"], "am")

        # G minor raised leading tone F# spells as f# (never gb!) over V (d)
        gm_notes = parse_text("g4 a4 bb4 c5 d5 eb5 f#5 g5")
        gm_harm = harmonize(gm_notes, key="G minor")
        self.assertEqual(gm_harm[6]["melody_note"], "f#")
        self.assertEqual(gm_harm[6]["roman"], "V")

        # C# minor raised leading tone B# spells as b# (never c!) over V (g#)
        csm_notes = parse_text("c#4 d#4 e4 f#4 g#4 a4 b#4 c#5")
        csm_harm = harmonize(csm_notes, key="C# minor")
        self.assertEqual(csm_harm[6]["melody_note"], "b#")

        # Minor melody ending ^7 -> ^1 uses major V -> i
        minor_notes = parse_text("a4 b4 c5 d5 e5 f5 g#5 a5")
        minor_harm = harmonize(minor_notes)
        self.assertEqual(minor_harm[-2]["roman"], "V")
        self.assertEqual(minor_harm[-1]["roman"], "i")

        # Secondary dominants with sevenths use V7/V (never V7/V7)
        chrom_7 = harmonize(parse_text("c4 e4 f#4 g4"), include_sevenths=True, key="C major")
        self.assertEqual(chrom_7[2]["roman"], "V7/V")
        self.assertEqual(chrom_7[0]["roman"], "I")
        self.assertEqual(chrom_7[3]["roman"], "V")

        # Selective sevenths on minor melody with raised ^7 uses clean tonic i (never ammaj7/imaj7!)
        # while using V7 on dominant beats (regression #6)
        minor_7 = harmonize(minor_notes, include_sevenths=True)
        self.assertEqual(minor_7[0]["chord"], "am")
        self.assertEqual(minor_7[0]["roman"], "i")
        self.assertEqual(minor_7[-2]["chord"], "e7")
        self.assertEqual(minor_7[-2]["roman"], "V7")
        self.assertEqual(minor_7[-1]["chord"], "am")
        self.assertEqual(minor_7[-1]["roman"], "i")
        self.assertTrue(all(h["chord"] != "ammaj7" for h in minor_7))

        # Selective sevenths on C major scale uses a mix of triads and musical 7ths (ii7 -> V7 -> I)
        cmaj_7 = harmonize(parse_text("c4q d4e e4e f4q g4q a4q b4q c5h"), include_sevenths=True)
        self.assertEqual(cmaj_7[0]["roman"], "I")
        self.assertEqual(cmaj_7[-1]["roman"], "I")
        self.assertEqual(cmaj_7[-2]["roman"], "V7")
        self.assertTrue(any(h["roman"] in ("I", "IV", "V", "vi") for h in cmaj_7))
        self.assertTrue(any("7" in h["roman"] for h in cmaj_7))

    def test_generator_theory_fixes(self):
        c_vamp = [{0, 4, 7}, {5, 9, 0}, {7, 11, 2}, {0, 4, 7}]  # C - F - G - C

        # Relative key preserves the C major / A minor diatonic collection (no C#, F#, G#!)
        rel = rule_relative_key(c_vamp)
        c_diatonic = {0, 2, 4, 5, 7, 9, 11}
        for chord in rel:
            self.assertTrue(chord.issubset(c_diatonic), f"Relative key introduced non-diatonic tones: {chord}")
        self.assertEqual(rel[0], {9, 0, 4})  # Am

        # Modal mixture preserves V (G major) while borrowing iv (Fm) and i (Cm)
        mix = rule_modal_mixture(c_vamp)
        self.assertEqual(mix[0], {0, 3, 7})    # Cm
        self.assertEqual(mix[1], {5, 8, 0})    # Fm
        self.assertEqual(mix[2], {7, 11, 2})   # G major preserved!

        # Harmonic extensions never add natural 11 (+5) onto a major chord
        for seed in range(20):
            import random
            ext = rule_harmonic_extensions([{0, 4, 7, 11}], rng=random.Random(seed))
            self.assertNotIn(5, ext[0], "Avoid-note natural 11 added to Cmaj7!")

        # Tritone sub on dim7 actually changes the chord (no longer a no-op!)
        dim_vamp = [{0, 4, 7}, {11, 2, 5, 8}]
        ts = rule_tritone_subs(dim_vamp)
        self.assertNotEqual(ts[1], {11, 2, 5, 8})

        # Reproducibility with seed & all rules preserve length
        vamp4 = [{0, 4, 7, 11}, {2, 5, 9, 0}, {7, 11, 2, 5}, {0, 4, 7, 11}]
        for name, rule_fn in RULES:
            out = rule_fn(vamp4)
            self.assertEqual(len(out), len(vamp4), f"Rule {name} changed vamp length")
            self.assertTrue(all(len(c) > 0 for c in out))

        song1 = generate_song(vamp4, "ABCDEF", seed=7)
        song2 = generate_song(vamp4, "ABCDEF", seed=7)
        self.assertEqual(song1, song2)

        # Regression #3: clean enharmonic roots, sus4 fix, & jazz/Kapustin section invariants
        sus_out = rule_sus_substitution([{8, 0, 3, 7}])
        self.assertEqual(identify_chord(sus_out[0])["symbol"], "abmaj7sus4")

        client = TestClient(app)
        for vamp_str, seed in [
            ("d f a c | g b d f | c e g b | a c# e g", 1),
            ("ab c eb g | ab c d f | ab c eb g | ab c db f", 7),
            ("c e g b | a c e g | d f a c | g b d f", 13),
        ]:
            resp = client.post("/api/generate", json={"vamp": vamp_str, "form": "ABC", "voicing": "smooth", "seed": seed})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["seed"], seed)
            for sec in data["sections"]:
                for bar in sec["bars"]:
                    self.assertIn(len(bar["chords"]), (1, 2))
                    for ch in bar["chords"]:
                        self.assertNotIn("(maj7)", ch["symbol"])
                        self.assertNotIn("a#maj7", ch["symbol"])
                        self.assertNotIn("gbm7", ch["symbol"])
                        self.assertNotIn("x", ch["spelling"])
                        self.assertNotIn("bbb", ch["spelling"])
                        self.assertNotIn("dbb", ch["spelling"])

        # Musicality invariants across 50 seeds on the default ABACA vamp:
        # - zero 2-chord ping-pong collapses (>= 3 unique chords per section)
        # - Pedal Point NEVER appears in Section B; when in C, strictly off-tonic (V, IV, or bII)
        # - B and C never duplicate each other's progression
        # - Final bars split into 2-chord turnarounds frequently; earlier bars split sparingly
        vamp_ab = [{8, 0, 3, 7}, {2, 5, 8, 0}, {8, 0, 3, 7}, {1, 5, 8, 0}]
        final_splits = 0
        earlier_splits = 0
        c_pedal_count = 0
        for seed in range(1, 51):
            built = build_generated_song(vamp_ab, "ABACA", prefer_sharps=False, voicing_style="smooth", seed=seed)
            sec_b = built["sections"][1]
            sec_c = built["sections"][3]
            self.assertIsNone(sec_b["pedal"], f"Pedal Point must never appear in Section B (seed={seed})")
            self.assertNotEqual(
                [b["symbol"] for b in sec_b["bars"]],
                [b["symbol"] for b in sec_c["bars"]],
                f"Section B and C duplicated on seed={seed}",
            )
            if sec_c["pedal"] is not None:
                c_pedal_count += 1
                self.assertIn(sec_c["pedal_degree"], ("V", "IV", "bII"))
                self.assertNotEqual(sec_c["pedal"], "ab")
            for sec in (sec_b, sec_c):
                uniq_syms = {ch["symbol"] for b in sec["bars"] for ch in b["chords"]}
                self.assertGreaterEqual(len(uniq_syms), 3, f"2-chord ping-pong collapse on seed={seed} Sec {sec['section']}: {uniq_syms}")
                if len(sec["bars"][-1]["chords"]) == 2:
                    final_splits += 1
                for b in sec["bars"][:-1]:
                    if len(b["chords"]) == 2:
                        earlier_splits += 1
        self.assertGreater(final_splits, 45, "Final turnaround bar should frequently split into 2 chords")
        self.assertGreater(earlier_splits, 5, "Earlier bars should occasionally split into 2 chords")
        self.assertLessEqual(c_pedal_count, 20, "C-section Pedal Point should remain rare")

        # Omitted seed returns a replayable integer seed that reproduces identically
        auto_res = client.post(
            "/api/generate",
            json={"vamp": "ab c eb g | ab c d f | ab c eb g | ab c db f", "form": "ABC", "voicing": "smooth"},
        ).json()
        self.assertIsInstance(auto_res["seed"], int)
        replay = client.post(
            "/api/generate",
            json={"vamp": "ab c eb g | ab c d f | ab c eb g | ab c db f", "form": "ABC", "voicing": "smooth", "seed": auto_res["seed"]},
        ).json()
        self.assertEqual(auto_res, replay)

    def test_melody_parser_formats_lilypond_mxl_and_barlines(self):
        # Text with barlines, double dots, rests (including bare dotted rests r., r..), flat eighth notes
        notes = load_melody("c4q.. | ebe rq | d4e e4e f4h")
        self.assertEqual(len(notes), 5)
        self.assertAlmostEqual(notes[0]["duration"], 1.75)
        self.assertEqual(notes[1]["pc"], 3)

        # Regression #4: dotted bare rests r., r.., r...
        dotted_rest = parse_text("c4q r. d4q r.. e4q")
        self.assertEqual(len(dotted_rest), 3)
        self.assertAlmostEqual(dotted_rest[1]["start"], 2.5)
        self.assertAlmostEqual(dotted_rest[2]["start"], 5.25)

        # LilyPond: \key d \major and \time 3/4 MUST NOT inject phantom 'd'; <a cis e>2 is simultaneous; ties/slurs preserved
        ly_text = r"\relative c' { \key d \major \time 3/4 d4( e) fis~ fis8 r8 <a cis e>2 d2. }"
        ly_notes = parse_lilypond(ly_text)
        # d4, e4, fis4, fis8, a2, cis2, e2, d2. => 8 notes (no phantom d from \key!)
        self.assertEqual(len(ly_notes), 8)
        self.assertEqual(ly_notes[0]["pc"], 2)  # D
        self.assertEqual(ly_notes[2]["pc"], 6)  # F#
        self.assertEqual(ly_notes[2]["name"], "f#")
        # Chord tones share identical start time
        self.assertAlmostEqual(ly_notes[4]["start"], ly_notes[5]["start"])
        self.assertAlmostEqual(ly_notes[5]["start"], ly_notes[6]["start"])

        # Compressed .mxl ZIP archive + decimal <alter>1.0</alter> + multi-part cursor reset
        xml_str = """<score-partwise>
        <part id="P1"><measure><attributes><divisions>1</divisions></attributes>
        <note><pitch><step>F</step><alter>1.0</alter><octave>4</octave></pitch><duration>2</duration></note>
        </measure></part>
        <part id="P2"><measure><attributes><divisions>1</divisions></attributes>
        <note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration></note>
        </measure></part></score-partwise>"""
        with tempfile.TemporaryDirectory() as tmpdir:
            mxl_path = os.path.join(tmpdir, "test.mxl")
            with zipfile.ZipFile(mxl_path, "w") as zf:
                zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>')
                zf.writestr("score.xml", xml_str)
            mxl_notes = load_melody(mxl_path)
            self.assertEqual(len(mxl_notes), 2)
            self.assertEqual(mxl_notes[0]["pc"], 6)       # F#
            self.assertAlmostEqual(mxl_notes[1]["start"], 0.0)  # Part 2 cursor reset

    def test_section_grid_balanced_allocation(self):
        subs = parse_kv_csv("A=aaba,B=aabc,C=aabc")
        root = build_tree("ABACABA", subs)
        actual_bars, mismatch = assign_bars(root, total_bars=80, ostinato_bars=4)
        self.assertEqual(actual_bars, 80)
        self.assertEqual(mismatch, 0)

        # 240-bar ABACABA (60 cycles of 4 bars): must scale proportionally (A=2, B=2, C=3),
        # NOT dump 9 cycles into C!
        data240 = build_grid_data(
            length_sec=720, tempo=80, meter="4/4", ostinato_bars=4,
            top="ABACABA", sub="A=aaba,B=aabc,C=aabc",
        )
        self.assertEqual(data240["actual_bars"], 240)
        bar_counts = {sec["label"]: sec["bar_count"] for sec in data240["top_sections"]}
        self.assertEqual(bar_counts["A"], 32)
        self.assertEqual(bar_counts["B"], 32)
        self.assertEqual(bar_counts["C"], 48)

    def test_web_mode_hardening_and_cli_commands(self):
        for cmd in [
            'parse "c4 d4 e4 f4"',
            'grid --length-sec 240 --tempo 80 --meter 4/4 --top ABACABA --sub "A=aaba,B=aabc,C=aabc"',
            'subs "c e g bb" --target f',
            'key "c d e f g a b"',
            'harmonize "c4 e4 g4 a4"',
            'generate "ab c eb g | ab c d f" --form ABA --seed 1',
            'negative "c4 e4 g4" --key "C major"',
            'modulate "C minor" "Eb major" --all-24',
        ]:
            code, stdout, stderr = execute_command(cmd)
            self.assertEqual(code, 0, f"Command failed: {cmd} -> {stderr}")
            self.assertTrue(len(stdout) > 0)

        # Security / invalid input checks
        code, _, _ = execute_command('parse "LICENSE"', allow_files=False)
        self.assertEqual(code, 2)
        code_df, _, _ = execute_command('parse "src/Dockerfile"', allow_files=False)
        self.assertEqual(code_df, 2)
        code2, _, stderr2 = execute_command('parse "song.mid"', allow_files=False)
        self.assertEqual(code2, 2)
        self.assertIn("disabled in web mode", stderr2)

        xxe_xml = '<!DOCTYPE lolz [<!ENTITY lol "lol">]><score-partwise></score-partwise>'
        with self.assertRaises(ValueError):
            parse_musicxml(xxe_xml, is_inline=True)

        for bad_cmd in [
            'grid --length-sec 1000000000 --tempo 120 --meter 4/4 --top AB',
            'grid --length-sec inf --tempo 120 --meter 4/4 --top AB',
            'grid --length-sec 120 --tempo nan --meter 4/4 --top AB',
            'parse "c4:inf"',
            'parse "c4:nan"',
            'parse "r0"',
            'parse --format lilypond "{ c0 }"',
            'subs "c e g bb" --top 500',
            'generate "c e g" --form ' + ("A" * 100),
            'parse "' + ("c4 " * 1000) + '"',
        ]:
            b_code, _, _ = execute_command(bad_cmd, allow_files=False)
            self.assertEqual(b_code, 2, f"Expected failure for: {bad_cmd}")

    def test_web_app_endpoints_and_button_ui(self):
        client = TestClient(app)

        # Health & security headers
        r = client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])

        # HTML page & XSS escaping
        page = _render_page(command='key "c e g"', stdout="Key Detection Results\n", stderr="<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        html_out = render_markdown_to_html("# Heading\n| A | B |\n|---|---|\n| 1 | 2 |")
        self.assertIn("<table", html_out)

        # All structured JSON endpoints
        self.assertEqual(
            client.post("/api/modulate", json={"from_key": "C major", "to_key": "g# minor", "all_24": True}).status_code,
            200,
        )
        self.assertEqual(client.post("/api/subs", json={"pitches": "g b d f", "target": "c"}).status_code, 200)
        harm_resp = client.post("/api/harmonize", json={"input": "c4q e4q f#4q g4h", "key": "C major"})
        self.assertEqual(harm_resp.status_code, 200)
        harm_data = harm_resp.json()
        self.assertNotIn("voicing", harm_data)
        self.assertEqual(harm_data["events"][2]["melody_note"], "f#")
        self.assertEqual(client.post("/api/negative", json={"input": "c4 e4 g4 b4", "key": "C major"}).status_code, 200)
        self.assertEqual(
            client.post("/api/grid", json={"length_sec": 240, "tempo": 80, "meter": "4/4", "top": "ABACA", "sub": "A=aaba,B=aabc,C=aabc"}).status_code,
            200,
        )
        self.assertEqual(client.post("/api/generate", json={"vamp": "c e g | f a c", "form": "ABA", "seed": 1}).status_code, 200)
        self.assertEqual(client.post("/api/parse", json={"input": "c4q d4e e4e", "format": "text"}).status_code, 200)
        self.assertEqual(client.post("/api/key", json={"pitches": "c d e f g a b"}).status_code, 200)
        self.assertEqual(client.post("/api/run", json={"command": 'key "c e g"'}).status_code, 200)

        # Removed endpoints return 404
        self.assertEqual(client.get("/download/sandwich-cli.zip").status_code, 404)
        self.assertEqual(client.post("/api/cycle", json={"preset": "kapustin"}).status_code, 404)

        # Async handlers directly
        self.assertEqual(asyncio.run(healthz())["status"], "ok")
        self.assertIn("Key Detection Results", asyncio.run(get_index(cmd='key "c e g"')))
        self.assertIn("Tritone substitution", asyncio.run(run_command_form(command='subs "c e g bb"')))
        self.assertEqual(asyncio.run(run_command_api(CommandRequest(command='key "c d e f g a b"'))).status_code, 200)

        # Button-first web UI, embedded OpenDyslexic fonts, light/dark toggle, notation & download svg
        idx_resp = client.get("/")
        self.assertEqual(idx_resp.status_code, 200)
        self.assertIn("what would you like to do?", idx_resp.text)
        self.assertIn("dyslexia-friendly", idx_resp.text)
        self.assertIn("source code / download sandwich (github)", idx_resp.text)
        self.assertIn("back", idx_resp.text)
        self.assertIn("surprise me", idx_resp.text)
        self.assertIn("download json", idx_resp.text)
        self.assertIn("download svg", idx_resp.text)
        self.assertIn("keyboard notation", idx_resp.text)
        self.assertIn("include 7th chords", idx_resp.text)
        self.assertNotIn("howto-modal", idx_resp.text)
        self.assertNotIn("docs/howto.md", idx_resp.text)

        # API include_svg opt-in works cleanly without cluttering default JSON responses
        gen_no_svg = client.post("/api/generate", json={"vamp": "ab c eb g | ab c d f", "form": "AB", "seed": 7}).json()
        self.assertNotIn("svg", gen_no_svg)
        gen_svg = client.post(
            "/api/generate",
            json={"vamp": "ab c eb g | ab c d f", "form": "AB", "voicing": "smooth", "seed": 7, "include_svg": True},
        ).json()
        self.assertIn("svg", gen_svg)
        self.assertTrue(gen_svg["svg"].lstrip().startswith("<svg"))

        subs_svg = client.post("/api/subs", json={"pitches": "g b d f", "target": "c", "include_svg": True}).json()
        self.assertIn("svg", subs_svg)
        self.assertIn("notehead-filled", subs_svg["svg"])

        neg_svg = client.post("/api/negative", json={"input": "c4 e4 g4 b4", "key": "C major", "include_svg": True}).json()
        self.assertIn("svg", neg_svg)
        self.assertIn("original (Cmaj7)", neg_svg["svg"])

        font_reg = client.get("/fonts/OpenDyslexic-Regular.woff")
        self.assertEqual(font_reg.status_code, 200)
        self.assertEqual(font_reg.headers["content-type"], "font/woff")
        font_bold = client.get("/fonts/OpenDyslexic-Bold.woff")
        self.assertEqual(font_bold.status_code, 200)
        self.assertEqual(client.get("/fonts/nope.woff").status_code, 404)

    def test_strict_no_audio_ever(self):
        """Rule #1: NO AUDIO EVER NO MATTER WHAT."""
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        forbidden = re.compile(
            r"\b(?:AudioContext|webkitAudioContext|OscillatorNode|AudioBuffer|speechSynthesis|"
            r"playSound|winsound|simpleaudio|pyaudio|pygame\.mixer|Tone\.Synth)\b|<audio\b",
            re.IGNORECASE,
        )
        checked = 0
        for dirpath, _, filenames in os.walk(os.path.join(repo_root, "src")):
            if "tests" in dirpath.split(os.sep):
                continue
            for fn in filenames:
                if fn.endswith(".py"):
                    fpath = os.path.join(dirpath, fn)
                    with open(fpath, "r", encoding="utf-8") as f:
                        content = f.read()
                    checked += 1
                    match = forbidden.search(content)
                    if match is not None:
                        self.fail(f"Forbidden audio reference {match.group(0)!r} found in {fpath}")
        self.assertGreater(checked, 0)

    def test_human_facing_copy_hygiene(self):
        """Enforce no 'silent' anywhere, and no '**' or backticks in docs or CLI output."""
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        no_silent_paths = [
            os.path.join(repo_root, "docs", "readme.md"),
            os.path.join(repo_root, "docs", "howto.md"),
            os.path.join(repo_root, "src", "pyproject.toml"),
            os.path.join(repo_root, "sandwich.py"),
            os.path.join(repo_root, "src", "core.py"),
            os.path.join(repo_root, "src", "main.py"),
            os.path.join(repo_root, "src", "notation.py"),
            os.path.join(repo_root, "src", "web_ui.py"),
            os.path.join(repo_root, "src", "sandwich.py"),
        ]
        for path in no_silent_paths:
            with open(path, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertNotIn("silent", txt.lower(), f"Found forbidden word 'silent' in {path}")

        for doc_path in (
            os.path.join(repo_root, "docs", "readme.md"),
            os.path.join(repo_root, "docs", "howto.md"),
        ):
            with open(doc_path, "r", encoding="utf-8") as f:
                doc_txt = f.read()
            self.assertNotIn("**", doc_txt, f"Found '**' in {doc_path}")
            if doc_path.endswith("howto.md"):
                self.assertNotIn("`", doc_txt, f"Found backtick in {doc_path}")

        with open(os.path.join(repo_root, "docs", "readme.md"), "r", encoding="utf-8") as f:
            readme_txt = f.read()
        self.assertIn("## frequently asked question\n", readme_txt.lower())
        self.assertNotIn("frequently asked questions", readme_txt.lower())
        self.assertIn("https://imgs.xkcd.com/comics/sandwich.png", readme_txt)
        self.assertIn("https://xkcd.com/149/", readme_txt)
        # Strip markdown link/image URLs and ensure zero dashes/em-dashes in readme prose
        readme_prose = re.sub(r"\([^)]*\)", "", readme_txt)
        for dash_char in ("-", "–", "—"):
            self.assertNotIn(dash_char, readme_prose, f"Found dash {dash_char!r} in readme.md prose")

        for cmd in [
            'parse "c4q d4e e4e"',
            'grid --length-sec 120 --tempo 80 --meter 4/4 --top ABACABA --sub "A=aaba,B=aabc,C=aabc"',
            'subs "g b d f" --target c',
            'key "c d e f g a b"',
            'harmonize "c4q d4q e4q c4q"',
            'generate "ab c eb g | ab c d f" --form ABA --seed 1',
            'negative "c4 e4 g4 b4" --key "C major"',
            'modulate "C major" "g# minor" --all-24',
            'modulate "bb minor" "G major" --harmonic-minor',
        ]:
            code, stdout, stderr = execute_command(cmd, allow_files=False)
            self.assertEqual(code, 0, stderr)
            self.assertNotIn("**", stdout, f"Found '**' in CLI output for: {cmd}")
            self.assertNotIn("`", stdout, f"Found backtick in CLI output for: {cmd}")
            self.assertNotIn("silent", stdout.lower(), f"Found 'silent' in CLI output for: {cmd}")

    def test_no_forbidden_instrument_word_anywhere(self):
        """Enforce 'keyboard' terminology everywhere (zero occurrences of the forbidden p-word)."""
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        forbidden_word = "pi" + "ano"
        targets = [os.path.join(repo_root, "sandwich.py")]
        for folder in ("src", "docs"):
            for dirpath, _, filenames in os.walk(os.path.join(repo_root, folder)):
                for fn in filenames:
                    if fn.endswith((".py", ".md", ".toml", ".txt")):
                        targets.append(os.path.join(dirpath, fn))
        for fpath in targets:
            with open(fpath, "r", encoding="utf-8") as f:
                content = f.read().lower()
            self.assertNotIn(forbidden_word, content, f"Found forbidden term in {fpath}")


if __name__ == "__main__":
    unittest.main()
