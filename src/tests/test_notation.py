"""
test_notation.py - Unit, engraving geometry, security, and CLI/API tests for src/notation.py.
"""

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET

from core import analyze_negative_harmony, parse_key_string, voice_keyboard_bar
from melody_parser import parse_text
from notation import (
    _draw_chord_in_staff,
    _gould_stem_down,
    _step_to_y,
    format_chord_symbol_display,
    parse_spelled_note,
    render_generate_svg,
    render_negative_svg,
    render_subs_svg,
)
from sandwich import execute_command
from tritone_subs import analyze_tritone_subs


class TestNotation(unittest.TestCase):
    def _parse_svg(self, svg_str: str) -> ET.Element:
        root = ET.fromstring(svg_str)
        self.assertTrue(root.tag.endswith("svg"))
        return root

    def test_diatonic_staff_positions_and_enharmonic_distinction(self):
        # C4 = 28; F#4 sits on F4 (31) with '#', Gb4 sits on G4 (32) with 'b'
        self.assertEqual(parse_spelled_note("c4"), ("c", "", 4, 28))
        self.assertEqual(parse_spelled_note("f#4"), ("f", "#", 4, 31))
        self.assertEqual(parse_spelled_note("gb4"), ("g", "b", 4, 32))
        self.assertEqual(parse_spelled_note("cb4"), ("c", "b", 4, 28))
        self.assertEqual(parse_spelled_note("b#3"), ("b", "#", 3, 27))
        self.assertEqual(parse_spelled_note("fx4"), ("f", "x", 4, 31))
        self.assertEqual(parse_spelled_note("f##4"), ("f", "x", 4, 31))
        self.assertEqual(parse_spelled_note("bbb3"), ("b", "bb", 3, 27))
        self.assertEqual(parse_spelled_note("c-1"), ("c", "", -1, -7))

        # F#4 and Gb4 MUST render at distinct vertical coordinates on treble staff
        y_fs4 = _step_to_y(parse_spelled_note("f#4")[3], 100.0, "treble")
        y_gb4 = _step_to_y(parse_spelled_note("gb4")[3], 100.0, "treble")
        self.assertGreater(y_fs4, y_gb4)  # F4 is lower on the staff (larger y) than G4

    def test_chord_symbol_display_capitalization(self):
        self.assertEqual(format_chord_symbol_display("abmaj7"), "Abmaj7")
        self.assertEqual(format_chord_symbol_display("dm7b5"), "Dm7b5")
        self.assertEqual(format_chord_symbol_display("bmaj7/c"), "Bmaj7/C")
        self.assertEqual(format_chord_symbol_display("c#m7/eb"), "C#m7/Eb")
        self.assertEqual(format_chord_symbol_display("n.c."), "N.C.")

    def test_seconds_alternation_accidental_stacking_and_ledger_lines(self):
        # 3-note cluster C4-D4-E4: middle note (D4) shifts right, C4 and E4 stay on base x;
        # C4 draws a ledger line below treble staff
        cluster = [
            {"token": "c4", "step": 28, "acc": "", "midi": 60, "pc": 0},
            {"token": "d4", "step": 29, "acc": "", "midi": 62, "pc": 2},
            {"token": "e4", "step": 30, "acc": "", "midi": 64, "pc": 4},
        ]
        elems = _draw_chord_in_staff(cluster, 150.0, 100.0, "treble")
        joined = "\n".join(elems)
        self.assertIn('class="ledger"', joined)
        self.assertIn('fill-rule="evenodd"', joined)
        # Ensure hollow noteheads never hardcode white fill (which breaks dark mode)
        self.assertNotIn('fill="white"', joined)
        self.assertNotIn('fill="#fff"', joined)

        # Multiple close accidentals (Db7 = db4, f4, ab4, cb5) pack into multiple X columns
        db7 = [
            {"token": "db4", "step": 29, "acc": "b", "midi": 61, "pc": 1},
            {"token": "f4", "step": 31, "acc": "", "midi": 65, "pc": 5},
            {"token": "ab4", "step": 33, "acc": "b", "midi": 68, "pc": 8},
            {"token": "cb5", "step": 35, "acc": "b", "midi": 71, "pc": 11},
        ]
        acc_elems = _draw_chord_in_staff(db7, 150.0, 100.0, "treble")
        flat_xs = set()
        for el in acc_elems:
            if 'class="acc-flat"' in el:
                # Extract first M x coordinate from stem path
                m_idx = el.index('d="M ')
                x_val = el[m_idx + 5:].split()[0]
                flat_xs.add(x_val)
        self.assertGreaterEqual(len(flat_xs), 2, "Close accidentals must stagger into distinct columns")

    def test_render_generate_subs_and_negative_svg_validity(self):
        # 1. Generate SVG (including >4 bars wrapping, slash chord pedal, and omitted voicing)
        sections = [
            {
                "section": "A",
                "rules": ["Original Vamp"],
                "bars": [
                    {"bar": 1, "root": 8, "bass": 8, "bass_name": "ab", "symbol": "abmaj7", "spelling": "ab c eb g", "pcs": [0, 3, 7, 8], "lh_voicing": [44], "rh_voicing": [63, 67, 72]},
                    {"bar": 2, "root": 2, "bass": 2, "bass_name": "d", "symbol": "dm7b5", "spelling": "d f ab c", "pcs": [0, 2, 5, 8], "lh_voicing": [50], "rh_voicing": [65, 68, 72]},
                    {"bar": 3, "root": 8, "bass": 8, "bass_name": "ab", "symbol": "abmaj7", "spelling": "ab c eb g", "pcs": [0, 3, 7, 8], "lh_voicing": None, "rh_voicing": None},
                    {"bar": 4, "root": 1, "bass": 1, "bass_name": "db", "symbol": "dbmaj7", "spelling": "db f ab c", "pcs": [0, 1, 5, 8], "lh_voicing": [49], "rh_voicing": [65, 68, 72]},
                    {"bar": 5, "root": 11, "bass": 0, "bass_name": "c", "symbol": "bmaj7/c", "spelling": "b d# f# a#", "pcs": [3, 6, 10, 11], "lh_voicing": [48], "rh_voicing": [63, 66, 70, 71]},
                ],
            }
        ]
        gen_inline = render_generate_svg(sections, form="A", standalone=False)
        self._parse_svg(gen_inline)
        self.assertIn("generated song: A", gen_inline)
        self.assertIn("section A (original vamp)", gen_inline)
        self.assertIn("Abmaj7", gen_inline)
        self.assertIn("Dm7b5", gen_inline)
        self.assertIn("Bmaj7/C", gen_inline)
        self.assertNotIn('fill="#ffffff"', gen_inline)

        gen_standalone = render_generate_svg(sections, form="A", standalone=True)
        self._parse_svg(gen_standalone)
        self.assertIn('fill="#ffffff"', gen_standalone)
        self.assertIn("color:#000000", gen_standalone)

        # 2. Subs SVG with highlighted 3rd/7th guide tones + final resolution target bar
        subs_analysis = analyze_tritone_subs({7, 11, 2, 5}, target_root=0, target_name="c", top_n=5)
        subs_svg = render_subs_svg(subs_analysis, standalone=True)
        self._parse_svg(subs_svg)
        self.assertIn("tritone substitutions for G7", subs_svg)
        self.assertIn("G7", subs_svg)
        self.assertIn("Db7", subs_svg)
        self.assertIn("→ C", subs_svg)
        self.assertIn(">target<", subs_svg)
        self.assertIn("notehead-filled", subs_svg)
        self.assertIn("filled noteheads mark preserved 3rd/7th guide tones", subs_svg)

        # 3. Negative SVG: chord mode, melody/scale mode, and octave-less input
        neg_chord = analyze_negative_harmony(parse_text("g4 b4 d5 f5"), parse_key_string("C major"))
        neg_chord_svg = render_negative_svg(neg_chord, standalone=False)
        self._parse_svg(neg_chord_svg)
        self.assertIn("original (G7)", neg_chord_svg)
        self.assertIn("negative (Dm7b5)", neg_chord_svg)

        neg_scale = analyze_negative_harmony(parse_text("c4 d4 e4 f4 g4 a4 b4 c5"), parse_key_string("C major"))
        neg_scale_svg = render_negative_svg(neg_scale, standalone=False)
        self._parse_svg(neg_scale_svg)
        self.assertIn("notehead-filled", neg_scale_svg)

        neg_no_oct = analyze_negative_harmony(parse_text("g b d f"), parse_key_string("C major"))
        neg_no_oct_svg = render_negative_svg(neg_no_oct, standalone=True)
        self._parse_svg(neg_no_oct_svg)

    def test_gould_half_note_stems_and_split_bar_engraving(self):
        # Treble chord mostly above middle line B4 (step 34) -> stem DOWN
        high_treble = [
            {"token": "a4", "step": 33, "acc": "", "midi": 69, "pc": 9},
            {"token": "c5", "step": 35, "acc": "", "midi": 72, "pc": 0},
            {"token": "e5", "step": 37, "acc": "", "midi": 76, "pc": 4},
        ]
        self.assertTrue(_gould_stem_down(high_treble, "treble"))

        # Treble chord mostly below middle line B4 (step 34) -> stem UP
        low_treble = [
            {"token": "e4", "step": 30, "acc": "", "midi": 64, "pc": 4},
            {"token": "g4", "step": 32, "acc": "", "midi": 67, "pc": 7},
            {"token": "b4", "step": 34, "acc": "", "midi": 71, "pc": 11},
        ]
        self.assertFalse(_gould_stem_down(low_treble, "treble"))

        # Bass note below D3 (step 22) -> stem UP; above D3 -> stem DOWN
        self.assertFalse(_gould_stem_down([{"token": "ab2", "step": 19, "acc": "b", "midi": 44, "pc": 8}], "bass"))
        self.assertTrue(_gould_stem_down([{"token": "eb3", "step": 23, "acc": "b", "midi": 51, "pc": 3}], "bass"))

        # Half-note chord renders slanted hollow half-notehead + stem; whole note renders whole-notehead without stem
        half_elems = "\n".join(_draw_chord_in_staff(high_treble, 150.0, 100.0, "treble", duration=2))
        self.assertIn('class="notehead-half"', half_elems)
        self.assertIn('class="stem"', half_elems)
        self.assertIn('fill-rule="evenodd"', half_elems)

        whole_elems = "\n".join(_draw_chord_in_staff(high_treble, 150.0, 100.0, "treble", duration=4))
        self.assertIn('class="notehead-whole"', whole_elems)
        self.assertNotIn('class="stem"', whole_elems)

        # Split bar (2 chords) in render_generate_svg produces valid XML with both whole and half noteheads
        sections = [
            {
                "section": "B",
                "rules": ["Tritone-Sub Chain", "Tritone Turnaround"],
                "bars": [
                    {
                        "bar": 1,
                        "chords": [
                            {"beat": 1, "duration": 4, "root": 0, "bass": 0, "bass_name": "c", "symbol": "cm9", "spelling": "c eb g bb d", "pcs": [0, 2, 3, 7, 10], "lh_voicing": [48], "rh_voicing": [62, 63, 67, 70]},
                        ],
                    },
                    {
                        "bar": 2,
                        "chords": [
                            {"beat": 1, "duration": 2, "root": 10, "bass": 10, "bass_name": "bb", "symbol": "bbm9", "spelling": "bb db f ab c", "pcs": [0, 1, 5, 8, 10], "lh_voicing": [46], "rh_voicing": [61, 65, 68, 72]},
                            {"beat": 3, "duration": 2, "root": 9, "bass": 9, "bass_name": "a", "symbol": "a7#11", "spelling": "a c# e g d#", "pcs": [1, 3, 4, 7, 9], "lh_voicing": [45], "rh_voicing": [61, 63, 64, 67]},
                        ],
                    },
                ],
            }
        ]
        svg_str = render_generate_svg(sections, form="B", standalone=False)
        self._parse_svg(svg_str)
        self.assertIn("notehead-whole", svg_str)
        self.assertIn("notehead-half", svg_str)
        self.assertIn('class="stem"', svg_str)
        self.assertIn("Bbm9", svg_str)
        self.assertIn("A7#11", svg_str)

    def test_heavy_accidental_split_bar_b13_never_crosses_barline(self):
        # Regression: c e g b | a c e g | d f a c | g b d f seed 213189 produces B13 | F7#11
        # with 4 stacked sharps on Beat 1; verify every sharp stays strictly inside its barline!
        from core import parse_vamp
        from generator import build_generated_song

        vamp = parse_vamp("c e g b | a c e g | d f a c | g b d f")
        built = build_generated_song(vamp, "ABACA", voicing_style="smooth", seed=213189)
        svg_str = render_generate_svg(built["sections"], form="ABACA", standalone=False)
        root = self._parse_svg(svg_str)

        # Extract barline X coordinates (vertical lines spanning grand staff, height >= 100 px)
        ns = "{http://www.w3.org/2000/svg}"
        barline_xs: set[float] = set()
        for el in root.iter():
            tag = el.tag.replace(ns, "")
            if tag == "line" and el.attrib.get("class") not in ("staff-line", "ledger", "stem"):
                x1 = float(el.attrib["x1"])
                x2 = float(el.attrib["x2"])
                y1 = float(el.attrib["y1"])
                y2 = float(el.attrib["y2"])
                if abs(x1 - x2) < 0.01 and abs(y2 - y1) >= 100.0:
                    barline_xs.add(round(x1, 1))
        self.assertTrue(len(barline_xs) >= 4)

        # No sharp vertical line may land within 2.5 px of any barline!
        for g in root.iter():
            if g.attrib.get("class") == "acc-sharp":
                for ln in g:
                    for attr in ("x1", "x2"):
                        ax = float(ln.attrib[attr])
                        for bx in barline_xs:
                            self.assertGreater(
                                abs(ax - bx),
                                2.5,
                                f"Accidental sharp at x={ax} overlapped barline at x={bx}",
                            )

    def test_keyboard_voicing_no_doublings_on_4plus_triad_root_doubling_and_no_leaps(self):
        # 1. 4+ note chord (Abmaj7): strictly 0 doublings across LH + RH
        lh, rh = voice_keyboard_bar({8, 0, 3, 7}, root=8, bass_pc=8, style="smooth")
        all_notes = lh + rh
        self.assertEqual(len(all_notes), 4)
        self.assertEqual({m % 12 for m in all_notes}, {8, 0, 3, 7})
        self.assertNotIn(8, {m % 12 for m in rh})
        self.assertLessEqual(rh[-1] - rh[0], 12)

        # 2. Triad (C major): doubles the root (LH C3 + RH 3-note triad)
        lh_t, rh_t = voice_keyboard_bar({0, 4, 7}, root=0, bass_pc=0, style="smooth")
        self.assertEqual([m % 12 for m in lh_t], [0])
        self.assertEqual(len(rh_t), 3)
        self.assertEqual({m % 12 for m in rh_t}, {0, 4, 7})
        self.assertLessEqual(rh_t[-1] - rh_t[0], 12)

        # 3. Default generate progression across multiple seeds & styles (including split bars!):
        #    - 0 doublings on every 4+ note chord (including slash chords & both halves of split bars)
        #    - root doubling on triads
        #    - RH span <= 14 everywhere (rarely > 12)
        #    - smooth voice leading has zero octave cliffs
        from fastapi.testclient import TestClient

        from main import app

        client = TestClient(app)
        for seed in (1, 2, 7, 13, 42):
            for style in ("smooth", "closed", "drop2", "drop3"):
                resp = client.post(
                    "/api/generate",
                    json={
                        "vamp": "ab c eb g | ab c d f | ab c eb g | ab c db f",
                        "form": "ABACA",
                        "voicing": style,
                        "seed": seed,
                        "include_svg": True,
                    },
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self._parse_svg(data["svg"])
                prev_avg = None
                for sec in data["sections"]:
                    for b in sec["bars"]:
                        for ch in b["chords"]:
                            b_lh = ch["lh_voicing"]
                            b_rh = ch["rh_voicing"]
                            combined = b_lh + b_rh
                            uniq = set(ch["pcs"]) | {ch["bass"]}
                            if len(uniq) >= 4:
                                self.assertEqual(
                                    len(combined),
                                    len({m % 12 for m in combined}),
                                    f"Doubling on 4+ chord {ch['symbol']} (seed={seed}, style={style}): {ch['voicing_name']}",
                                )
                            elif len(uniq) == 3:
                                self.assertEqual(len(combined), 4)
                            if len(b_rh) >= 2:
                                self.assertLessEqual(
                                    b_rh[-1] - b_rh[0],
                                    14,
                                    f"RH span > 14 on {ch['symbol']} ({style}): {b_rh}",
                                )
                            if style == "smooth" and b_rh:
                                avg = sum(b_rh) / len(b_rh)
                                if prev_avg is not None:
                                    self.assertLessEqual(
                                        abs(avg - prev_avg),
                                        5.5,
                                        f"Uncomfortable RH leap ({abs(avg - prev_avg):.1f} st) on seed={seed} {ch['symbol']}",
                                    )
                                prev_avg = avg

    def test_svg_xss_escaping(self):
        # Malicious label text must always be XML-escaped in <text> elements
        subs_analysis = analyze_tritone_subs({7, 11, 2, 5}, orig_label='<script>alert("x")</script>', target_root=0, top_n=2)
        subs_analysis["original"]["symbol"] = '<script>alert("x")</script>'
        svg_str = render_subs_svg(subs_analysis, standalone=False)
        self._parse_svg(svg_str)
        self.assertNotIn("<script>", svg_str)
        self.assertIn("&lt;script&gt;", svg_str)

    def test_cli_svg_export_and_web_mode_file_write_block(self):
        # Stdout export (--svg -) works in both CLI and web mode
        for cmd in [
            'generate "ab c eb g | ab c d f | ab c eb g | ab c db f" --form AB --voicing smooth --seed 7 --svg -',
            'subs "g b d f" --target c --top 4 --svg -',
            'negative "cb4 eb4 gb4" --key "Cb major" --svg -',
        ]:
            code, stdout, stderr = execute_command(cmd, allow_files=False)
            self.assertEqual(code, 0, f"Failed: {cmd} -> {stderr}")
            self._parse_svg(stdout)

        # File export (--svg path.svg) works in CLI mode (allow_files=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "song.svg")
            code, stdout, stderr = execute_command(
                f'generate "ab c eb g | ab c d f" --form AB --seed 1 --svg "{out_path}"',
                allow_files=True,
            )
            self.assertEqual(code, 0, stderr)
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, "r", encoding="utf-8") as f:
                self._parse_svg(f.read())

            # Web mode (allow_files=False) MUST block writing SVG files to disk!
            blocked_path = os.path.join(tmpdir, "blocked.svg")
            for blocked_cmd in [
                f'generate "c e g" --svg "{blocked_path}"',
                f'subs "g b d f" --svg "{blocked_path}"',
                f'negative "c4 e4 g4" --key C --svg "{blocked_path}"',
            ]:
                b_code, _, b_err = execute_command(blocked_cmd, allow_files=False)
                self.assertEqual(b_code, 2, f"Expected web-mode file write block for: {blocked_cmd}")
                self.assertIn("disabled in web mode", b_err)
                self.assertFalse(os.path.exists(blocked_path))


if __name__ == "__main__":
    unittest.main()
