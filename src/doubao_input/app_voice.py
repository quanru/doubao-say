"""Voice delivery and polishing lifecycle."""
from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib  # type: ignore

from doubao_input.doubao.app_state import LoginStatus, RecordingState
from doubao_input.inject.target import focused_target
from doubao_input.i18n import tr
from doubao_input.settings import merge_polishing
from doubao_input.polish import ApiKeyStore, selected_credential
from doubao_input.recognition_providers import recognition_provider

logger = logging.getLogger(__name__)



class VoiceMixin:
    def _retry_saved_recognition(self):
        # A server-side grant or balance can recover without changing the key.
        # Retry only after the user closes the persistent error and presses the
        # trigger again; missing credentials still require Settings.
        if (self.app_state.login_status != LoginStatus.LOGGED_IN
                and recognition_provider(self.settings.asr_provider).uses_api_key
                and self._recognition_ready()):
            self.app_state.login_status = LoginStatus.LOGGED_IN

    def _voice_start(self):
        if self._overlay.error_visible:
            return
        if self._polishing.finalizing and self._polisher.busy:
            self._cancel_polish(use_original=True)
            return
        if self._mic_test_running or self._triggers.capturing or self._recovery_timer:
            return
        if self.app_state.recording_state == RecordingState.IDLE and not self._paste_pending:
            self._discard_pending_radio()
            self._radio_owned = False
            self._radio_display_only = False
            self._retry_saved_recognition()
            if not self._preview_testing:
                self._setup_session.dismiss()
            self._enter_after_paste = False
            self._target = None if self._preview_testing else focused_target()
            self._reset_prepolish()
            self._tm.handle_toggle()


    def _voice_prime(self):
        if (not self._overlay.error_visible and not self._mic_test_running and not self._triggers.capturing
                and not self._recovery_timer and not self._paste_pending
                and not self._polishing.finalizing):
            self._retry_saved_recognition()
            self._tm.prime_recording()


    def _voice_stop(self):
        if self._polishing.finalizing and self._polisher.busy:
            self._cancel_polish(use_original=True)
            return
        if self.app_state.recording_state in (RecordingState.STARTING, RecordingState.RECORDING):
            self._tm.handle_toggle()


    def _voice_toggle(self):
        if self._overlay.error_visible:
            return
        if self.app_state.recording_state == RecordingState.IDLE:
            self._voice_start()
        else:
            self._voice_stop()


    def _voice_enter(self):
        if self._overlay.error_visible:
            return
        if self._mic_test_running or self._triggers.capturing or self._recovery_timer:
            return
        if self._preview_testing:
            self._voice_stop()
            return
        if self._polishing.finalizing and self._polisher.busy:
            self._cancel_polish(use_original=True, send_enter=True)
            return
        if self._paste_pending:
            self._delivery.request_enter()
        elif self.app_state.recording_state == RecordingState.IDLE:
            self._send_enter()
        else:
            self._enter_after_paste = True
            self._voice_stop()


    def _send_enter(self):
        self._delivery.submit_enter(focused_target(), changed=self._enter_changed)
        return GLib.SOURCE_REMOVE


    def _enter_changed(self, status):
        messages = {
            "pending": tr("Sending Enter…", "正在发送回车…"),
            "attempted": tr("Enter sent.", "已发送回车。"),
            "cancelled": tr("Enter cancelled.", "已取消回车。"),
        }
        self._control.set_feedback(messages.get(status, tr(
            "Enter not sent; check the target field.", "未发送回车，请检查目标输入框。")))


    def _empty_complete(self):
        if self._preview_testing:
            self._setup_session.complete_voice("")
            self._control.refresh()
            return
        self._enter_after_paste = False
        self._control.set_feedback(tr("No speech recognized. Nothing was sent.", "没有识别到语音，未发送任何内容。"))


    def _hide_recording_overlay(self):
        # Transcription resets to IDLE immediately after handing us the final
        # text. Keep the same single overlay visible while the network polish
        # is still running instead of making that phase look like a hang.
        if (not self._polishing.finalizing and not self._paste_pending
                and not self._overlay.result_visible and not getattr(self, "_radio_pending", None)):
            self._overlay.hide()


    def _prepare_audio_review(self, client, external):
        self.recent.reset_review()
        if not external and self.recent.review_enabled and hasattr(client, "enable_review"):
            client.enable_review()

    def _do_paste(self, text: str) -> None:
        if self._setup_session.complete_voice(text):
            self._control.refresh()
            return
        client = getattr(getattr(self, "_tm", None), "asr_client", None)
        if hasattr(client, "audio_snapshot") and not self._tm._external:
            received, sent, audio = client.audio_snapshot()
            self.recent.audio_counts = (self._tm.captured_bytes, sent)
            if self.recent.review_enabled and self._tm.captured_bytes == received == sent:
                self.recent.audio = audio
        latency = getattr(self, "_input_latency", None)
        if latency:
            latency.mark("asr")
        text = text.strip()
        if not text:
            return
        send_enter, self._enter_after_paste = self._enter_after_paste, False
        if self.settings.polish_enabled:
            self._cancel_prepolish_timer()
            result = self._polishing.cached(text)
            if result:
                success = self._polishing.outcome == "success"
                if latency:
                    latency.values["preview"] = int(success)
                self._reset_prepolish(cancel_request=False)
                if success:
                    self._submit_transcript(result, self._target, send_enter, original=text)
                else:
                    self._submit_transcript(text, self._target, send_enter)
                return
            api_key = self._polish_key()
            if api_key:
                self.recent.keep(text, "polishing")
                self._control.set_result(text, tr("Polishing… press the trigger to use the original",
                                                  "正在润色…再次按快捷键可直接使用原文"))
                self._overlay.show_polishing(text)
                if self._polishing.prepare_final(text, self._target, send_enter, self._polisher.busy):
                    return
                # Stale previews have a separate executor and cannot delay final delivery.
                self._polisher.cancel()
                logger.info("Starting final polish request")
                self._polisher.start(text, self.settings, api_key, self._polish_finished,
                                     progress=self._polish_progress)
                return
            self._control.set_feedback(tr("Polishing is enabled but no API key is saved; using the original text.",
                                          "润色已开启但没有保存 API Key，本次使用原文。"))
        self._submit_transcript(text, self._target, send_enter)


    def _submit_transcript(self, text, target, send_enter=False, *, original=None):
        latency = getattr(self, "_input_latency", None)
        if latency:
            latency.mark("polish")
        self._remember_input(original if original is not None else text, text, original is not None)
        self.recent.keep(text)
        self.recent.original = original or text
        self.recent.delivered = self.recent.text
        self.recent.history_id = getattr(self, "_history_id", None)
        if getattr(self, "_radio_display_only", False):
            self._radio_display_only = False
            self._control.set_result(text, tr("Radio transcript · copy when ready", "对讲机转写 · 可手动复制"))
            if not getattr(self, "_radio_pending", None):
                self._overlay.hide()
            return
        self._control.set_result(self.recent.text, tr("Ready to input", "准备输入"))
        self._overlay.set_status(
            tr("Polished · Sending text…", "润色完成 · 正在输入…") if original
            else tr("Sending text…", "正在输入…"))
        # Never hide/restore an arbitrary foreground settings window to force input.
        # A missing or changed target keeps the text in recovery instead.
        if not self._delivery.submit(text, target, send_enter):
            logger.warning("Delivery rejected before it could start")
            self._delivery_changed("failed")


    def _polish_finished(self, result, error):
        self._polisher.context.clear()
        context = self._polishing.take_final()
        if not context:
            return
        original, target, send_enter = context
        if result:
            logger.info("Final polish completed; submitting delivery")
            self._submit_transcript(result, target, send_enter, original=original)
        else:
            logger.warning("Final polish failed or timed out; using original text")
            self._control.set_feedback(error + tr("; using the original text.", "；本次使用原文。"))
            self._submit_transcript(original, target, send_enter)


    def _polish_progress(self, text):
        if not text:
            return
        if self._polishing.finalizing:
            self._overlay.set_text(text)
        elif self._polishing.previewing and self.app_state.is_recording:
            self._overlay.set_text(text)


    def _recording_text_updated(self, text):
        text = text.strip()
        if self._polishing.previewing and text == self._polishing.inflight:
            return
        if self._polishing.cached(text):
            return
        self._overlay.set_status(tr("Listening…", "正在聆听…"))
        self._overlay.set_text(text)


    def _cancel_polish(self, *, use_original=False, send_enter=False):
        context = self._polishing.take_final()
        self._polisher.cancel()
        self._polisher.context.clear()
        if not getattr(self, "_radio_pending", None):
            self._overlay.hide()
        if use_original and context:
            original, target, pending_enter = context
            self._submit_transcript(original, target, send_enter or pending_enter)
            self._control.set_feedback(tr("Polishing cancelled; original text used.",
                                          "已停止润色并使用原文。"))


    def _delivery_changed(self, status):
        store = getattr(self, "_personal_store", None)
        if store and status != "pending":
            try:
                latency = getattr(self, "_input_latency", None)
                if latency:
                    latency.mark("delivery")
                store.finish_input(self._history_id, status, latency.values if latency else None)
            except Exception:
                logger.warning("Could not update local input history")
        diagnostics = getattr(self, "_diagnostics", None)
        if diagnostics:
            diagnostics.add("delivery_pending" if status == "pending"
                            else "delivery_finished")
        self.recent.status = status
        personal = getattr(self, "_personal_window", None)
        if status in ("sent", "attempted") and personal and personal.auto_hotwords.get_active():
            personal.refresh_hotwords()
        messages = {
            "pending": tr("Sending text…", "正在输入…"),
            "attempted": tr("Input sent. Copy or retry from Dictation history → Recent text.", "已发送输入操作，可在「听写历史 → 最近文字」复制或重试。"),
            "copied": tr("Text copied to clipboard. Paste it when ready.", "文字已复制到剪贴板，可手动粘贴。"),
            "target_changed": tr("Target changed or unavailable. Text kept; choose a target and retry.", "目标窗口已变化或无法确认。文字已保留，请选择目标后重试。"),
            "failed": tr("Input failed. Your text is kept here; some may already have been entered. For direct typing, check wtype and desktop support.", "输入失败，文字已保留；可能已有部分文字输入。使用直接输入时，请检查 wtype 和桌面支持。"),
            "enter_skipped": tr("Input attempted; Enter skipped because the target changed or input failed.", "已尝试输入；因目标变化或输入失败，未发送回车。"),
            "cancelled": tr("Input cancelled. Text already entered cannot be withdrawn.", "已取消输入，已输入的文字无法撤回。"),
        }
        self._control.set_result(self.recent.text, messages.get(status, status))
        self._control.set_feedback(messages.get(status, status))
        if status != "pending" and not getattr(self, "_radio_pending", None):
            self._overlay.show_result(status)
        if status == "copied":
            notice = Gio.Notification.new(tr("Doubao Say", "豆包说"))
            notice.set_body(messages[status])
            self.send_notification("input-copied", notice)
        if status in ("target_changed", "failed", "enter_skipped"):
            self._notify_recovery()


    def _copy_after_input(self, text):
        if not self.settings.copy_after_input:
            return
        from gi.repository import Gdk
        try:
            Gdk.Display.get_default().get_clipboard().set(text)
        except Exception:
            logger.warning("Could not copy delivered text to clipboard")
            self._notify_recovery()
            return
        notice = Gio.Notification.new(tr("Doubao Say", "豆包说"))
        notice.set_body(tr("Copied to clipboard. Ready to paste.", "已复制到剪贴板，可以直接粘贴。"))
        notice.set_default_action("app.open-recent")
        self.send_notification("input-copied", notice)
        if self._clipboard_notice_timer:
            GLib.source_remove(self._clipboard_notice_timer)
        def dismiss():
            self._clipboard_notice_timer = None
            self.withdraw_notification("input-copied")
            return False
        self._clipboard_notice_timer = GLib.timeout_add(2500, dismiss)


    def _notify_recovery(self):
        notice = Gio.Notification.new(tr("Doubao Say", "豆包说"))
        notice.set_body(tr("Your text is kept in the app. Open Doubao Say to copy or retry.",
                           "文字已保留在应用中，打开豆包说即可复制或重试。"))
        notice.set_default_action("app.open-recent")
        self.send_notification("input-recovery", notice)


    def _recover_partial(self, text):
        self._enter_after_paste = False
        if self._preview_testing:
            self._control.set_preview(text)
            return
        self.recent.keep(text, "partial")
        self._control.set_result(self.recent.text, tr("Incomplete recognition — not pasted", "识别未完成，未粘贴"))
        self._notify_recovery()


    def _copy_recent(self):
        if self.recent.text:
            from gi.repository import Gdk
            Gdk.Display.get_default().get_clipboard().set(self.recent.text)
            self._control.set_feedback(tr("Copied. Clipboard contents remain until replaced.", "已复制；剪贴板内容会保留到被替换。"))


    def _clear_recent(self):
        self._cancel_input()
        self.recent.clear()
        self._control.set_result("", tr("Cleared from app memory; system clipboard is unchanged.", "已清除应用内文字，系统剪贴板不变。"))


    def _retry_recent(self):
        if self._busy() or not self.recent.text:
            self._control.set_feedback(tr("Finish the current operation first.", "请先结束当前操作。"))
            return
        self._control.set_feedback(tr("Choose your target text field within 3 seconds. No Enter will be sent.", "请在三秒内点击目标输入框，本次不会发送回车。"))
        text = self.recent.text
        def retry():
            self._recovery_timer = None
            self._input_latency.reset()
            self._remember_input(text, text, False)
            self._delivery.submit(text, focused_target())
            return False
        self._recovery_timer = GLib.timeout_add(3000, retry)


    def _cancel_input(self):
        self._discard_pending_radio()
        self._radio_owned = False
        self._enter_after_paste = False
        if self._triggers:
            self._triggers.cancel_gesture()
        if self._setup_session:
            self._setup_session.dismiss()
        if self._recovery_timer:
            GLib.source_remove(self._recovery_timer)
            self._recovery_timer = None
        if self._delivery:
            self._delivery.cancel()
        if self._polisher:
            self._cancel_polish()
        if self._tm:
            self._tm.handle_cancel()


    def _busy(self):
        return (bool(getattr(self, "_asr_probe", None)) or self.app_state.recording_state != RecordingState.IDLE or self._mic_test_running
                or self._paste_pending or (self._triggers is not None and self._triggers.capturing)
                or self._recovery_timer is not None
                or bool(self._polisher and self._polisher.busy))


    def _save_polish(self, settings, api_key=None):
        # PolishSettings can outlive other UI changes and hold a stale full
        # Settings snapshot. Merge only its fields into the current settings so
        # a delayed polish save cannot revert the trigger key or other options.
        settings = merge_polishing(self.settings, settings)
        settings.validate()
        base_url = settings.polish_base_url
        previous_key = ApiKeyStore.load(base_url)
        effective_key = api_key or previous_key
        if settings.polish_provider == "chatgpt":
            from doubao_input.chatgpt import chatgpt_client
            if settings.polish_enabled and (not chatgpt_client().ready() or not settings.polish_chatgpt_model):
                raise ValueError(tr("Connect ChatGPT and select a model before enabling polishing.",
                                    "请先连接 ChatGPT 并选择模型，再启用润色。"))
        elif settings.polish_enabled and not effective_key:
            raise ValueError(tr("Enter an API key before enabling polishing.",
                                "开启润色前请填写 API Key。"))
        if api_key:
            ApiKeyStore.save(api_key, base_url)
        try:
            self.apply_settings(settings)
        except Exception:
            if api_key and previous_key:
                ApiKeyStore.save(previous_key, base_url)
            elif api_key:
                ApiKeyStore.clear(base_url)
            raise


    def _test_polish(self, settings, api_key, completed):
        settings.validate()
        key = selected_credential(settings, api_key)
        if not key:
            raise ValueError(tr("Configure the selected service first.", "请先配置所选服务。"))
        if self._busy():
            raise ValueError(tr("Finish the current operation first.", "请先结束当前操作。"))
        self._polisher.start(tr("Um, I think, I think this is a test.", "嗯，我觉得，就是说，这是一个测试。"),
                             settings, key, completed, probe=True)


    def _polish_key(self):
        try:
            return selected_credential(self.settings)
        except (OSError, ValueError):
            logger.exception("Could not read polishing API key")
            return ""


    def _polish_has_key(self):
        return bool(self._polish_key())


    def _on_audio_rms(self, rms):
        self._overlay.push_rms(rms)
        speaking = self._tm.levels.observe(rms)
        if speaking != self._rms_speaking:
            self._rms_speaking = speaking
            GLib.idle_add(self._prepolish_speech_changed, speaking)


    def _prepolish_text_changed(self, _state, text):
        if not self.settings.polish_enabled or not self.app_state.is_recording:
            return
        text = text.strip()
        if self._polishing.invalidate(text) and self._polishing.previewing:
            self._polisher.cancel()
            self._polishing.abandon()
        if not self._rms_speaking and text:
            self._arm_prepolish()


    def _prepolish_speech_changed(self, speaking):
        if not self.settings.polish_enabled or not self.app_state.is_recording:
            return False
        if speaking:
            self._cancel_prepolish_timer()
            # RMS includes breathing and room noise. Only a changed ASR
            # transcript invalidates work; otherwise the same text gets
            # repeatedly cancelled and submitted again.
        elif self.app_state.transcription_text.strip():
            self._arm_prepolish()
        return False


    def _arm_prepolish(self):
        self._polishing.arm(self._start_prepolish)


    def _cancel_prepolish_timer(self):
        self._polishing.cancel_timer()


    def _start_prepolish(self):
        text = self.app_state.transcription_text.strip()
        key = self._polish_key()
        if (self._preview_testing or not text or not key or self._rms_speaking or not self.app_state.is_recording
                or self._polisher.busy):
            return False
        if text == self._polishing.snapshot:
            return False
        self._polishing.begin(text)
        logger.info("Starting speculative polish request")
        self._overlay.set_status(tr("Polishing preview · still listening", "预润色中 · 仍在聆听"))
        self._overlay.set_text(text)
        self._polisher.start(text, self.settings, key, self._prepolish_finished,
                             speculative=True, progress=self._polish_progress)
        return False


    def _prepolish_finished(self, result, error):
        if self._polishing.finalizing:
            self._polish_finished(result, error)
            return
        snapshot = self._polishing.inflight
        if (snapshot and snapshot == self.app_state.transcription_text.strip()
                and self.app_state.is_recording):
            self._polishing.finish(snapshot, result, error)
            if not result:
                self._control.set_feedback(tr("Polishing unavailable; using original text.", "润色未完成，本次使用原文。"))
            self._overlay.set_status(tr("Preview ready · finish recording to paste", "预览就绪 · 结束录音后上屏"))
            self._overlay.set_text(result or snapshot)
        else:
            self._polishing.abandon()


    def _reset_prepolish(self, *, cancel_request=True):
        self._cancel_prepolish_timer()
        if cancel_request and self._polishing.previewing and self._polisher:
            self._polisher.cancel()
        self._polishing.reset()
