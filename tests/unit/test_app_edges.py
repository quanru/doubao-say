from types import SimpleNamespace
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch
from threading import Thread, get_ident

from doubao_input.app import DoubaoInputApp
from doubao_input.doubao.app_state import AppState, LoginStatus, RecordingState
from doubao_input.doubao.volcengine_asr_client import VolcengineASRClient
from doubao_input.doubao.volcengine_credentials import VolcengineCredentialsStore
from doubao_input.deepgram.asr_client import DeepgramASRClient
from doubao_input.deepgram.credentials import DeepgramCredentialsStore
from doubao_input.result import RecentResult
from doubao_input.personal import PersonalStore
from doubao_input.settings import Settings
from doubao_input.inject.delivery import Delivery
from doubao_input.i18n import set_language


class AppLifecycleEdgesTest(TestCase):
    def test_marketplace_update_shows_omarchy_command_and_skips_installer(self):
        app = SimpleNamespace(_control=Mock(), _overlay=Mock(), _update_installing=False)
        with patch("doubao_input.app_runtime.is_omarchy_git_checkout", return_value=True), patch(
                "doubao_input.app_runtime.Thread") as worker:
            info = SimpleNamespace(version="1.12.0")
            DoubaoInputApp._update_available(app, info)
            DoubaoInputApp._update_status(app, "available")
            DoubaoInputApp._install_update(app, info)
            worker.assert_not_called()
            app._control.set_update.assert_not_called()
            app._overlay.set_update.assert_not_called()
            for call in app._control.set_update_status.call_args_list:
                self.assertIn("omarchy plugin update md.lifeos.doubao-say", call.args[0])
            self.assertEqual(app._control.set_update_status.call_count, 2)

    def test_update_before_settings_are_opened_downloads_and_launches(self):
        self.addCleanup(set_language, "en")
        with tempfile.TemporaryDirectory() as root, patch(
                "doubao_input.app.GLib.unix_signal_add"), patch(
                "doubao_input.app_runtime.prepare_update", return_value=Path(root)), patch(
                "doubao_input.app_runtime.launch_update") as launch, patch(
                "doubao_input.app.GLib.idle_add",
                side_effect=lambda callback, *args: callback(*args)), patch(
                "doubao_input.app_runtime.Thread") as thread:
            app = DoubaoInputApp()
            self.assertIsNone(app._settings_window)
            app._control = Mock()
            app._busy = Mock(return_value=False)
            app._quit = Mock()
            app._control.flush_edits.return_value = True
            info = SimpleNamespace(version="1.6.0")
            DoubaoInputApp._install_update(app, info)
            thread.call_args.kwargs["target"]()
            launch.assert_called_once_with(Path(root))
            app._quit.assert_called_once()
            self.assertFalse(app._update_installing)

    def test_activity_properties_reflect_owned_sessions(self):
        app = SimpleNamespace(
            _delivery=SimpleNamespace(busy=True),
            _setup_session=SimpleNamespace(voice_active=True, microphone_active=False),
        )
        self.assertTrue(DoubaoInputApp._paste_pending.__get__(app))
        self.assertTrue(DoubaoInputApp._preview_testing.__get__(app))
        self.assertFalse(DoubaoInputApp._mic_test_running.__get__(app))

    def test_command_line_builds_once_and_background_reactivation_is_noop(self):
        options = SimpleNamespace(contains=lambda key: key == "background")
        command = SimpleNamespace(get_options_dict=lambda: options)
        app = SimpleNamespace(_setup_done=False, _background=False,
                              _trigger_debug_requested=False, activate=Mock())
        self.assertEqual(DoubaoInputApp._on_command_line(app, None, command), 0)
        self.assertTrue(app._background)
        app.activate.assert_called_once()
        app._setup_done = True
        app.activate.reset_mock()
        self.assertEqual(DoubaoInputApp._on_command_line(app, None, command), 0)
        app.activate.assert_not_called()

    def test_activate_builds_holds_background_and_later_shows_control(self):
        app = SimpleNamespace(_setup_done=False, _background=True, _control=None,
                              _build=Mock(), hold=Mock(), _configure_radio=Mock())
        DoubaoInputApp._on_activate(app, None)
        app._build.assert_called_once()
        app._configure_radio.assert_called_once()
        app.hold.assert_called_once()
        app._control = Mock()
        DoubaoInputApp._on_activate(app, None)
        app._control.show.assert_called_once()

    def test_shutdown_closes_all_owned_resources_and_timers(self):
        tm = SimpleNamespace(audio_capture=Mock(), asr_client=Mock())
        delivery, injector = Mock(), Mock()
        app = SimpleNamespace(
            _escape_timer=1, _escape_guard=Mock(), _tray=Mock(), _tm=tm, _stop_radio_watch=Mock(),
            _setup_session=Mock(), _triggers=Mock(), _delivery=delivery,
            _injector=injector, _polisher=Mock(), _update_checker=Mock(), _update_timer=2,
        )
        with patch("doubao_input.app.GLib.source_remove") as remove:
            DoubaoInputApp._on_shutdown(app, None)
        self.assertEqual([call.args[0] for call in remove.call_args_list], [1, 2])
        tm.audio_capture.stop.assert_called_once()
        tm.asr_client.disconnect.assert_called_once()
        delivery.close.assert_called_once_with(injector.close)
        self.assertIsNone(app._tray)

    def test_update_and_debug_helpers(self):
        session = Mock()
        app = SimpleNamespace(_control=Mock(), _overlay=Mock(), _update_checker=Mock(),
                              _debug_session=session,
                              settings=Settings(doubao_key=100, doubao_modifiers=()))
        info = {"version": "2.0"}
        DoubaoInputApp._update_available(app, info)
        app._control.set_update.assert_called_once_with(info)
        self.assertTrue(DoubaoInputApp._check_updates(app))
        self.assertTrue(DoubaoInputApp._debug_edge(app, 100, True))
        session.edge.assert_called_once_with(True)
        self.assertTrue(DoubaoInputApp._exit_trigger_debug(app))
        session.close.assert_called_once()
        self.assertFalse(DoubaoInputApp._debug_edge(app, 100, True))


