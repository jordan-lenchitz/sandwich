import asyncio
import unittest
from core import (
    RHYTHMS,
    detect_key,
    format_duration,
    generate_voicing,
    harmonize,
    identify_chord,
    infer_root,
    name_pitch,
    negative_transform,
    negative_transform_midi,
    optimize_voice_leading,
    parse_key_string,
    parse_pitch_class,
    suggest_modulation,
)
from generator import RULES, generate_song
from melody_parser import load_melody, parse_lilypond, parse_musicxml, parse_text
from sandwich import execute_command
from section_grid import assign_bars, build_tree, parse_kv_csv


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

    def test_name_pitch(self):
        self.assertEqual(name_pitch(0), "c")
        self.assertEqual(name_pitch(1), "db")
        self.assertEqual(name_pitch(1, prefer_sharps=True), "c#")

    def test_format_duration(self):
        self.assertEqual(format_duration(60), "1:00")
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_duration(120.5), "2:00.50")

    def test_negative_transform_and_midi_reflection(self):
        self.assertEqual(negative_transform([0, 4, 7], 0), [7, 3, 0])
        self.assertEqual(negative_transform([7, 11, 2], 7), [2, 10, 7])

        # Ascending C major scale (C4..C5) must reflect to descending G natural minor (G4..G3)
        c_scale_midi = [60, 62, 64, 65, 67, 69, 71, 72]
        neg_midi = negative_transform_midi(c_scale_midi, key_root=0)
        self.assertEqual(neg_midi, [67, 65, 63, 62, 60, 58, 56, 55])

        code, stdout, _ = execute_command('negative "c4 e4 g4 b4" --key C')
        self.assertEqual(code, 0)
        self.assertIn("g4 eb4 c4 ab3 (abmaj7)", stdout)

    def test_generate_voicing_root_stacked_and_drops(self):
        pcs = {0, 4, 7}  # C major around middle C (C4 = 60)
        closed = generate_voicing(pcs, style="closed", base_octave=4)
        self.assertEqual(closed, [60, 64, 67])  # c4 e4 g4

        drop2 = generate_voicing(pcs, style="drop2", base_octave=4)
        self.assertEqual(drop2, [52, 60, 67])  # e3 c4 g4

        # Non-C root: F major {5, 9, 0} should be stacked from F (f3 a3 c4 = [53, 57, 60])
        f_closed = generate_voicing({0, 5, 9}, style="closed", base_octave=4)
        self.assertEqual(f_closed, [53, 57, 60])

        # 4-voice drop2 and drop3 on Abmaj7 {8, 0, 3, 7}
        ab_drop2 = generate_voicing({8, 0, 3, 7}, style="drop2", base_octave=4)
        self.assertEqual(ab_drop2, [51, 56, 60, 67])  # eb3 ab3 c4 g4
        ab_drop3 = generate_voicing({8, 0, 3, 7}, style="drop3", base_octave=4)
        self.assertTrue(all(51 <= p <= 75 for p in ab_drop3))
        self.assertEqual({p % 12 for p in ab_drop3}, {8, 0, 3, 7})

        # Every root (0..11) in closed, drop2, drop3 should stay within [51 (Eb3), 75 (Eb5)]
        for r in range(12):
            chord_pcs = {(r + iv) % 12 for iv in (0, 4, 7, 11)}
            for style in ("closed", "drop2", "drop3"):
                v = generate_voicing(chord_pcs, style=style)
                self.assertTrue(
                    all(51 <= p <= 75 for p in v),
                    f"Voicing out of [Eb3, Eb5] for root {r} ({style}): {v}",
                )

    def test_optimize_voice_leading_mixed_cardinality(self):
        prev = [48, 52, 55]  # C major triad
        next_voicing = optimize_voice_leading(prev, {7, 11, 2, 5})  # G7 (4 notes)
        self.assertEqual(len(next_voicing), 4)
        self.assertEqual({p % 12 for p in next_voicing}, {7, 11, 2, 5})

    def test_infer_root_and_identify_chord(self):
        info = identify_chord({8, 0, 3, 7})  # Abmaj7
        self.assertEqual(info["symbol"], "abmaj7")

        # Half-diminished 7th (Bm7b5) and diminished triad (Bdim)
        self.assertEqual(infer_root({11, 2, 5, 9}), 11)
        self.assertEqual(identify_chord({11, 2, 5, 9})["symbol"], "bm7b5")
        self.assertEqual(infer_root({11, 2, 5}), 11)
        self.assertEqual(identify_chord({11, 2, 5})["symbol"], "bdim")

    def test_suggest_modulation(self):
        k1 = {"root": 0, "scale": "major"}  # C major
        k2 = {"root": 7, "scale": "major"}  # G major
        results = suggest_modulation(k1, k2)
        pivots = [p["name"] for p in results["pivots"]]
        self.assertIn("c", pivots)
        self.assertIn("emin", pivots)
        self.assertIn("g", pivots)
        self.assertIn("amin", pivots)
        self.assertEqual(results["target_v7"]["name"], "d7")
        self.assertEqual(results["tritone_sub_v7"]["name"], "ab7")

    def test_suggest_modulation_minor_and_kapustin(self):
        # Lenchitz (2017) Example 1: C major -> A minor
        k1 = parse_key_string("C major")
        k2 = parse_key_string("A minor")
        rel = suggest_modulation(k1, k2)
        self.assertEqual(len(rel["pivots"]), 7)
        primary_preserved = sum(1 for ct in rel["common_tones"] if ct["preserved"])
        secondary_overlap = sum(1 for ct in rel["common_tones"] if ct["secondary_overlap"])
        self.assertEqual(primary_preserved, 4)
        self.assertEqual(secondary_overlap, 2)

        # Lenchitz (2017) Example 4: Kapustin Op. 82 No. 1 -> No. 2 (C major -> g# minor, PLP)
        k_gsharp = parse_key_string("g# minor")
        kap = suggest_modulation(k1, k_gsharp)
        self.assertEqual(len(kap["common_tones"]), 2)
        shifts = {ct["pitch"]: ct["shift"] for ct in kap["common_tones"]}
        self.assertEqual(shifts["E"], "T -> P")
        self.assertEqual(shifts["B"], "D -> T")
        self.assertEqual(kap["target_v7"]["name"], "d#7")
        self.assertIn("minimally smooth", kap["smoothness"])
        self.assertIn("PLP", kap["smoothness"])

        # Lenchitz (2017) Example 5: Kapustin Op. 82 No. 22 -> No. 23 (bb minor -> G major, PRP)
        k_bbm = parse_key_string("bb minor")
        k_gmaj = parse_key_string("G major")
        kap_prp = suggest_modulation(k_bbm, k_gmaj)
        self.assertEqual(len(kap_prp["common_tones"]), 2)
        self.assertIn("PRP", kap_prp["smoothness"])

    def test_harmonize_uses_functional_variety_and_minor_cadence(self):
        notes = parse_text("c4 d4 e4 f4 g4 a4 b4 c5")
        harm = harmonize(notes, voicing_style="smooth")
        romans = [h["roman"] for h in harm]
        self.assertEqual(romans[0], "I")
        self.assertEqual(romans[-1], "I")
        self.assertTrue(any(r in ("IV", "V", "vi") for r in romans))
        self.assertTrue(all("voicing_name" in h for h in harm))

        # Minor melody ending with ^7 -> ^1 should use major V at cadence
        minor_notes = parse_text("a4 b4 c5 d5 e5 f5 g#5 a5")
        minor_harm = harmonize(minor_notes)
        self.assertEqual(minor_harm[-2]["roman"], "V")
        self.assertEqual(minor_harm[-1]["roman"], "i")

    def test_detect_key_triad_ranking(self):
        res = detect_key([0, 4, 7])
        self.assertEqual(res[0]["name"], "c major")

    def test_rhythms(self):
        self.assertIn("bossa", RHYTHMS)
        self.assertEqual(RHYTHMS["four-on-the-floor"][0], (0, 1))

    def test_melody_parser_formats_and_edge_cases(self):
        # Text with eighth notes on flat pitch ('ebe'), rests, and dotted durations ('c4q.')
        notes = load_melody("c4q. ebe rq d4e e4e f4h")
        self.assertEqual(len(notes), 5)
        self.assertAlmostEqual(notes[0]["duration"], 1.5)
        self.assertEqual(notes[1]["pc"], 3)  # Eb
        self.assertAlmostEqual(notes[1]["duration"], 0.5)
        self.assertAlmostEqual(notes[2]["start"], 3.0)  # after 1.5 + 0.5 + 1.0 rest

        # LilyPond sticky durations, rests, and \relative octaves
        ly_notes = parse_lilypond(r"\relative c' { c4 d e r8 f8 g2. }")
        self.assertEqual(len(ly_notes), 5)
        self.assertAlmostEqual(ly_notes[1]["duration"], 1.0)  # sticky 4
        self.assertAlmostEqual(ly_notes[2]["duration"], 1.0)  # sticky 4
        self.assertAlmostEqual(ly_notes[3]["start"], 3.5)     # after r8 (0.5)
        self.assertAlmostEqual(ly_notes[4]["duration"], 3.0)  # dotted half 2.

        # Inline MusicXML with <chord/>
        xml_str = """<score-partwise><part><measure><attributes><divisions>1</divisions></attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration></note>
        <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration></note>
        <note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration></note>
        </measure></part></score-partwise>"""
        xml_notes = parse_musicxml(xml_str, is_inline=True)
        self.assertEqual(len(xml_notes), 3)
        self.assertAlmostEqual(xml_notes[0]["start"], 0.0)
        self.assertAlmostEqual(xml_notes[1]["start"], 0.0)  # chord shares start
        self.assertAlmostEqual(xml_notes[2]["start"], 2.0)

    def test_web_mode_disallows_local_file_access_and_hardens_inputs(self):
        code, _, _ = execute_command('parse "Dockerfile"', allow_files=False)
        self.assertEqual(code, 2)
        code2, _, stderr2 = execute_command('parse "song.mid"', allow_files=False)
        self.assertEqual(code2, 2)
        self.assertIn("disabled in web mode", stderr2)

        # Block XML DOCTYPE / ENTITY expansion bombs
        xxe_xml = '<!DOCTYPE lolz [<!ENTITY lol "lol">]><score-partwise></score-partwise>'
        with self.assertRaises(ValueError):
            parse_musicxml(xxe_xml, is_inline=True)

        # Block unbounded / special float / division-by-zero inputs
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

    def test_section_grid_readme_example(self):
        subs = parse_kv_csv("A=aaba,B=aabc,C=aabc")
        root = build_tree("ABACABA", subs)
        actual_bars, mismatch = assign_bars(root, total_bars=80, ostinato_bars=4)
        self.assertEqual(actual_bars, 80)
        self.assertEqual(mismatch, 0)

    def test_generator_rules_and_forms(self):
        vamp = [{0, 4, 7, 11}, {2, 5, 9, 0}, {7, 11, 2, 5}, {0, 4, 7, 11}]
        for name, rule_fn in RULES:
            out = rule_fn(vamp)
            self.assertEqual(len(out), len(vamp), f"Rule {name} changed vamp length")
            self.assertTrue(all(len(c) > 0 for c in out))

        # Reproducibility with seed without mutating global state
        song1 = generate_song(vamp, "ABCDEF", seed=7)
        song2 = generate_song(vamp, "ABCDEF", seed=7)
        self.assertEqual(song1, song2)
        self.assertEqual([s["section"] for s in song1], ["A", "B", "C", "D", "E", "F"])

    def test_cli_execute_command_and_web_app(self):
        for cmd in [
            'parse "c4 d4 e4 f4"',
            'grid --length-sec 240 --tempo 80 --meter 4/4 --top ABACABA --sub "A=aaba,B=aabc,C=aabc"',
            'subs "c e g bb"',
            'key "c d e f g a b"',
            'harmonize "c4 e4 g4 a4" --voicing drop2',
            'generate "ab c eb g | ab c d f" --form ABA --seed 1',
            'negative "c4 e4 g4" --key C',
            'modulate "C minor" "Eb major"',
        ]:
            code, stdout, stderr = execute_command(cmd)
            self.assertEqual(code, 0, f"Command failed: {cmd} -> {stderr}")
            self.assertTrue(len(stdout) > 0)

        from main import (
            CommandRequest,
            SECURITY_HEADERS,
            _render_page,
            get_index,
            healthz,
            render_markdown_to_html,
            run_command_api,
            run_command_form,
        )
        self.assertEqual(SECURITY_HEADERS["X-Frame-Options"], "DENY")
        self.assertEqual(SECURITY_HEADERS["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", SECURITY_HEADERS["Content-Security-Policy"])
        html_out = render_markdown_to_html("# Heading\n| A | B |\n|---|---|\n| 1 | 2 |")
        self.assertIn("<table", html_out)
        page = _render_page(command='key "c e g"', stdout="# Key\n", stderr="<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

        # Test async FastAPI handlers directly
        self.assertEqual(asyncio.run(healthz())["status"], "ok")
        idx_html = asyncio.run(get_index(cmd='key "c e g"'))
        self.assertIn("Key Detection Results", idx_html)
        form_html = asyncio.run(run_command_form(command='subs "c e g bb"'))
        self.assertIn("tritone substitution", form_html)
        api_resp = asyncio.run(run_command_api(CommandRequest(command='key "c d e f g a b"')))
        self.assertEqual(api_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
