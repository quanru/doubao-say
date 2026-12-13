import json
import os
from pathlib import Path
from queue import Queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from doubao_input.english_spelling import english_hints, restore_spelling
from doubao_input.personal import PersonalStore
from doubao_input.polish import PolishManager, prepare_dictation
from doubao_input.settings import Settings


class EnglishSpellingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("doubao_input.polish.read_screen_context", return_value=("", "")))
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root, XDG_DATA_HOME=root))
        folder = Path(root) / "fcitx5/pinyin"
        folder.mkdir(parents=True)
        (folder / "customphrase").write_text("midscene,1=midscene\nother,1=omarchy\n")
        self.store = PersonalStore()
        self.store.set_auto_hotwords(True)
        self.store.record("original", "使用 Midscene 和 Omarchy", True, "attempted")
        self.settings = Settings(polish_enabled=True, fcitx_enabled=True, polish_prompt_zh="Edit")
        self.text = "请用 MID scene 测试登录。"

    def test_automatic_matches_only_and_unchanged_model_output(self):
        for preview in (False, True):
            client = Mock()
            client.polish.return_value = self.text
            queue = Queue()
            manager = PolishManager(queue.put, client)
            self.addCleanup(manager.close)
            done = Mock()
            manager.start(self.text, self.settings, "fake", done, speculative=preview)
            queue.get(timeout=2)()
            self.assertEqual(json.loads(client.polish.call_args.args[0]), {"transcript": self.text})
            prompt = client.polish.call_args.kwargs["prompt"]
            self.assertIn('"MID scene": "Midscene"', prompt)
            self.assertNotIn("Omarchy", prompt)
            done.assert_called_once_with("请用 Midscene 测试登录。", "")

    def test_variants_and_boundaries(self):
        words = ["Midscene", "GitHub", "ChatGPT", "Apple", "Inside"]
        for raw, expected in [("MID scene", "Midscene"), ("Mid Scene", "Midscene"),
                              ("midscene", "Midscene"), ("用mid scene测试", "用Midscene测试"),
                              ("Git Hub 和 Chat GPT", "GitHub 和 ChatGPT"),
                              ("登录 github。", "登录 GitHub。")]:
            hints = english_hints(raw, words, [], [])
            self.assertEqual(restore_spelling(raw, hints), expected)
        protected = ("I ate an apple in side view. The mid scene was short. https://test.dev/midscene "
                     "midscene@example.org midscene.js some_midscene midscene2 aMID scene "
                     "`MID scene` MID\nscene ```MID scene```")
        self.assertEqual(english_hints(protected, words, [], []), {})
        self.assertEqual(restore_spelling(protected, {"MID scene": "Midscene"}), protected)

    def test_preferences_and_priority(self):
        self.assertEqual(prepare_dictation(self.text, Settings())[1], {})
        self.store.set_enabled(False)
        self.assertEqual(prepare_dictation(self.text, self.settings)[1], {})
        self.store.set_enabled(True)
        self.store.set_auto_hotwords(False)
        self.assertEqual(prepare_dictation(self.text, self.settings)[1], {})
        self.store.set_auto_hotwords(True)
        self.store.save_words("MidScene")
        self.assertEqual(prepare_dictation(self.text, self.settings)[1], {})
        self.store.save_words("")
        identifier = self.store.record(self.text, self.text)
        self.store.confirm_correction(identifier, "MID scene", "OtherName")
        self.assertEqual(prepare_dictation(self.text, self.settings)[1], {})

    def test_answer_guard_still_wins(self):
        client = Mock()
        client.polish.return_value = "当然可以，我来教你如何使用 MID scene 完成自动化测试。"
        queue = Queue()
        manager = PolishManager(queue.put, client)
        self.addCleanup(manager.close)
        done = Mock()
        manager.start("怎么使用 MID scene？", self.settings, "fake", done)
        queue.get(timeout=2)()
        self.assertIsNone(done.call_args.args[0])