class AppDeliveryEdgesTest(TestCase):
    def test_delivery_status_updates_ui_and_notifies_recovery(self):
        for status, notify in (("pending", False), ("failed", True), ("custom", False)):
            with self.subTest(status=status):
                app = SimpleNamespace(recent=RecentResult(text="kept"), _control=Mock(),
                                      _overlay=Mock(), _notify_recovery=Mock())
                DoubaoInputApp._delivery_changed(app, status)
                self.assertEqual(app.recent.status, status)
                if status == "pending":
                    app._overlay.show_result.assert_not_called()
                else:
                    app._overlay.show_result.assert_called_once_with(status)
                self.assertEqual(app._notify_recovery.called, notify)

    def test_submit_rejection_enters_recovery(self):
        app = SimpleNamespace(recent=RecentResult(), _control=Mock(), _overlay=Mock(),
                              _delivery=Mock(), _delivery_changed=Mock(), _remember_input=Mock())
        app._delivery.submit.return_value = False
        DoubaoInputApp._submit_transcript(app, "polished", "target", True, original="raw")
        app._remember_input.assert_called_once_with("raw", "polished", True)
        self.assertEqual(app.recent.text, "polished")
        app._delivery_changed.assert_called_once_with("failed")

    def test_polish_completion_uses_result_or_original(self):
        for result, expected in (("clean", "clean"), ("", "raw")):
            with self.subTest(result=result):
                from tests.unit.test_product import polishing_app
                app = polishing_app(_polisher=Mock(), _polish_context=("raw", "target", True),
                                      _submit_transcript=Mock(), _control=Mock())
                DoubaoInputApp._polish_finished(app, result, "timeout")
                self.assertIsNone(app._polishing.final)
                if result:
                    app._submit_transcript.assert_called_once_with(
                        expected, "target", True, original="raw")
                else:
                    app._submit_transcript.assert_called_once_with(expected, "target", True)

    def test_partial_recovery_preview_and_normal_modes(self):
        preview = SimpleNamespace(_enter_after_paste=True, _preview_testing=True,
                                  _control=Mock())
        DoubaoInputApp._recover_partial(preview, "partial")
        preview._control.set_preview.assert_called_once_with("partial")
        normal = SimpleNamespace(_enter_after_paste=True, _preview_testing=False,
                                 recent=RecentResult(), _control=Mock(), _notify_recovery=Mock())
        DoubaoInputApp._recover_partial(normal, "partial")
        self.assertEqual((normal.recent.text, normal.recent.status), ("partial", "partial"))
        normal._notify_recovery.assert_called_once()

    def test_cancel_input_clears_every_pending_owner(self):
        app = SimpleNamespace(_enter_after_paste=True, _triggers=Mock(), _setup_session=Mock(),
                              _recovery_timer=9, _delivery=Mock(), _polisher=Mock(),
                              _cancel_polish=Mock(), _tm=Mock(), _discard_pending_radio=Mock())
        with patch("doubao_input.app.GLib.source_remove") as remove:
            DoubaoInputApp._cancel_input(app)
        remove.assert_called_once_with(9)
        self.assertIsNone(app._recovery_timer)
        app._triggers.cancel_gesture.assert_called_once()
        app._setup_session.dismiss.assert_called_once()
        app._delivery.cancel.assert_called_once()
        app._cancel_polish.assert_called_once()
        app._tm.handle_cancel.assert_called_once()
        app._discard_pending_radio.assert_called_once()
        self.assertFalse(app._radio_owned)


