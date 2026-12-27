import unittest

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
        res = analyze_tritone_subs({7, 11, 2, 5}, target_root=0)
        self.assertEqual(res["candidates"][0]["label"], "db7")
        self.assertTrue(res["candidates"][0]["guide_tone_swap"])
        self.assertEqual(res["candidates"][0]["target_pull"], 2)
        self.assertIsNotNone(res["ii_v_pair"])
        self.assertIn("abm7 -> db7 -> c", res["ii_v_pair"]["tritone_ii_v"])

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
