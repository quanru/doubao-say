import unittest

from doubao_input.dictation_guard import acceptable_edit
from doubao_input.voice_review import edit_distance, single_edit


class QualityTests(unittest.TestCase):
    def test_protected(self):
        for source, result in [
            ("温度 -20", "温度 20"),
            ("请提交", "   "),
            ("先不要合并 PR 115", "先合并 PR 115"),
            ("提交 PR 115", "提交 PR 116"),
            ("发布 v1.12.0", "发布 v1.1.20"),
            ("git pull --rebase", "git pull rebase"),
            ("访问 https://x.org/a", "访问 https://x.org/b"),
            ("执行 `rm -i`", "执行 `rm`"),
            ("don't merge", "merge"),
            ("不要提交，先测试", "提交，先不要测试"),
        ]:
            with self.subTest(source=source):
                self.assertFalse(acceptable_edit(source, result))
                self.assertGreater(edit_distance(source, result), 0)

    def test_normalization(self):
        self.assertTrue(acceptable_edit("三点二", "3.2"))
        self.assertTrue(acceptable_edit("嗯，不要合并 PR 115", "不要合并 PR 115。"))
        self.assertTrue(acceptable_edit("先合并，不对，不要合并", "不要合并"))
        self.assertTrue(acceptable_edit("嗯打开 https://x.org/a", "打开 https://x.org/a。"))

    def test_phrase_anchor(self):
        self.assertEqual(single_edit("打开入框", "打开输入框"), ("入框", "输入框", (2, 4)))
        self.assertEqual(single_edit("输入入框", "输入框"), ("输入入框", "输入框", (0, 4)))
        for a, b in [("打开", "不打开"), ("提交代码", "提交的代码"), ("前面内容", "前面内容追加")]:
            self.assertIsNone(single_edit(a, b))

    def test_suggestions_only(self):
        from unittest.mock import patch
        from doubao_input.pronunciation import sound_bucket
        from doubao_input.spelling_candidates import candidates
        self.assertEqual(candidates("合并 pr 之前", ["PR"]), [("pr", "PR")])
        self.assertEqual(candidates("in the morning", ["IN"]), [])
        self.assertEqual(candidates("使用deep sick", ["DeepSeek"]), [("deep sick", "DeepSeek")])
        self.assertEqual(candidates("请打开GitHup", ["GitHub"]), [("GitHup", "GitHub")])
        self.assertEqual(candidates("get ready `GitHup` https://x/GitHup", ["Git", "Redis", "GitHub"]), [])
        self.assertEqual(candidates("GitHup", ["GitHub", "GitHut"]), [])
        with patch("doubao_input.spelling_candidates._readings", return_value={"福": "hu", "湖": "hu"}):
            self.assertEqual(candidates("去湖州", ["福州"]), [("湖州", "福州")])
        with patch("doubao_input.spelling_candidates._SOUNDS", {}), patch(
                "doubao_input.spelling_candidates.han_sounds", return_value={"福": "fu", "湖": "hu"}) as lookup:
            for _ in range(2):
                self.assertEqual(candidates("去湖州", ["福州"]), [("湖州", "福州")])
            lookup.assert_called_once()
        with patch("doubao_input.spelling_candidates._SOUNDS", {}), patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(candidates("去湖州", ["福州"]), [])
        for a, b in [("fu", "hu"), ("nan", "lang"), ("shen", "seng"), ("zin", "zhing")]:
            self.assertEqual(sound_bucket(a), sound_bucket(b))

    def test_levels(self):
        from doubao_input.speech_levels import SpeechLevels
        levels = SpeechLevels()
        self.assertEqual(levels.tail, 200)
        levels.observe(.005)
        self.assertEqual(levels.tail, 280)
        for i in range(20):
            levels.observe(.001)
        self.assertEqual(levels.tail, 140)
        self.assertTrue(levels.observe(.008))
        self.assertEqual(levels.tail, 280)
        for i in range(40):
            levels.observe(.016)
        self.assertFalse(levels.observe(.016))
        self.assertEqual(levels.tail, 200)

    def test_aggregate_does_not_hide_version_errors(self):
        from tests.manual.voice_quality import evaluate
        result = evaluate([
            dict(reference="v1.12.0", asr="v1.12.0", output="v1.1.20", latency_ms=500),
            dict(reference="输入框", asr="入框", output="输入框", latency_ms=300),
        ])
        self.assertEqual(result["introduced_fact_errors"], 1)
        self.assertEqual(result["improved"], 1)
        self.assertEqual(result["p95_ms"], 500)
        self.assertNotIn("输入框", str(result))

    def test_spoken_release_version(self):
        from doubao_input.protected_text import release_spelling
        raw = "提交 GitHub PR，然后发布 V1.1 2.0。"
        expected = "提交 GitHub PR，然后发布 v1.12.0。"
        self.assertEqual(release_spelling(raw), expected)
        self.assertTrue(acceptable_edit(raw, expected))
        self.assertFalse(acceptable_edit(raw, expected.replace("12", "13")))
        self.assertGreater(edit_distance(raw, expected), 0)
        for literal in ("1.1 2.0", "发布 V1.1 2.0 两个版本", "发布 v1.1.20", "`发布 V1.1 2.0`"):
            self.assertEqual(release_spelling(literal), literal)