class AppSetupEdgesTest(TestCase):
    def test_official_provider_builds_noninteractive_backend(self):
        app = SimpleNamespace(settings=Settings(asr_provider="volcengine"),
                              app_state=AppState())
        manager = DoubaoInputApp._new_transcription_manager(app)
        self.addCleanup(manager.asr_client.disconnect)
        self.assertIsInstance(manager.asr_client, VolcengineASRClient)
        self.assertIs(manager.credential_store, VolcengineCredentialsStore)
        self.assertFalse(manager.interactive_auth)
        self.assertFalse(manager.clear_rejected_credentials)

    def test_successful_official_key_probe_restores_readiness(self):
        completed = Mock()
        main_thread = get_ident()
        threads = []
        app = SimpleNamespace(_busy=lambda: False, _asr_probe=None,
                              _sync_recognition_status=Mock(side_effect=lambda: threads.append(get_ident())),
                              _control=Mock())
        app.settings = Settings(asr_provider="volcengine")
        with patch("doubao_input.doubao.volcengine_asr_client.VolcengineASRClient") as client_type, \
             patch("doubao_input.app.GLib.idle_add") as idle_add:
            probe = client_type.return_value
            DoubaoInputApp._test_asr_key(app, "test-key", completed)
            worker = Thread(target=probe.on_open)
            worker.start(); worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
            app._sync_recognition_status.assert_not_called()
            app._control.refresh.assert_not_called()
            completed.assert_not_called()
            callback, *args = idle_add.call_args.args
            callback(*args)
            callback(*args)
        probe.disconnect.assert_called_once_with()
        app._sync_recognition_status.assert_called_once_with()
        app._control.refresh.assert_called_once_with()
        self.assertEqual(threads, [main_thread])
        completed.assert_called_once_with("API key accepted", "")

    def test_old_key_probe_completion_cannot_update_new_provider(self):
        app = SimpleNamespace(_busy=lambda: False, _asr_probe=None,
                              _sync_recognition_status=Mock(), _control=Mock(),
                              settings=Settings(asr_provider="volcengine"))
        completed = Mock()
        with patch("doubao_input.doubao.volcengine_asr_client.VolcengineASRClient"), \
             patch("doubao_input.app.GLib.idle_add") as idle:
            DoubaoInputApp._test_asr_key(app, "synthetic-key", completed)
            app._asr_probe.on_open()
            app._asr_probe = None
            callback, *args = idle.call_args.args
            callback(*args)
        completed.assert_not_called()
        app._control.refresh.assert_not_called()

    def test_running_probe_blocks_second_window_without_cancelling_first(self):
        probe = Mock()
        app = SimpleNamespace(_asr_probe=probe)
        app._busy = lambda: DoubaoInputApp._busy(app)
        with self.assertRaises(ValueError):
            DoubaoInputApp._test_asr_key(app, "synthetic-key", Mock())
        self.assertIs(app._asr_probe, probe)
        probe.disconnect.assert_not_called()

    def test_probe_start_failure_releases_busy_state(self):
        app = SimpleNamespace(_busy=lambda: False, _asr_probe=None,
                              settings=Settings(asr_provider="volcengine"))
        with patch("doubao_input.doubao.volcengine_asr_client.VolcengineASRClient") as client_type:
            probe = client_type.return_value
            probe.connect.side_effect = OSError("synthetic connection failure")
            with self.assertRaises(OSError):
                DoubaoInputApp._test_asr_key(app, "synthetic-key", Mock())
        self.assertIsNone(app._asr_probe)
        probe.disconnect.assert_called_once_with()

    def test_provider_change_flushes_both_windows_before_changing_owner(self):
        for saved in (False, True):
            with self.subTest(saved=saved):
                previous = Settings(asr_provider="volcengine")
                app = SimpleNamespace(settings=previous, _busy=lambda: False,
                                      _triggers=SimpleNamespace(busy=False),
                                      _control=Mock(), _settings_window=Mock(),
                                      _configure_recognition_backend=Mock(),
                                      _sync_recognition_status=Mock(), _setup_session=Mock(), _configure_radio=Mock())
                owners = []
                def flush():
                    owners.append(app.settings.asr_provider)
                    return saved
                app._control._flush_asr_key.side_effect = flush
                app._settings_window._flush_asr_key.side_effect = flush
                with patch("doubao_input.app_runtime.apply_preferences") as apply:
                    if saved:
                        DoubaoInputApp.apply_settings(app, Settings(asr_provider="deepgram"))
                        self.assertEqual(owners, ["volcengine", "volcengine"])
                        self.assertEqual(app.settings.asr_provider, "deepgram")
                        apply.assert_called_once()
                    else:
                        with self.assertRaises(ValueError):
                            DoubaoInputApp.apply_settings(app, Settings(asr_provider="deepgram"))
                        self.assertIs(app.settings, previous)
                        apply.assert_not_called()

    def test_deepgram_provider_builds_api_key_backend(self):
        app = SimpleNamespace(settings=Settings(asr_provider="deepgram"),
                              app_state=AppState())
        manager = DoubaoInputApp._new_transcription_manager(app)
        self.addCleanup(manager.asr_client.disconnect)
        self.assertIsInstance(manager.asr_client, DeepgramASRClient)
        self.assertIs(manager.credential_store, DeepgramCredentialsStore)
        self.assertFalse(manager.interactive_auth)

    def test_microphone_selection_uses_normal_settings_pipeline(self):
        app = SimpleNamespace(settings=Settings(microphone=""), apply_settings=Mock())
        DoubaoInputApp._apply_microphone(app, "desk-mic")
        saved = app.apply_settings.call_args.args[0]
        self.assertEqual(saved.microphone, "desk-mic")

    def test_onboarding_provider_selection_uses_normal_settings_pipeline(self):
        app = SimpleNamespace(settings=Settings(asr_provider="doubao"),
                              apply_settings=Mock())
        DoubaoInputApp._apply_asr_provider(app, "volcengine")
        saved = app.apply_settings.call_args.args[0]
        self.assertEqual(saved.asr_provider, "volcengine")

    def test_summary_contains_only_user_facing_state(self):
        app = SimpleNamespace(settings=Settings(doubao_key=100, microphone="desk-mic"),
                              recent=RecentResult(text="result", status="failed"))
        summary = DoubaoInputApp._summary(app)
        self.assertEqual(summary["microphone"], "desk-mic")
        self.assertEqual(summary["microphone_id"], "desk-mic")
        self.assertFalse(summary["microphone_ok"])
        self.assertFalse(summary["voice_test_ok"])
        self.assertEqual(summary["result"], "result")
        self.assertEqual(summary["status"], "failed")

    def test_complete_setup_enforces_login_and_hardware_checks(self):
        control = Mock()
        app = SimpleNamespace(app_state=SimpleNamespace(login_status=LoginStatus.NOT_LOGGED_IN),
                              _control=control, _setup_session=SimpleNamespace(
                                  microphone_ok=False, voice_ok=False), settings=Settings(),
                              apply_settings=Mock())
        DoubaoInputApp._complete_setup(app)
        control.set_feedback.assert_called_once()
        app.app_state.login_status = LoginStatus.LOGGED_IN
        control.reset_mock()
        DoubaoInputApp._complete_setup(app)
        message = control.set_feedback.call_args.args[0]
        self.assertIn("microphone", message)
        self.assertIn("voice", message)
        app._setup_session.microphone_ok = app._setup_session.voice_ok = True
        DoubaoInputApp._complete_setup(app)
        app.apply_settings.assert_called_once()
        control.hide.assert_called_once()

    def test_completed_setup_button_only_hides_window(self):
        control = Mock()
        app = SimpleNamespace(app_state=SimpleNamespace(login_status=LoginStatus.LOGGED_IN),
                              _control=control, settings=Settings(onboarding_complete=True))
        DoubaoInputApp._complete_setup(app)
        control.hide.assert_called_once_with()

    def test_sync_escape_tracks_recording_delivery_polish_and_retry(self):
        guard = Mock()
        app = SimpleNamespace(_escape_guard=guard,
                              app_state=SimpleNamespace(recording_state=RecordingState.IDLE),
                              _paste_pending=False, _polisher=SimpleNamespace(busy=False),
                              _recovery_timer=None)
        self.assertTrue(DoubaoInputApp._sync_escape(app))
        guard.sync.assert_called_once_with(False)
        app._recovery_timer = 4
        DoubaoInputApp._sync_escape(app)
        guard.sync.assert_called_with(True)

    def test_quit_closes_input_owners(self):
        injector = Mock()
        app = SimpleNamespace(_login_attempt=object(), _cancel_input=Mock(), _triggers=Mock(),
                              _delivery=Mock(), _injector=injector, _personal_window=Mock(), quit=Mock())
        DoubaoInputApp._quit(app)
        self.assertIsNone(app._login_attempt)
        app._cancel_input.assert_called_once()
        app._personal_window.close.assert_called_once()
        app._triggers.close.assert_called_once()
        app._delivery.close.assert_called_once_with(injector.close)
        app.quit.assert_called_once()


