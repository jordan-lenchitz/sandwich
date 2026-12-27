import asyncio
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

from fastapi.testclient import TestClient

from core import (
    KAPUSTIN_OP82_KEYS,
    KAPUSTIN_OP82_PICARDY_INDICES,
    SHOSTAKOVICH_OP87_KEYS,
    analyze_key_sequence,
    apply_plr,
    classify_plr_transformation,
    detect_key,
    format_duration,
    generate_voicing,
    get_spelled_pitch,
    harmonize,
    identify_chord,
    infer_root,
    key_signature_delta,
    name_pitch,
    negative_transform,
    negative_transform_midi,
    optimize_voice_leading,
    parse_key_string,
    parse_pitch_class,
    rank_all_modulations,
    suggest_modulation,
)
from generator import (
    RULES,
    generate_song,
    rule_harmonic_extensions,
    rule_kapustin_shift,
    rule_modal_mixture,
    rule_relative_key,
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

    def test_lenchitz_2017_paper_examples_and_cycles(self):
        # Example 1: Shostakovich C major -> a minor (7 common tones, modal relabeling)
        k_c = parse_key_string("C major")
        k_am = parse_key_string("a minor")
        ex1 = suggest_modulation(k_c, k_am)
        self.assertEqual(len(ex1["pivots"]), 7)
        self.assertEqual(ex1["common_tone_count"], 7)
        self.assertEqual(ex1["primary_preserved"], 4)
        self.assertEqual(ex1["secondary_overlap"], 2)
        self.assertEqual(ex1["plr"]["word"], "R")

        # Example 4: Kapustin Op. 82 No. 1 -> No. 2 (C major -> g# minor, PLP)
        k_gsm = parse_key_string("g# minor")
        ex4 = suggest_modulation(k_c, k_gsm)
        self.assertEqual(ex4["common_tone_count"], 2)
        shifts4 = {ct["pitch"]: ct["shift"] for ct in ex4["common_tones"]}
        self.assertEqual(shifts4["E"], "T -> P")
        self.assertEqual(shifts4["B"], "D -> T")
        self.assertEqual(ex4["target_v7"]["name"], "d#7")
        self.assertEqual(ex4["plr"]["word"], "PLP")
        self.assertIn("minimally smooth", ex4["smoothness"])

        # Exhaustive 24-key comparison (p. 6 fn.): exactly 6 keys have 2 common tones
        all24 = rank_all_modulations(k_c)
        self.assertEqual(len(all24), 24)
        two_ct = [r for r in all24 if r["common_tones"] == 2]
        self.assertEqual(len(two_ct), 6)

        # Example 5: Kapustin Op. 82 No. 22 -> No. 23 (bb minor -> G major, PRP)
        k_bbm = parse_key_string("bb minor")
        k_gmaj = parse_key_string("G major")
        ex5 = suggest_modulation(k_bbm, k_gmaj, include_harmonic_minor=True)
        self.assertEqual(ex5["common_tone_count"], 2)
        self.assertEqual(ex5["plr"]["word"], "PRP")
        # Dual enharmonic spelling Gb -> F#
        pitches5 = {ct["pitch"] for ct in ex5["common_tones"]}
        self.assertIn("Gb -> F#", pitches5)
        self.assertIn("C", pitches5)
        # Enharmonic vii°7 pivot A-C-Eb-Gb == F#-A-C-Eb
        self.assertIsNotNone(ex5["dim7_pivot"])
        self.assertEqual(ex5["dim7_pivot"]["pcs"], {9, 0, 3, 6})
        # Shared tritone axis
        self.assertEqual(len(ex5["shared_tritones"]), 1)

        # Example 6: Kapustin Op. 82 No. 16 -> No. 17 (g minor w/ Picardy third -> E major)
        k_gm = parse_key_string("g minor")
        k_emaj = parse_key_string("E major")
        ex6 = suggest_modulation(k_gm, k_emaj, picardy_third=True, include_harmonic_minor=True)
        extra_pitches = {x["pitch"] for x in ex6["extra_common_tones"]}
        self.assertIn("B", extra_pitches)   # Picardy third
        self.assertIn("F#", extra_pitches)  # Harmonic minor leading tone

        # Full Kapustin Op. 82 24-key cycle & all 6 four-piece groups (pp. 12-13)
        kap_cycle = analyze_key_sequence(
            list(KAPUSTIN_OP82_KEYS),
            picardy_indices=set(KAPUSTIN_OP82_PICARDY_INDICES),
            group_size=4,
        )
        self.assertEqual(kap_cycle["transition_count"], 23)
        self.assertEqual(kap_cycle["plr_counts"], {"PLP": 12, "PRP": 11})
        self.assertEqual(len(kap_cycle["groups"]), 6)
        # Every 4-piece group shares one pitch tracing ^3 -> ^6 -> ^7 -> ^3 = T -> P -> D -> T
        expected_pcs = [4, 2, 0, 10, 8, 6]  # E, D, C, Bb, G#/Ab, F#/Gb
        for grp, exp_pc in zip(kap_cycle["groups"], expected_pcs, strict=True):
            self.assertEqual(len(grp["shared_trajectories"]), 1)
            traj = grp["shared_trajectories"][0]
            self.assertEqual(traj["pc"], exp_pc)
            self.assertEqual(traj["degrees"], [3, 6, 7, 3])
            self.assertEqual(traj["function_path"], "T -> P -> D -> T")

        # Shostakovich Op. 87 comparison: strictly much smoother than Kapustin
        shost_cycle = analyze_key_sequence(list(SHOSTAKOVICH_OP87_KEYS), group_size=4)
        self.assertGreater(shost_cycle["avg_common_tones"], 6.0)
        self.assertLess(kap_cycle["avg_common_tones"], 2.1)
        self.assertGreater(shost_cycle["avg_smoothness"], kap_cycle["avg_smoothness"] * 2)

    def test_detect_key_krumhansl_robustness(self):
        # Basic triad
        self.assertEqual(detect_key([0, 4, 7])[0]["name"], "c major")

        # Chromatic passing tone F# in a heavily C-major melody MUST stay in C major (not G major!)
        mel = [0, 4, 7, 0, 4, 7, 0, 2, 4, 5, 6, 7, 4, 2, 0]
        top = detect_key(mel)[0]
        self.assertEqual((top["root"], top["scale"]), (0, "major"))

        # Leading-tone G# -> A cadence resolves to A minor
        a_min_mel = [9, 11, 0, 2, 4, 5, 8, 9]
        top_min = detect_key(a_min_mel)[0]
        self.assertEqual(top_min["root"], 9)
        self.assertIn("minor", top_min["scale"])

    def test_harmonize_viterbi_arpeggio_and_chromatic(self):
        # Diatonic scale with smooth voicing
        notes = parse_text("c4 d4 e4 f4 g4 a4 b4 c5")
        harm = harmonize(notes, voicing_style="smooth")
        romans = [h["roman"] for h in harm]
        self.assertEqual(romans[0], "I")
        self.assertEqual(romans[-1], "I")
        self.assertTrue(any(r in ("IV", "V", "vi") for r in romans))
        self.assertTrue(all("voicing_name" in h for h in harm))

        # Sub-beat C major arpeggio should hold I instead of thrashing chords every eighth note
        arp = parse_text("c4e e4e g4e c5e")
        arp_harm = harmonize(arp, harmonic_rhythm="auto")
        self.assertEqual(arp_harm[0]["roman"], "I")
        self.assertEqual(arp_harm[1]["roman"], "I")

        # Chromatic F# resolving to G in C major invokes V7/V (D7)
        chrom = parse_text("c4q e4q f#4q g4h")
        chrom_harm = harmonize(chrom, key="C major")
        self.assertEqual(chrom_harm[2]["roman"], "V7/V")
        self.assertEqual(chrom_harm[3]["roman"], "V")

        # Minor melody ending ^7 -> ^1 uses major V -> i
        minor_notes = parse_text("a4 b4 c5 d5 e5 f5 g#5 a5")
        minor_harm = harmonize(minor_notes)
        self.assertEqual(minor_harm[-2]["roman"], "V")
        self.assertEqual(minor_harm[-1]["roman"], "i")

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

        # Kapustin shift moves C major vamp into g# minor tonic
        kap = rule_kapustin_shift(c_vamp)
        self.assertEqual(infer_root(kap[0]), 8)  # G# / Ab

        # Reproducibility with seed & all rules preserve length
        vamp4 = [{0, 4, 7, 11}, {2, 5, 9, 0}, {7, 11, 2, 5}, {0, 4, 7, 11}]
        for name, rule_fn in RULES:
            out = rule_fn(vamp4)
            self.assertEqual(len(out), len(vamp4), f"Rule {name} changed vamp length")
            self.assertTrue(all(len(c) > 0 for c in out))

        song1 = generate_song(vamp4, "ABCDEF", seed=7)
        song2 = generate_song(vamp4, "ABCDEF", seed=7)
        self.assertEqual(song1, song2)

    def test_melody_parser_formats_lilypond_mxl_and_barlines(self):
        # Text with barlines, double dots, rests, flat eighth notes
        notes = load_melody("c4q.. | ebe rq | d4e e4e f4h")
        self.assertEqual(len(notes), 5)
        self.assertAlmostEqual(notes[0]["duration"], 1.75)
        self.assertEqual(notes[1]["pc"], 3)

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
            'harmonize "c4 e4 g4 a4" --voicing drop2',
            'generate "ab c eb g | ab c d f" --form ABA --seed 1',
            'negative "c4 e4 g4" --key "C major"',
            'modulate "C minor" "Eb major" --all-24',
            'cycle --preset kapustin',
            'cycle --preset shostakovich --json',
        ]:
            code, stdout, stderr = execute_command(cmd)
            self.assertEqual(code, 0, f"Command failed: {cmd} -> {stderr}")
            self.assertTrue(len(stdout) > 0)

        # Security / invalid input checks
        code, _, _ = execute_command('parse "Dockerfile"', allow_files=False)
        self.assertEqual(code, 2)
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

    def test_web_app_endpoints_and_standalone_cli_zip(self):
        client = TestClient(app)

        # Health & security headers
        r = client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])

        # HTML page & XSS escaping
        page = _render_page(command='key "c e g"', stdout="# Key\n", stderr="<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        html_out = render_markdown_to_html("# Heading\n| A | B |\n|---|---|\n| 1 | 2 |")
        self.assertIn("<table", html_out)

        # All structured JSON endpoints
        self.assertEqual(
            client.post("/api/modulate", json={"from_key": "C major", "to_key": "g# minor", "all_24": True}).status_code,
            200,
        )
        self.assertEqual(client.post("/api/cycle", json={"preset": "kapustin", "group_size": 4}).status_code, 200)
        self.assertEqual(client.post("/api/subs", json={"pitches": "g b d f", "target": "c"}).status_code, 200)
        self.assertEqual(client.post("/api/harmonize", json={"input": "c4q d4q e4q c4q", "voicing": "smooth"}).status_code, 200)
        self.assertEqual(client.post("/api/negative", json={"input": "c4 e4 g4 b4", "key": "C major"}).status_code, 200)
        self.assertEqual(
            client.post("/api/grid", json={"length_sec": 240, "tempo": 80, "meter": "4/4", "top": "ABACA", "sub": "A=aaba,B=aabc,C=aabc"}).status_code,
            200,
        )
        self.assertEqual(client.post("/api/generate", json={"vamp": "c e g | f a c", "form": "ABA", "seed": 1}).status_code, 200)
        self.assertEqual(client.post("/api/parse", json={"input": "c4q d4e e4e", "format": "text"}).status_code, 200)
        self.assertEqual(client.post("/api/key", json={"pitches": "c d e f g a b"}).status_code, 200)
        self.assertEqual(client.post("/api/run", json={"command": 'key "c e g"'}).status_code, 200)

        # Async handlers directly
        self.assertEqual(asyncio.run(healthz())["status"], "ok")
        self.assertIn("Key Detection Results", asyncio.run(get_index(cmd='key "c e g"')))
        self.assertIn("tritone substitution", asyncio.run(run_command_form(command='subs "c e g bb"')))
        self.assertEqual(asyncio.run(run_command_api(CommandRequest(command='key "c d e f g a b"'))).status_code, 200)

        # Standalone zero-dependency CLI ZIP bundle: unzip and run in a fresh subprocess!
        z_resp = client.get("/download/sandwich-cli.zip")
        self.assertEqual(z_resp.status_code, 200)
        self.assertEqual(z_resp.headers["content-type"], "application/zip")
        with tempfile.TemporaryDirectory() as tmpdir:
            with zipfile.ZipFile(io.BytesIO(z_resp.content)) as zf:
                names = set(zf.namelist())
                self.assertIn("sandwich/docs/howto.md", names)
                self.assertIn("sandwich/readme.md", names)
                zf.extractall(tmpdir)
            # Also verify docs/howto.md is exposed in the terminal page and /api/howto
            idx_resp = client.get("/")
            self.assertEqual(idx_resp.status_code, 200)
            self.assertIn("docs/howto.md", idx_resp.text)
            self.assertIn("$ sandwich.py", idx_resp.text)
            howto_resp = client.get("/api/howto")
            self.assertEqual(howto_resp.status_code, 200)
            self.assertIn("sandwich howto", howto_resp.json()["howto"])
            launcher = os.path.join(tmpdir, "sandwich", "sandwich.py")
            self.assertTrue(os.path.isfile(launcher))
            proc = subprocess.run(
                [sys.executable, launcher, "modulate", "C major", "g# minor", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed_json = json.loads(proc.stdout)
            self.assertEqual(parsed_json["plr"]["word"], "PLP")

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
            os.path.join(repo_root, "readme.md"),
            os.path.join(repo_root, "docs", "howto.md"),
            os.path.join(repo_root, "pyproject.toml"),
            os.path.join(repo_root, "sandwich.py"),
            os.path.join(repo_root, "src", "core.py"),
            os.path.join(repo_root, "src", "main.py"),
            os.path.join(repo_root, "src", "web_ui.py"),
            os.path.join(repo_root, "src", "sandwich.py"),
        ]
        for path in no_silent_paths:
            with open(path, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertNotIn("silent", txt.lower(), f"Found forbidden word 'silent' in {path}")

        for doc_path in (
            os.path.join(repo_root, "readme.md"),
            os.path.join(repo_root, "docs", "howto.md"),
        ):
            with open(doc_path, "r", encoding="utf-8") as f:
                doc_txt = f.read()
            self.assertNotIn("**", doc_txt, f"Found '**' in {doc_path}")
            if doc_path.endswith("howto.md"):
                self.assertNotIn("`", doc_txt, f"Found backtick in {doc_path}")

        for cmd in [
            'parse "c4q d4e e4e"',
            'grid --length-sec 120 --tempo 80 --meter 4/4 --top ABACABA --sub "A=aaba,B=aabc,C=aabc"',
            'subs "g b d f" --target c',
            'key "c d e f g a b"',
            'harmonize "c4q d4q e4q c4q" --voicing smooth',
            'generate "ab c eb g | ab c d f" --form ABA --seed 1',
            'negative "c4 e4 g4 b4" --key "C major"',
            'modulate "C major" "g# minor" --all-24',
            'modulate "bb minor" "G major" --harmonic-minor',
            'cycle --preset kapustin',
        ]:
            code, stdout, stderr = execute_command(cmd, allow_files=False)
            self.assertEqual(code, 0, stderr)
            self.assertNotIn("**", stdout, f"Found '**' in CLI output for: {cmd}")
            self.assertNotIn("`", stdout, f"Found backtick in CLI output for: {cmd}")
            self.assertNotIn("silent", stdout.lower(), f"Found 'silent' in CLI output for: {cmd}")


if __name__ == "__main__":
    unittest.main()
