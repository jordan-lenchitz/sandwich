import unittest

from sandwich import execute_command
from tritone_subs import analyze_tritone_subs, generate_candidates, infer_root, rank_candidates


class TestTritoneSubs(unittest.TestCase):
    def test_infer_root_dominant7(self):
        pcs = {0, 4, 7, 10}  # C7
        self.assertEqual(infer_root(pcs), 0)

    def test_infer_root_min7(self):
        pcs = {9, 0, 4, 7}  # Am7
        self.assertEqual(infer_root(pcs), 9)

    def test_generate_candidates_c7_guide_tone_swap(self):
        pcs = {0, 4, 7, 10}  # C7 -> Gb7
        cands = generate_candidates(pcs, "C7")
        ranked = rank_candidates(cands)
        self.assertEqual(ranked[0]["label"], "gb7")
        self.assertTrue(ranked[0]["guide_tone_swap"])

    def test_target_resolution_and_ii_v_pair(self):
        # G7 resolving to C: Db7 should be #1 with guide-tone swap & related ii-V pair
        res = analyze_tritone_subs({7, 11, 2, 5}, target_root=0, top_n=10)
        self.assertEqual(res["candidates"][0]["label"], "db7")
        self.assertTrue(res["candidates"][0]["guide_tone_swap"])
        self.assertEqual(res["candidates"][0]["target_pull"], 2)
        self.assertIsNotNone(res["ii_v_pair"])
        self.assertIn("abm7 -> db7 -> c", res["ii_v_pair"]["tritone_ii_v"])
        # No same-root (G-rooted) chords like gaug7 or g7#11 may ever appear as subs for G7
        for cand in res["candidates"]:
            self.assertNotEqual(cand["root"], 7, f"Same-root chord returned as tritone sub: {cand['label']}")
        # Top 5 for G7 -> C are all Db-rooted dominant guide-tone swaps
        self.assertTrue(all(c["root"] == 1 and c["guide_tone_swap"] for c in res["candidates"][:5]))

    def test_sharp_key_ii_v_and_leading_tone_spelling(self):
        # B7 -> E: ii-V must be f#m7 -> b7 -> e (never gbm7 -> b7 -> e!) with guide tones d#, a
        res_b7 = analyze_tritone_subs({11, 3, 6, 9}, orig_root=11, target_root=4)
        self.assertEqual(res_b7["ii_v_pair"]["original_ii_v"], "f#m7 -> b7 -> e")
        self.assertEqual(res_b7["ii_v_pair"]["shared_guide_tones"], ["d#", "a"])
        self.assertEqual(res_b7["original"]["spelling"], "b d# f# a")

        code, stdout, _ = execute_command("subs --root b --quality 7 --target e --top 5")
        self.assertEqual(code, 0)
        self.assertIn("Original pitch classes: b d# f# a", stdout)

        # E7 -> A: guide tones must be g#, d (never ab, d!)
        res_e7 = analyze_tritone_subs({4, 8, 11, 2}, orig_root=4, target_root=9)
        self.assertEqual(res_e7["ii_v_pair"]["shared_guide_tones"], ["g#", "d"])

        # Dm7 -> G: leading-tone approach must spell as f#dim7/f#m7b5 (never gbdim7 with triple double-flats!)
        res_dm7 = analyze_tritone_subs({2, 5, 9, 0}, orig_root=2, target_root=7, top_n=10)
        labels = [c["label"] for c in res_dm7["candidates"]]
        self.assertNotIn("gbdim7", labels)
        self.assertNotIn("gbm7b5", labels)
        self.assertTrue(any(lbl in ("f#dim7", "f#m7b5") for lbl in labels))

    def test_explicit_flat_gb7_and_triad_shell_demotion(self):
        # Regression #2: explicit flat gb7 -> cb preserves flat ii-V and guide tones
        res_gb7 = analyze_tritone_subs({6, 10, 1, 4}, target_root=11, prefer_sharps=False, top_n=5)
        self.assertEqual(res_gb7["original"]["symbol"], "gb7")
        self.assertEqual(res_gb7["ii_v_pair"]["original_ii_v"], "dbm7 -> gb7 -> cb")
        self.assertEqual(res_gb7["ii_v_pair"]["shared_guide_tones"], ["bb", "fb"])

        # Sharp g#7 resolves to c# (not db)
        res_gs7 = analyze_tritone_subs({8, 0, 3, 6}, orig_root=8, prefer_sharps=True, top_n=5)
        self.assertEqual(res_gs7["ii_v_pair"]["original_ii_v"], "d#m7 -> g#7 -> c#")

        # CLI parity for explicit flat pitches and --root gb
        code, stdout, _ = execute_command('subs "gb bb db fb" --target cb --top 5')
        self.assertEqual(code, 0)
        self.assertIn("dbm7 -> gb7 -> cb", stdout)

        # Regression #7: 3-note major triad c e g -> f demotes 7shell below full dominants
        res_triad = analyze_tritone_subs({0, 4, 7}, target_root=5, top_n=5)
        self.assertNotEqual(res_triad["candidates"][0]["quality"], "7shell")
        self.assertIn(res_triad["candidates"][0]["label"], ("gb7#11", "gb7b9", "gb7"))
        top3_qualities = [c["quality"] for c in res_triad["candidates"][:3]]
        self.assertNotIn("7shell", top3_qualities)

    def test_target_resolution_priority_and_target_aware_ii_v(self):
        # G7 -> F# (G7 is bII7 of F#): ii-V pair targets f# (not c!) and db7/c#7 swap stays #1
        res_fs = analyze_tritone_subs({7, 11, 2, 5}, orig_root=7, target_root=6, target_name="f#", top_n=5)
        self.assertEqual(res_fs["ii_v_pair"]["original_ii_v"], "dm7 -> g7 -> f#")
        self.assertEqual(res_fs["ii_v_pair"]["tritone_ii_v"], "g#m7 -> c#7 -> f#")
        self.assertTrue(res_fs["candidates"][0]["guide_tone_swap"])
        self.assertEqual(res_fs["candidates"][0]["target_pull"], 2)

        # G7 -> E (unrelated target): target-pulling candidates (F7 / B7) rank #1, and misleading -> c ii-V is omitted
        res_e = analyze_tritone_subs({7, 11, 2, 5}, orig_root=7, target_root=4, target_name="e", top_n=5)
        self.assertIsNone(res_e["ii_v_pair"])
        self.assertEqual(res_e["candidates"][0]["target_pull"], 2)
        self.assertIn(res_e["candidates"][0]["root"], (5, 11))  # F (bII7->E) or B (V7->E)

    def test_dim7_symmetry_equivariance_across_all_12_roots(self):
        """
        Regression test: previously _CHORD_CATALOG dropped dim7 roots 3..11,
        breaking transposition equivariance when finding dim7 subs for dominant 7ths.
        """
        for r in range(12):
            dom7 = {(r + iv) % 12 for iv in (0, 4, 7, 10)}
            cands = generate_candidates(dom7, f"dom{r}", orig_root=r)
            dim7_cands = [c for c in cands if c["quality"] == "dim7" and c["preserved_tritones"] == 1]
            self.assertTrue(len(dim7_cands) >= 1, f"Missing dim7 sub for root {r}")
            # The dim7 sharing 3rd/7th tritone + fifth has root = tritone_of_fifth ((r+1)%12)
            # OR root = tritone_of_root ((r+6)%12) — check that priority is identical for EVERY root r!
            top_dim_priorities = sorted((c["root_priority"], c["common_tones"]) for c in dim7_cands)
            if r == 0:
                baseline = top_dim_priorities
            else:
                self.assertEqual(
                    top_dim_priorities,
                    baseline,
                    f"dim7 candidate priorities broke transposition symmetry at root {r}",
                )


if __name__ == "__main__":
    unittest.main()