class PersonalHistoryDeliveryTest(TestCase):
    def test_standalone_enter_preserves_failed_history_and_word_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            store = PersonalStore(Path(temp) / "personal.sqlite3")
            identifier = store.record("Synthetic synthetic", "Synthetic synthetic", True, "target_changed")
            app = SimpleNamespace(_personal_store=store, _history_id=identifier,
                                  recent=RecentResult(text="Synthetic synthetic", status="target_changed"),
                                  _control=Mock(), _overlay=Mock())
            app._enter_changed = lambda status: DoubaoInputApp._enter_changed(app, status)
            app._delivery = Delivery(lambda ms, cb: cb(), lambda: "target", Mock(return_value=True),
                                     Mock(return_value=True),
                                     lambda status: DoubaoInputApp._delivery_changed(app, status),
                                     SimpleNamespace(submit=lambda work, done: done(work())))
            with patch("doubao_input.app_voice.focused_target", return_value="target"):
                DoubaoInputApp._send_enter(app)
            self.assertEqual(store.history()[0]["status"], "target_changed")
            self.assertEqual(app.recent.status, "target_changed")
            self.assertEqual(store.candidates(), [])
            app._control.set_result.assert_not_called()

    def test_delivery_attempt_records_once_then_updates_status_without_duplicate_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            store = PersonalStore(Path(temp) / "personal.sqlite3")
            app = SimpleNamespace(_personal_store=store, _history_id=None, recent=RecentResult(),
                                  _control=Mock(), _overlay=Mock(), _delivery=Mock(), _notify_recovery=Mock())
            app._remember_input = lambda *args: DoubaoInputApp._remember_input(app, *args)
            app._delivery_changed = lambda status: DoubaoInputApp._delivery_changed(app, status)
            app._delivery.submit.return_value = False
            DoubaoInputApp._submit_transcript(app, "Midscene", "target", original="Midjourney")
            self.assertEqual(store.history()[0]["status"], "failed")
            app._delivery.submit.return_value = True
            DoubaoInputApp._submit_transcript(app, "Midscene", "target", original="Midjourney")
            app._delivery_changed("pending"); app._delivery_changed("attempted")
            rows = store.history()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["original"], "Midjourney")
            self.assertEqual(rows[0]["status"], "attempted")
            self.assertEqual(rows[1]["status"], "failed")
