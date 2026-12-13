import json
from queue import Queue
import unittest
from unittest.mock import Mock, patch

from doubao_input.dictation_guard import acceptable_edit
from doubao_input.polish import PolishManager
from doubao_input.settings import Settings


class DictationGuardTests(unittest.TestCase):
    def setUp(self):
        self.screen = self.enterContext(patch("doubao_input.polish.read_screen_context", return_value=("", "")))

    def test_probe_skips_screen_and_personal_data(self):
        client = Mock()
        client.polish.return_value = "synthetic"
        manager = PolishManager(lambda callback: callback(), client)
        self.addCleanup(manager.close)
        done = Queue()
        with patch("doubao_input.polish.prepare_dictation") as prepare:
            manager.start("synthetic", Settings(), "fake", lambda *args: done.put(args), probe=True)
            self.assertEqual(done.get(timeout=2), ("synthetic", ""))
            prepare.assert_not_called()
            self.screen.assert_not_called()

    def test_answers_and_expansions(self):
        for text, reply in [
            ("今天星期几？", "今天星期日。"),
            ("为什么打不开？", "为什么打不开？请重启。"),
            ("几点了", "下午三点。"),
            ("你能帮我吗？", "你能帮我吗。"),
            ("Can you help?", "Of course!"),
            ("How do I reset it", "Press the reset button."),
            ("打开文件", "当然可以，我会先为你找到这个文件，然后打开。"),
            ("今天", '{"transcript":"今天"}'),
        ]:
            with self.subTest(text=text):
                self.assertFalse(acceptable_edit(text, reply))

    def test_edits_that_keep_the_question(self):
        for text, result in [
            ("现在几点了", "现在几点了？"),
            ("嗯，为什么它打不开？", "为什么它打不开？"),
            ("怎么打开飞书多维表哥？", "怎么打开飞书多维表格？"),
            ("Where is MID scene?", "Where is Midscene?"),
            ("我的表哥在飞书工作", "我的表哥在飞书工作。"),
        ]:
            self.assertTrue(acceptable_edit(text, result))

    @patch("doubao_input.polish.prepare_dictation", return_value=("Edit only.", {}))
    def test_preview_and_final_reject_answers_for_both_providers(self, _prompt):
        for provider in ("api", "chatgpt"):
            for preview in (True, False):
                queue = Queue()
                client = Mock()
                progress, completed = Mock(), Mock()

                def reply(payload, **options):
                    self.assertEqual(json.loads(payload), {"transcript": "这个怎么用？"})
                    self.assertIn("Never answer", options["prompt"])
                    options["on_progress"]("首先")
                    return "首先你需要打开设置。"

                call = client.polish if provider == "api" else client.polish_chatgpt
                call.side_effect = reply
                manager = PolishManager(queue.put, client)
                try:
                    manager.start("这个怎么用？", Settings(polish_provider=provider), "fake",
                                  completed, speculative=preview, progress=progress)
                    queue.get(timeout=2)()
                    call.assert_called_once()
                    progress.assert_not_called()
                    completed.assert_called_once()
                    self.assertIsNone(completed.call_args.args[0])
                    self.assertNotEqual(completed.call_args.args[1], "Polishing failed")
                finally:
                    manager.close()
