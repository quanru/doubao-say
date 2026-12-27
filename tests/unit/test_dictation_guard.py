import json
import os
from pathlib import Path
from queue import Queue
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from doubao_input.dictation_guard import acceptable_edit, edit_rejection_reason
from doubao_input.polish import PolishManager, polish_trace_enabled
from doubao_input.settings import Settings
from doubao_input.spelling_candidates import CandidateHint, SpellingHints


class DictationGuardTests(unittest.TestCase):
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

    def test_rejection_reasons_are_specific(self):
        self.assertEqual(edit_rejection_reason("打开", "   "), "empty")
        self.assertEqual(edit_rejection_reason("今天", '{"transcript":"今天"}'), "json_wrapper")
        self.assertEqual(edit_rejection_reason("不要合并 PR 115", "合并 PR 115"), "facts_changed")
        self.assertEqual(edit_rejection_reason("你能帮我吗？", "你能帮我吗。"), "dropped_question_mark")
        self.assertEqual(
            edit_rejection_reason("这是一个 Web 类应用。", "这是一个 Vibelet 类应用。",
                                  question_names=[("Web 类", "Vibelet")]),
            "partial_name",
        )
        self.assertEqual(edit_rejection_reason("几点了", "下午三点。"), "question_lost")
        self.assertEqual(edit_rejection_reason("怎么重启？", "怎么重启？请点菜单。"), "dropped_question_mark")
        self.assertEqual(edit_rejection_reason("怎么重启？", "怎么重启再点设置菜单？"), "question_growth")
        self.assertIsNone(edit_rejection_reason("帮我打开 Web 类", "帮我打开 Vibelet",
                                                question_names=[("Web 类", "Vibelet")]))
        # Exact marked-name expansion bypasses generic length_limit while keeping safety guards.
        self.assertIsNone(edit_rejection_reason("ES怎么用？", "Elasticsearch怎么用？",
                                                question_names=[("ES", "Elasticsearch")]))
        self.assertIsNone(edit_rejection_reason("打开 ES", "打开 Elasticsearch",
                                                question_names=[("ES", "Elasticsearch")]))
        self.assertEqual(edit_rejection_reason("ES怎么用？", "Elasticsearch怎么用再打开它？",
                                               question_names=[("ES", "Elasticsearch")]), "length_limit")

    def test_polish_trace_is_opt_in_expires_and_never_logs_private_text(self):
        secret_text = "秘密内容 Web 类应用"
        hints = SpellingHints(
            items=(CandidateHint("Web 类", "Vibelet", "personal_name", "vibe let"),),
            marked=(("Web 类", "Vibelet"),),
            isolated=False,
        )
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"XDG_STATE_HOME": root}), \
                patch("doubao_input.polish.prepare_dictation", return_value=("Edit only.", {}, hints)), \
                patch("doubao_input.polish.logger.info") as log_info:
            self.assertFalse(polish_trace_enabled())
            queue = Queue()
            client = Mock()
            client.polish.return_value = "秘密内容 Vibelet 类应用"
            manager = PolishManager(queue.put, client)
            self.addCleanup(manager.close)

            # Disabled by default: no trace entry emitted.
            manager.start(secret_text, Settings(), "sk-secret-token", Mock())
            queue.get(timeout=2)()
            self.assertFalse(any("Polish trace:" in str(c.args[0]) for c in log_info.call_args_list))

            # Enable opt-in trace marker for 5 minutes.
            marker = Path(root) / "doubao-say/polish-trace"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            self.assertTrue(polish_trace_enabled())
            log_info.reset_mock()

            manager.start(secret_text, Settings(), "sk-secret-token", Mock())
            queue.get(timeout=2)()
            trace_calls = [c for c in log_info.call_args_list if "Polish trace:" in str(c.args[0])]
            self.assertEqual(len(trace_calls), 1)
            rendered = trace_calls[0].args[0] % trace_calls[0].args[1:]
            self.assertIn("guard=partial_name", rendered)
            self.assertIn("candidates=1 marked=1", rendered)
            self.assertNotIn("秘密内容", rendered)
            self.assertNotIn("Vibelet", rendered)
            self.assertNotIn("sk-secret-token", rendered)

            # Expired marker (>300s) stops tracing automatically.
            os.utime(marker, (time.time() - 301, time.time() - 301))
            self.assertFalse(polish_trace_enabled())
            log_info.reset_mock()
            client.polish.return_value = secret_text
            manager.start(secret_text, Settings(), "sk-secret-token", Mock())
            queue.get(timeout=2)()
            self.assertFalse(any("Polish trace:" in str(c.args[0]) for c in log_info.call_args_list))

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
