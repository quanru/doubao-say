from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import Mock, patch

from doubao_input.inject.injector import Injector
from doubao_input.inject.target import focused_context_matches
from doubao_input.inject.delivery import Delivery
from tests.unit.test_delivery import ImmediateWorker


class AutoInputTest(TestCase):
    def test_context_must_be_active_native_and_match_app(self):
        context = "  IC [123] program:editor frontend:wayland_v2 cap:80072 focus:1"
        self.assertTrue(focused_context_matches(context, "Editor"))
        for report in (context.replace("focus:1", "focus:0"),
                       context.replace("editor", "other"), context.replace("wayland_v2", "xim"),
                       context.replace("80072", "8007a"), context + "\n" + context, ""):
            self.assertFalse(focused_context_matches(report, "editor"))

    def test_paste_or_retain_full_text(self):
        for focus, expected in ((True, "attempted"), (False, "copied")):
            with self.subTest(focus=focus), ExitStack() as mocks:
                injector = Injector()
                text = "第一行\n第二行"
                copy = mocks.enter_context(patch.object(injector, "_copy_to_clipboard", return_value=True))
                mocks.enter_context(patch.object(injector, "_snapshot_clipboard", return_value="previous"))
                mocks.enter_context(patch.object(injector, "_current_clipboard_text", return_value=text))
                restore = mocks.enter_context(patch.object(injector, "_restore_clipboard_if_unchanged"))
                mocks.enter_context(patch("doubao_input.inject.injector.time.sleep"))
                mocks.enter_context(patch("doubao_input.inject.injector.active_window_needs_shift", return_value=False))
                mocks.enter_context(patch("doubao_input.inject.injector.has_focused_input", return_value=focus))
                keyboard = mocks.enter_context(patch("subprocess.run"))
                self.assertEqual(injector.paste_or_copy(text, "target", lambda: False), expected)
                copy.assert_called_once_with(text)
                self.assertEqual(restore.called, focus)
                self.assertEqual(keyboard.called, focus)

    def test_cancellation_during_focus_check_skips_shortcut(self):
        with patch("doubao_input.inject.injector.has_focused_input", return_value=True), patch("subprocess.run") as key:
            self.assertFalse(Injector()._focused_shortcut("window", Mock(side_effect=[False, True]), ["-k", "v"]))
            key.assert_not_called()

    def test_missing_window_copies_once_without_followup_enter(self):
        enter, changed, auto, pasted = Mock(), Mock(), Mock(return_value="copied"), Mock()
        delivery = Delivery(lambda ms, f: f(), lambda: None, pasted, enter, changed,
                            ImmediateWorker(), auto_enabled=lambda: True, paste_or_copy=auto)
        delivery.submit("完整文字", None, True)
        auto.assert_called_once()
        pasted.assert_not_called()
        enter.assert_not_called()
        changed.assert_called_with("copied")
