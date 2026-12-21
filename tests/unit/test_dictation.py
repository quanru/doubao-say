import json
import shutil
import subprocess
import tempfile
from concurrent.futures import Future
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from doubao_input.app import DoubaoInputApp
from doubao_input.app_policy import AppPolicy, policy_for
from doubao_input.dictation import ContextProvider, DictationSession
from doubao_input.inject.delivery import Delivery
from doubao_input.inject.injector import Injector
from doubao_input.input_latency import InputLatency, latency_summary
from doubao_input.personal import PersonalStore
from doubao_input.personal_corrections import repeated_edits
from doubao_input.polish import PolishManager, request_polish
from doubao_input.screen_context import select_context
from doubao_input.settings import Settings
from tests.unit.test_delivery import ImmediateWorker
from tests.unit.test_product import polishing_app


class DictationTest(TestCase):
    # Exercise real ICU even on a cold CI runner. The interactive deadline is tested separately.
    @patch("doubao_input.screen_context.ICU_TIMEOUT_SECONDS", 5)
    def test_shared_examples(self):
        cases = json.loads((Path(__file__).parents[1] / "fixtures/dictation.json").read_text())
        for case in cases:
            with self.subTest(case=case["id"]):
                if case["phonetic"] and not shutil.which("uconv"):
                    self.skipTest("ICU unavailable")
                self.assertEqual(select_context(case["heard"], {case["window"]: 3}), case["context"])

    def test_icu_timeout_keeps_only_literal_context(self):
        with patch("doubao_input.screen_context.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("uconv", 0.25)) as run:
            hints = select_context("权利", {"权力": 3, "权利说明": 0})
        self.assertEqual(hints, "权利说明")
        self.assertEqual(run.call_args.kwargs["timeout"], 0.25)

    def test_defaults_and_invalid_rules(self):
        self.assertFalse(Settings().screen_context_enabled)
        self.assertEqual(policy_for(Settings(), "kitty"), AppPolicy())
        self.assertEqual(policy_for(Settings(app_rules_enabled=True), "XTerm").style, "terminal")
        settings = Settings(app_rules_enabled=True, app_rules="Editor=code|API,GTK")
        self.assertEqual(policy_for(settings, "editor").terms, ("API", "GTK"))
        self.assertEqual(policy_for(settings, "other").terms, ())
        for rule in ["nope", "app=odd", "editor=chat\nEditor=mail"]:
            with self.assertRaises(ValueError):
                Settings(app_rules=rule).validate()

    def test_capture_once_and_drop_after_switch(self):
        provider = ContextProvider()
        self.addCleanup(provider.close)
        with patch("doubao_input.dictation.capture_window", return_value={"Editor": 0}) as capture, \
                patch("doubao_input.dictation.active_application", return_value=("editor", 22)) as active:
            provider.begin("A", Settings(polish_enabled=True))
            self.assertIsNone(provider.session)
            settings = Settings(polish_enabled=True, screen_context_enabled=True)
            provider.begin("A", settings)
            session = provider.session
            session.snapshot.result(1)
            for text in ["Editor", "Open Editor"]:
                self.assertEqual(session.references(text, settings)[1], "Editor")
            capture.assert_called_once_with(22)
            active.return_value = None
            self.assertEqual(session.references("Editor", settings)[1], "")
            active.return_value = ("editor", 22)
            self.assertEqual(session.references("Editor", settings)[1], "")
            provider.clear()
            self.assertIsNone(provider.session)

    def test_reused_window_address_cannot_reuse_captured_lines(self):
        provider = ContextProvider()
        self.addCleanup(provider.close)
        settings = Settings(polish_enabled=True, screen_context_enabled=True)
        with patch("doubao_input.dictation.capture_window", return_value={"Editor": 0}), \
                patch("doubao_input.dictation.active_application", return_value=("editor", 22)) as active:
            provider.begin("A", settings)
            provider.session.snapshot.result(1)
            active.return_value = ("editor", 23)
            self.assertEqual(provider.session.references("Editor", settings), (AppPolicy(), ""))
            self.assertTrue(provider.session.discarded.is_set())

    def test_unfinished_capture_never_blocks(self):
        worker = Mock()
        worker.submit.return_value = Future()
        settings = Settings(screen_context_enabled=True)
        session = DictationSession("A", settings, worker)
        with patch("doubao_input.dictation.active_application", return_value=("editor", 10)):
            self.assertEqual(session.references("hello", settings), (AppPolicy(), ""))
        session.close()
        self.assertTrue(worker.submit.return_value.cancelled())

    def test_probe_has_no_personal_data_or_context(self):
        client = Mock()
        client.polish.return_value = "synthetic"
        manager = PolishManager(lambda callback: callback(), client)
        self.addCleanup(manager.close)
        session = manager.context.session = Mock()
        done = Event()
        with patch("doubao_input.polish.prepare_dictation") as personalize:
            manager.start("synthetic", Settings(screen_context_enabled=True), "fake", lambda *_: done.set(), probe=True)
            self.assertTrue(done.wait(1))
            personalize.assert_not_called()
            session.references.assert_not_called()
            self.assertEqual(client.polish.call_args.args, ("synthetic",))

    def test_plan_never_uses_api_endpoint(self):
        client = Mock()
        s = Settings(polish_provider="chatgpt", polish_chatgpt_model="synthetic")
        request_polish(client, s, "marker", "[]", "terms")
        client.polish.assert_not_called()
        client.polish_chatgpt.assert_called_once_with("[]", model="synthetic", prompt="terms", reasoning_enabled=False)

    def test_default_clipboard_cancel_or_intervening_copy(self):
        for cancel_during_snapshot in (True, False):
            injector = Injector()
            event = Event()
            injector._snapshot_clipboard = event.set if cancel_during_snapshot else lambda: None
            injector._copy_to_clipboard = Mock(return_value=True)
            injector._current_clipboard_text = Mock(return_value="newer copy")
            injector._simulate_paste = Mock()
            with patch("doubao_input.inject.injector.time.sleep"):
                self.assertFalse(injector.inject("text", False, cancelled=event.is_set))
            self.assertEqual(injector._copy_to_clipboard.called, not cancel_during_snapshot)
            injector._simulate_paste.assert_not_called()

    def test_copy_while_checking_focus_aborts_paste(self):
        for auto in (True, False):
            injector = Injector()
            injector._snapshot_clipboard = Mock(return_value=None)
            injector._copy_to_clipboard = Mock(return_value=True)
            injector._simulate_paste = Mock()
            changed = Event()
            injector._current_clipboard_text = lambda _: "other" if changed.is_set() else "text"

            def focus(*_):
                changed.set()
                return "A"

            with patch("doubao_input.inject.injector.focused_target", side_effect=["A", "A"]) as target, \
                    patch("doubao_input.inject.injector.has_focused_input", side_effect=focus), \
                    patch("doubao_input.inject.injector.subprocess.run") as keyboard, \
                    patch("doubao_input.inject.injector.time.sleep"):
                if not auto:
                    target.side_effect = lambda: "A" if not injector._copy_to_clipboard.called else focus()
                status = injector._clipboard_delivery("text", False, "A", lambda: False, automatic=auto)
                self.assertEqual(status, "failed")
                keyboard.assert_not_called()
                injector._simulate_paste.assert_not_called()

    def test_terminal_suppresses_only_followup_enter(self):
        enter = Mock(return_value=True)
        app = SimpleNamespace(settings=Settings(app_rules_enabled=True))
        status = Mock()
        delivery = Delivery(lambda _, cb: cb(), lambda: "A", Mock(return_value=True), enter, status,
                            ImmediateWorker(), allow_followup=lambda target: DoubaoInputApp._allow_followup(app, target))
        with patch("doubao_input.app_runtime.active_application", return_value=("kitty", 22)):
            delivery.submit("sample", "A", True)
            enter.assert_not_called()
            status.assert_called_with("attempted")
            delivery.submit_enter("A")
            enter.assert_called_once()

    def test_failed_preview_preserves_original_flag(self):
        app = polishing_app(_prepolish_inflight="raw",
            app_state=SimpleNamespace(transcription_text="raw", is_recording=True),
            _overlay=Mock(), _control=Mock(), _submit_transcript=Mock(),
            _target="A", _enter_after_paste=False, _setup_session=Mock(), settings=Settings(polish_enabled=True),
            _cancel_prepolish_timer=Mock(), _reset_prepolish=Mock())
        app._setup_session.complete_voice.return_value = False
        DoubaoInputApp._prepolish_finished(app, None, "Polishing exceeded 5 seconds")
        self.assertEqual(app._polishing.outcome, "timeout")
        DoubaoInputApp._do_paste(app, "raw")
        app._submit_transcript.assert_called_once_with("raw", "A", False)

    def test_incremental_counts_and_correction_stats(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        store = PersonalStore(Path(root) / "data")
        a = store.record("权利", "权力", True, "attempted")
        store.confirm_correction(a, "权利", "权力")
        for _ in range(2):
            store.record("权利", "权力", True, "attempted")
        self.assertEqual(repeated_edits(store.history())[0][:3], ("权利", "权力", 2))
        self.assertEqual(list(store.correction_stats().values()), [(2, 2)])
        self.assertEqual(dict(store.candidates())["权力"], 3)
        with patch("doubao_input.personal.terms", return_value=["权力"]) as segment:
            store.record("权利", "权力", True, "attempted")
            self.assertEqual(dict(store.candidates())["权力"], 4)
            segment.assert_called_once()
        store.clear_history()
        self.assertEqual(store.candidates(), [])
        self.assertEqual(list(store.correction_stats().values()), [(0, 0)])

    def test_latency_routes_and_nearest_rank(self):
        clock = iter([0, 0.04, 0.4, 1, 1.1, 1.2, 1.3])
        timing = InputLatency(lambda: next(clock))
        timing.begin()
        timing.since_start("first_audio")
        timing.since_start("first_result")
        timing.stop()
        for stage in ("asr", "polish", "delivery"):
            timing.mark(stage)
        self.assertEqual(timing.values["total"], 300)
        rows = [dict(status="sent", polished=True, timing_data=json.dumps(dict(timing.values, preview=1, total=i)))
                for i in range(1, 21)]
        self.assertIn("19 (20)", latency_summary(rows))

    def test_preroll_keeps_recent_pcm_and_discards_on_failure(self):
        from doubao_input.doubao.preroll import PreRoll
        audio = PreRoll(6)
        for chunk in [b"old", b"new", b"est"]:
            audio.append(chunk)
        sent = []
        audio.commit(sent.append)
        self.assertEqual(sent, [b"new", b"est"])
        audio.append(b"oversized")
        with self.assertRaises(OSError):
            audio.commit(Mock(side_effect=OSError()))
        self.assertEqual(audio.size, 0)
        audio.commit(sent.append)
        self.assertEqual(len(sent), 2)

    def test_settings_round_trip_and_older_installations(self):
        import os
        root = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": root}):
            path = Path(root) / "doubao-say" / "settings.json"
            path.parent.mkdir()
            path.write_text('{"polish_enabled":true,"polish_prompt_en":"Custom"}')
            self.assertFalse(Settings.load().screen_context_enabled)
            self.assertEqual(Settings.load().polish_prompt_en, "Custom")
            settings = Settings(screen_context_enabled=True, app_rules_enabled=True,
                                app_rules="editor=code|AppKit")
            settings.save()
            self.assertEqual(Settings.load(), settings)

    def test_organize_dispatches_only_candidates_to_chatgpt(self):
        from doubao_input.ui.personal_window import PersonalWindow
        s = Settings(polish_provider="chatgpt", polish_chatgpt_model="small")
        view = PersonalWindow(Mock(), lambda: s, lambda: "marker", Mock(), Mock())
        view.candidates = [("Editor", 3)]
        view.local_button = view.ai_button = view.feedback = Mock()
        with patch("doubao_input.ui.personal_window.PolishClient") as client, \
                patch("doubao_input.ui.personal_window.Thread") as thread, \
                patch("doubao_input.ui.personal_window.GLib.idle_add"):
            client.return_value.polish_chatgpt.return_value = '["Editor"]'
            view._send_candidates()
            thread.call_args.kwargs["target"]()
            client.return_value.polish.assert_not_called()
            call = client.return_value.polish_chatgpt.call_args
            self.assertEqual(json.loads(call.args[0]), [{"term": "Editor", "count": 3}])
            self.assertEqual(call.kwargs["model"], "small")
            self.assertNotIn("api_key", call.kwargs)
