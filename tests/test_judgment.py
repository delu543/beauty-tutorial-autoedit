"""Behavioural counterexamples without creator media or approved footage."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from engine import director as d, editorial as e, selects as s


class Judgment(unittest.TestCase):
    def test_flips(self):
        for left, right in [
            ("油皮", "干皮"),
            ("长脸", "短脸"),
            ("偏冷", "偏暖"),
            ("往内移", "往外移"),
            ("向上晕开", "向下晕开"),
            ("不要", "需要"),
            ("一滴", "两滴"),
            ("用半泵", "用一泵"),
            ("用1滴", "用2滴"),
            ("不宜拉长", "要拉长"),
            ("眼头", "眼尾"),
            ("上眼睑", "下眼睑"),
            ("适用于", "并非适用于"),
            ("先提亮再遮瑕", "先遮瑕再提亮"),
            ("左边", "右边"),
            ("1N2", "1W2"),
            ("内收再向外", "向外再内收"),
            ("点在凸起", "点在凹陷"),
        ]:
            with self.subTest(left=left):
                self.assertTrue(
                    e.cue_issues(
                        "这个位置" + left + "就好", "这个位置" + right + "就好"
                    )
                )
        self.assertFalse(e.cue_issues("用两滴，别再叠了", "用2滴别再叠了"))
        self.assertFalse(e.cue_issues("薄薄按一层。", "薄薄按一层"))

    def test_intent(self):
        self.assertEqual(
            d.guess_kind("这支唇膏用了一个月，优点是滋润，缺点是粘。"), "talk"
        )
        self.assertEqual(
            d.guess_kind("我回购的粉饼，今天教大家怎么用，先按再拍开。"), "tutorial"
        )
        self.assertEqual(d.guess_kind("同学们今天说说空瓶好物"), "talk")
        self.assertEqual(d.guess_kind("这节课给模特示范我回购的粉饼"), "course")

    def test_product_words_in_a_demonstration(self):
        self.assertEqual(d.guess_kind("今天聊化妆技巧的性价比，先扫眼影"), "tutorial")
        self.assertEqual(
            d.guess_kind(
                "化个全妆。先贴眼皮贴，拍开粉底，最后扫腮红。顺便说我回购的眼线。"
            ),
            "tutorial",
        )
        self.assertEqual(
            d.guess_kind("这盘眼影的性价比很高，跟我之前买的感觉差不多"), "talk"
        )
        self.assertEqual(d.guess_kind("空瓶盘点，粉底口红和腮红都用完了"), "talk")

    def test_other_side_is_not_a_second_model(self):
        from engine.atlas import recommend

        text = "看另一边。颧骨外扩，腮红只给这一带轻轻按。退远拿镜子看。"
        cases = [m["id"] for m in recommend(text, "tutorial")]
        self.assertIn("condition", cases)
        self.assertNotIn("lesson", cases)
        self.assertIn("lesson", [m["id"] for m in recommend(text, "course")])

    def test_landmark_is_not_a_stage(self):
        quotes = [
            "腮红轻扫",
            "颧骨宽的人",
            "眼影在这",
            "再补一句，腮红在这里",
            "下面画鼻影",
        ]
        rows = [
            dict(start=i * 8 + 1, stop=i * 8 + 4, text=t) for i, t in enumerate(quotes)
        ]
        p = d.scaffold({"fps": 25}, "a", "a", 38, rows, "tutorial", "测试")
        self.assertEqual(
            [(s["at"], s["label"]) for s in p["steps"]],
            [(1, "腮红"), (17, "眼妆"), (33, "轮廓")],
        )

    def test_terms(self):
        cues = d.captions(
            [dict(start=0, stop=6, text="今天用 Make Up For Ever 的这块粉饼")], 0, 6, 25
        )
        self.assertTrue(any("Make Up For Ever" in x["text"] for x in cues))
        self.assertTrue(all(x["stop"] > x["start"] for x in cues))

    def test_intro_has_a_voice(self):
        lines = [
            "我可没故意扮丑",
            "举个反例，眉毛这样画",
            "眼影也这样",
            "纸巾擦一擦",
            "现在开始，腮红这样按",
        ]
        rows = [dict(start=i * 7, stop=i * 7 + 5, text=q) for i, q in enumerate(lines)]
        moments = d.suggest(rows)
        self.assertTrue(moments[0]["protect"] and moments[3]["protect"])
        out = d.scaffold({"fps": 25}, "a", "a", 34, rows, "tutorial", "题")
        self.assertEqual([m["label"] for m in out["steps"]], ["腮红"])

    def test_mid_phrase_and_verified_word_edge(self):
        row = dict(
            text="先看这里。画眉毛",
            start=0,
            stop=4,
            words=[[0, 1, "先看"], [1, 2, "这里。"], [2.12, 3, "画"], [3, 4, "眉毛"]],
        )
        idx = dict(a=dict(canvas=dict(aspect="16:9", fps=25), seconds=4))

        def cut(t):
            return s.assemble(
                dict(media={"a": "a.mp4"}),
                idx,
                {"a": [row]},
                dict(
                    title="短句",
                    kind="talk",
                    takes=[dict(src="a", start=0, stop=t, actions=[])],
                ),
            )

        self.assertEqual(cut(2)["cues"][0]["text"], "先看这里。")
        for t in [1, 1.52]:
            with self.assertRaisesRegex(ValueError, "半句话"):
                cut(t)

    def test_partial_and_missing_second(self):
        rows = [
            dict(
                start=0,
                stop=4,
                text="如果是长脸就这样扫腮红",
                words=[[0, 1, "如果是长脸"], [1, 4, "就这样扫腮红"]],
            ),
            dict(start=4, stop=8, text="眉毛在这里画", words=[[4, 8, "眉毛在这里画"]]),
        ]
        data = dict(
            kind="tutorial",
            voice=[dict(id="t", src="a", start=1, stop=8, at=0)],
            cues=[
                dict(clip="t", start=1, stop=4, text="就这样扫腮红"),
                dict(clip="t", start=4, stop=8, text="眉毛在这里画"),
            ],
            actions=[dict(src="a", label="腮红", start=1, stop=3)],
        )
        with (
            TemporaryDirectory() as tmp,
            patch.object(e, "transcript", return_value=rows),
        ):
            p = SimpleNamespace(
                data=data,
                shots=[dict(src="a", start=1, stop=8, at=0)],
                cues=[(0, 3, ""), (3, 7, "")],
                base=Path(tmp),
                cards=True,
                practice=True,
                conversions={},
            )
            tasks = e.report(p)["items"]
            self.assertTrue(
                any(
                    q.get("code") == "partial" and "如果是长脸" in q["removed"]
                    for q in tasks
                )
            )
            self.assertTrue(
                any(q.get("code") == "gesture" and q.get("time") == 4 for q in tasks)
            )

    def test_candidate_is_not_a_signature(self):
        report = dict(rough=False, items=[dict(id="Q1")])
        for val in [
            "仍需返工，这个问题尚未解决",
            {"status": "pass", "evidence": "继续返工，不能交付"},
        ]:
            with self.assertRaises(ValueError):
                e.acceptance(
                    dict(
                        role="agent",
                        notes="尚未核准这些手法的落点，不能交付",
                        decisions={"Q1": val},
                    ),
                    report,
                )
