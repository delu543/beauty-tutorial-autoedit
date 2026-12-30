"""Run with python3 -B -m unittest discover -s tests -p test_check_actions.py."""

import unittest

from tools.check_actions import audit


def cut(start, stop, src="host", **options):
    return dict(src=src, start=start, stop=stop, **options)


class ActionTest(unittest.TestCase):
    def check(self, *cuts, fps=30):
        return audit(dict(cuts=cuts, fps=fps), [cut(4, 6, label="运笔")])[0]

    def test_recut_same_frames(self):
        self.assertEqual(self.check(cut(3, 5), cut(5, 8))["full"], [[1, 3]])

    def test_one_missing_frame(self):
        hit = self.check(cut(3, 5), cut(5 + 1 / 30, 8))
        self.assertEqual(hit["status"], "interrupted")
        self.assertEqual(len(hit["partial"]), 2)

    def test_cutaway_even_without_lost_source_frames(self):
        hit = self.check(cut(3, 5), cut(1, 2, "product"), cut(5, 7))
        self.assertEqual(hit["status"], "interrupted")
        self.assertEqual(hit["partial"][1]["output"], [3, 4])

    def test_wrong_source(self):
        self.assertEqual(self.check(cut(4, 6, "other"))["status"], "missing")

    def test_reordered(self):
        self.assertEqual(self.check(cut(5, 7), cut(3, 5))["status"], "interrupted")

    def test_short_teaser_then_full_demonstration(self):
        hit = self.check(cut(5, 6), cut(3, 7))
        self.assertEqual(hit["full"], [[2, 4]])
        self.assertEqual(hit["partial"][0]["output"], [0, 1])

    def test_rounding(self):
        self.assertEqual(self.check(cut(4.01, 6.02))["status"], "interrupted")
        self.assertEqual(self.check(cut(3.99, 6), fps=25)["status"], "interrupted")

    def test_invalid(self):
        for invalid in (cut(4, 4), cut(4, 9, speed=2), cut(0, float("nan"))):
            with self.assertRaises(ValueError):
                self.check(invalid)
        with self.assertRaises(ValueError):
            audit(dict(fps=30, cuts=[cut(3, 7)]), [])
