"""Guided setup and safe voice-engine rehearsal, separate from target injection."""
from gi.repository import Gio, GLib, Gtk, Pango
from pathlib import Path
from doubao_input.doubao.app_state import LoginStatus, RecordingState
from doubao_input.doubao.devices import microphones
from doubao_input.i18n import tr
from doubao_input.ui.setup_actions import SetupActions
from doubao_input.ui.trigger_picker import TriggerPicker
from doubao_input.ui.microphones import MicrophoneScan, choices, populate
from doubao_input.ui.style import apply_window_style, feedback_label
from doubao_input.ui.asr_test import start_probe, finish_probe
from doubao_input.product import VERSION
from doubao_input.settings import ASR_PROVIDERS
from doubao_input.recognition_providers import (
    recognition_provider,
    recognition_providers,
)


class ControlWindow:
    def __init__(self, app_state, on_login_clicked, on_quit_clicked,
                 on_check_mic_clicked, app=None, *, actions: SetupActions):
        self._app_state = app_state
        self._app = app
        self._on_login = on_login_clicked
        self._on_quit = on_quit_clicked
        self._on_mic = on_check_mic_clicked
        self._actions = actions
        self._window = None
        self._scroll = None
        self._stack = None
        self._pages = []
        self._page_titles = {}
        self._page_headings = {}
        self._page_bodies = {}
        self._back_button = None
        self._step_label = None
        self._next_button = None
        self._feedback = None
        self._progress = None
        self._preview = None
        self._voice_button = None
        self._account_status = None
        self._login_button = None
        self._asr_provider = None
        self._changing_asr_provider = False
        self._asr_details = None
        self._asr_help = None
        self._asr_key = None
        self._asr_key_save_source = 0
        self._asr_test_button = None
        self._asr_status = None
        self._asr_testing = False
        self._trigger_picker = None
        self._microphone = None
        self._microphone_sources = []
        self._changing_microphone = False
        self._start_button = None
        self._update_button = None
        self._update_info = None
        app_state.connect("login-status-changed", self._refresh)
        app_state.connect("recording-state-changed", self._refresh)
        app_state.connect("error-message-changed", self._error)
        app_state.connect("transcription-text-changed", self._transcript)

    def show(self):
        self._ensure_window()
        self._window.present()
        self._refresh()

    def hide(self):
        picker = getattr(self, "_trigger_picker", None)
        if picker:
            picker.cancel()
        if self._actions.is_preview_testing():
            self._actions.cancel_preview()
        flush = getattr(self, "_flush_asr_key", None)
        if flush and not flush():
            return
        if self._window:
            self._window.set_visible(False)

    @property
    def window(self):
        return self._window

    @property
    def is_visible(self):
        return bool(self._window and self._window.get_visible())

    def restore(self):
        if self._window:
            self._window.set_visible(True)
            self._refresh()

    def refresh(self):
        self._refresh()

    def set_result(self, text, status):
        personal = getattr(self._app, "_personal_window", None)
        if personal:
            personal.set_recent(text, status)

    def set_update(self, info):
        self._update_info = info
        if info is None:
            if self._update_button:
                self._update_button.set_label(tr("Check updates", "检查更新"))
            return
        if self._update_button:
            self._update_button.set_label(tr(f"Update {info.version}", f"更新 {info.version}"))
            self._update_button.set_tooltip_text(tr(
                f"Doubao Say {info.version} is available. Current version: {VERSION}. Click to download and restart.",
                f"豆包说 {info.version} 已发布，当前版本为 {VERSION}。点击下载并重启。"))
            self._update_button.set_visible(True)

    def advance_after_login(self):
        """Continue after recognition credentials are ready without recording."""
        self._ensure_window()
        self._set_page("microphone", forward=True)
        self.show()

    def destroy(self):
        flush = getattr(self, "_flush_asr_key", None)
        if flush:
            flush()
        if self._window:
            self._window.destroy()
            self._window = None
            self._update_button = None

    def set_feedback(self, text):
        if self._feedback:
            self._feedback.set_text(text)

    def set_preview(self, text):
        if self._preview:
            self._preview.get_buffer().set_text(text)
            self._preview_scroll.set_visible(bool(text))

    def _error(self, _state, message):
        if message:
            self.set_feedback(message)

    def _transcript(self, _state, text):
        if self._actions.is_preview_testing():
            self.set_preview(text)

    def _refresh(self, *event):
        if self._window is None or self._progress is None or (event and not self.is_visible):
            return
        logged_in = self._app_state.login_status == LoginStatus.LOGGED_IN
        summary = self._actions.summary()
        provider = recognition_provider(summary.get("asr_provider", "doubao"))
        uses_api_key = provider.uses_api_key
        self._sync_asr_controls()
        if self._page_headings:
            self._page_titles["account"] = (tr("Recognition", "语音识别")
                                            if uses_api_key else tr("Sign in", "登录"))
            self._page_headings["account"].set_text(provider.setup_heading)
            self._page_bodies["account"].set_text(provider.setup_body)
        if self._account_status:
            self._changing_asr_provider = True
            try:
                self._asr_provider.set_selected(ASR_PROVIDERS.index(
                    summary.get("asr_provider", "doubao")))
            finally:
                self._changing_asr_provider = False
            if uses_api_key:
                self._account_status.set_text(tr("API key saved", "密钥已保存") if logged_in else "")
                self._login_button.set_visible(False)
            else:
                self._account_status.set_text(tr("Signed in", "已登录") if logged_in else
                                              tr("Not signed in", "尚未登录"))
                self._login_button.set_label(tr("Sign in again / change account", "重新登录或更换账号") if logged_in else
                                             tr("Open Doubao sign-in", "打开豆包登录"))
                if logged_in:
                    self._login_button.remove_css_class("suggested-action")
                else:
                    self._login_button.add_css_class("suggested-action")
                self._login_button.set_visible(True)
            self._asr_details.set_visible(uses_api_key)
            if self._asr_help:
                self._asr_help.set_text(provider.credential_help)
        state = self._app_state.recording_state
        if self._trigger_picker:
            self._trigger_picker.sync(summary.get("key_code", 464), summary.get("key_modifiers", ()))
        if self._microphone:
            microphone_id = summary.get("microphone_id", "")
            keys = [key for key, _ in self._microphone_sources]
            if microphone_id not in keys:
                self._refresh_microphones(self._microphone_sources[1:])
            else:
                self._changing_microphone = True
                try:
                    self._microphone.set_selected(keys.index(microphone_id))
                finally:
                    self._changing_microphone = False
        testing = self._actions.is_preview_testing()
        checking = summary.get("microphone_active", False)
        self._mic_button.set_sensitive(not checking and not testing)
        if summary.get("microphone_ok"):
            self._mic_button.remove_css_class("suggested-action")
        else:
            self._mic_button.add_css_class("suggested-action")
        self._mic_button.set_label(
            tr("Listening…", "正在检测…") if checking else
            tr("Check again", "重新检查") if summary.get("microphone_ok") else
            tr("Check microphone · 3 seconds", "检查麦克风 · 3 秒"))
        self._microphone.set_sensitive(not checking)
        self._missing_mic.set_visible(logged_in and not testing and
                                      not summary.get("onboarding_complete") and
                                      not summary.get("microphone_ok"))
        self._voice_button.set_label(tr("Finish & check result", "结束并查看结果") if testing and state != RecordingState.IDLE
                                     else tr("Start voice test", "开始语音测试"))
        self._voice_button.set_sensitive(logged_in and state != RecordingState.STOPPING)
        self._cancel_button.set_visible(testing and state != RecordingState.IDLE)
        if self._start_button:
            ready = (summary.get("onboarding_complete") or
                     (summary.get("microphone_ok") and summary.get("voice_test_ok")
                      and summary.get("key_code")))
            self._start_button.set_sensitive(bool(logged_in and ready and not testing))
            if ready and not testing:
                self._voice_button.remove_css_class("suggested-action")
            else:
                self._voice_button.add_css_class("suggested-action")
        self._sync_navigation(summary)

    def _build_navigation(self):
        navigation = Gtk.CenterBox()
        navigation.add_css_class("step-navigation")

        previous = tr("Previous step", "上一步")
        self._back_button = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        self._back_button.set_valign(Gtk.Align.CENTER)
        self._back_button.set_tooltip_text(previous)
        self._back_button.update_property([Gtk.AccessibleProperty.LABEL], [previous])
        self._back_button.connect("clicked", self._go_previous)
        navigation.set_start_widget(self._back_button)

        step = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, valign=Gtk.Align.CENTER)
        title = Gtk.Box(spacing=9, halign=Gtk.Align.CENTER)
        self._counter = Gtk.Label()
        self._counter.add_css_class("step-count")
        self._step_label = Gtk.Label(wrap=True)
        self._step_label.add_css_class("step-current")
        title.append(self._counter)
        title.append(self._step_label)
        step.append(title)
        self._progress = Gtk.LevelBar(mode=Gtk.LevelBarMode.DISCRETE, halign=Gtk.Align.CENTER)
        self._progress.update_property([Gtk.AccessibleProperty.LABEL], [tr("Setup progress", "设置进度")])
        step.append(self._progress)
        navigation.set_center_widget(step)

        forward = Gtk.Box(spacing=6)
        forward.append(Gtk.Label(label=tr("Next", "继续")))
        forward.append(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        self._next_button = Gtk.Button(child=forward, valign=Gtk.Align.CENTER)
        self._next_button.add_css_class("step-next")
        self._next_button.set_tooltip_text(tr("Next step", "下一步"))
        self._next_button.connect("clicked", self._go_next)
        navigation.set_end_widget(self._next_button)
        return navigation

    def _ensure_window(self):
        if self._window:
            return
        win = Gtk.ApplicationWindow(application=self._app) if self._app else Gtk.Window()
        win.set_title(tr("Doubao Say", "豆包说"))
        win.set_default_size(680, 620)
        apply_window_style(win)
        win.connect("close-request", lambda *_: self.hide() or True)
        self._window = win
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for side in ("start", "end", "top", "bottom"):
            getattr(outer, "set_margin_" + side)(16 if side in ("start", "end") else 24)
        win.set_child(outer)

        header = Gtk.Box(spacing=10)
        header.add_css_class("app-header")
        logo = Gtk.Image.new_from_file(str(Path(__file__).with_name("bunspeak.svg")))
        logo.set_pixel_size(48)
        header.append(logo)
        heading = Gtk.Label(label=tr("Doubao Say", "豆包说"), xalign=0, hexpand=True)
        heading.add_css_class("app-title")
        # Keep both right-side actions reachable in narrow tiled windows.
        heading.set_ellipsize(Pango.EllipsizeMode.END)
        header.append(heading)
        self._update_button = Gtk.Button(label=tr("Check updates", "检查更新"))
        self._update_button.add_css_class("update-button")
        self._update_button.connect("clicked", self._open_update)
        header.append(self._update_button)
        if self._update_info:
            self.set_update(self._update_info)
        settings = Gtk.Button(label=tr("Settings", "设置"))
        settings.connect("clicked", lambda *_: self._actions.open_settings())
        header.append(settings)
        outer.append(header)

        outer.append(self._build_navigation())

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self._scroll = Gtk.ScrolledWindow(vexpand=True)
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroll.set_child(content)
        outer.append(self._scroll)
        footer = Gtk.Box(spacing=8, homogeneous=True)
        personal_button = Gtk.Button(label=tr("Dictation history", "听写历史"))
        personal_button.connect("clicked", lambda *_: self._actions.open_personal())
        footer.append(personal_button)
        self._stack = Gtk.Stack(vhomogeneous=False, transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                                transition_duration=180)
        self._stack.connect("notify::visible-child-name", self._page_changed)
        content.append(self._stack)

        def label(text, title=False, secondary=False):
            widget = Gtk.Label(label=text, xalign=0, wrap=True,
                               wrap_mode=Pango.WrapMode.WORD_CHAR)
            if title:
                widget.add_css_class("step-title")
            if secondary:
                widget.add_css_class("supporting-copy")
            return widget

        def page(name, step_title, title, body):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
            box.add_css_class("setup-card")
            box.set_margin_top(2)
            heading_widget = label(title, True)
            body_widget = label(body, secondary=True)
            box.append(heading_widget)
            box.append(body_widget)
            self._stack.add_named(box, name)
            self._pages.append(name)
            self._page_titles[name] = step_title
            self._page_headings[name] = heading_widget
            self._page_bodies[name] = body_widget
            return box

        def button(box, text, callback, suggested=False):
            widget = Gtk.Button(label=text)
            widget.get_child().set_wrap(True)
            widget.get_child().set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            widget.connect("clicked", lambda *_: callback())
            if suggested:
                widget.add_css_class("suggested-action")
            box.append(widget)
            return widget

        account = page("account", tr("Sign in", "登录"), "", "")
        provider_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        provider_row.add_css_class("settings-row")
        provider_row.append(Gtk.Label(
            label=tr("Recognition service", "语音识别服务"),
            xalign=0, hexpand=True, wrap=True))
        self._asr_provider = Gtk.DropDown.new_from_strings(
            [provider.name for provider in recognition_providers()])
        self._asr_provider.set_selected(ASR_PROVIDERS.index(
            self._actions.summary().get("asr_provider", "doubao")))
        self._asr_provider.connect("notify::selected", self._asr_provider_changed)
        provider_row.append(self._asr_provider)
        account.append(provider_row)

        self._asr_details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        key_row = Gtk.Box(spacing=12)
        key_row.add_css_class("settings-row")
        key_row.append(Gtk.Label(label="API Key", xalign=0, hexpand=True, wrap=True))
        self._asr_key = Gtk.Entry(visibility=False, hexpand=True)
        self._asr_key.set_invisible_char("•")
        has_key = self._actions.asr_has_key()
        self._asr_key.set_placeholder_text(tr(
            "Saved — leave blank to keep" if has_key else "Enter speech API key",
            "已保存，留空则保持不变" if has_key else "填写语音 API Key"))
        self._asr_key.connect("changed", self._queue_asr_key_save)
        key_row.append(self._asr_key)
        self._asr_details.append(key_row)
        selected_provider = recognition_provider(
            self._actions.summary().get("asr_provider", "doubao"))
        self._asr_help = label(selected_provider.credential_help, secondary=True)
        self._asr_details.append(self._asr_help)
        self._asr_test_button = Gtk.Button(label=tr("Test API key", "测试 API Key"))
        self._asr_test_button.connect("clicked", self._test_asr_clicked)
        self._asr_details.append(self._asr_test_button)
        self._asr_status = feedback_label()
        self._asr_status.add_css_class("accent")
        self._asr_details.append(self._asr_status)
        self._asr_details.set_visible(selected_provider.uses_api_key)
        account.append(self._asr_details)
        self._account_status = feedback_label()
        account.append(self._account_status)
        self._login_button = button(account, tr("Open Doubao sign-in", "打开豆包登录"), self._on_login, True)

        mic = page("microphone", tr("Microphone", "麦克风"),
            tr("Check your microphone", "检查麦克风"),
            tr("Speak for three seconds. Audio stays on this device.",
               "说话 3 秒即可。仅在本机检测，不上传音频。"))
        selected_microphone = self._actions.summary().get("microphone_id", "")
        self._microphone_sources = choices(selected_microphone, [])
        self._microphone = Gtk.DropDown()
        populate(self._microphone, self._microphone_sources, selected_microphone)
        MicrophoneScan(self._microphone, microphones, self._refresh_microphones)
        self._microphone.connect("notify::selected", self._microphone_changed)
        mic.append(self._microphone)
        self._mic_button = button(mic, "", self._on_mic, True)

        trigger = page("trigger", tr("Shortcut", "快捷键"),
            tr("Choose a shortcut", "设置听写快捷键"),
            tr("Tap to start or stop. Hold to talk. You can turn off double-tap Enter in Settings.",
               "短按开始或停止，长按说话。可在设置中关闭双击回车。"))
        self._trigger_picker = TriggerPicker(self._actions.summary().get("key_code", 464),
            self._actions.apply_key, self._actions.capture_key, self._actions.cancel_key_capture,
            modifiers=self._actions.summary().get("key_modifiers", ()))
        trigger.append(self._trigger_picker)
        voice = page("voice", tr("Voice test", "试说"),
            tr("Try a sentence", "试说一句"),
            tr("Audio goes to your recognition service. Text stays here. No paste or Enter.",
               "音频发送至所选识别服务。文字仅在这里显示，不粘贴、不发送回车。"))
        self._missing_mic = button(voice, tr("Check microphone first", "返回检查麦克风"),
                                   lambda: self._set_page("microphone", forward=False))
        self._voice_button = button(voice, tr("Start voice test", "开始语音测试"),
                                    self._actions.test_voice, True)
        self._cancel_button = button(voice, tr("Cancel test", "取消测试"), self._actions.cancel_preview)
        self._preview = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._preview.set_top_margin(12)
        self._preview.set_left_margin(12)
        self._preview_scroll = Gtk.ScrolledWindow(min_content_height=76, visible=False)
        self._preview_scroll.set_child(self._preview)
        voice.append(self._preview_scroll)
        self._feedback = feedback_label(selectable=True)
        self._feedback.add_css_class("window-feedback")
        # Action feedback must stay visible while a page's controls scroll.
        # Microphone checks and other async actions finish after the user's
        # click, so placing this label in the scroller can hide their result.
        outer.append(self._feedback)
        self._start_button = button(outer, tr("Finish setup", "完成设置"),
                                    self._actions.complete_setup, True)
        button(footer, tr("Quit application", "退出应用"), self._on_quit)
        outer.append(footer)
        self._progress.set_max_value(len(self._pages))
        if self._actions.summary().get("onboarding_complete"):
            self._stack.set_visible_child_name("voice")
        elif self._app_state.login_status == LoginStatus.LOGGED_IN:
            self._stack.set_visible_child_name("microphone")
        else:
            self._stack.set_visible_child_name("account")
        self._page_changed()
        self._refresh()

    def flush_edits(self):
        return self._flush_asr_key()

    def set_update_status(self, message, busy=False):
        self.set_feedback(message)
        if self._update_button:
            self._update_button.set_sensitive(not busy)

    def _open_update(self, *_):
        if self._update_info:
            self._actions.install_update(self._update_info)
        else:
            self._actions.check_updates()

    def _page_changed(self, *_):
        if self._trigger_picker and self._stack.get_visible_child_name() != "trigger":
            self._trigger_picker.cancel()
        self._sync_navigation()
        GLib.idle_add(self._scroll_to_top)

    def _sync_navigation(self, summary=None):
        if not self._step_label or not self._pages:
            return
        current = self._stack.get_visible_child_name()
        if current not in self._pages:
            return
        index = self._pages.index(current)
        self._step_label.set_text(self._page_titles[current])
        if self._start_button:
            self._start_button.set_visible(current == "voice")
        self._counter.set_text(f"{index + 1} / {len(self._pages)}")
        self._progress.set_value(index + 1)
        if summary is None:
            summary = self._actions.summary()
        busy = self._actions.is_preview_testing() or summary.get("microphone_active", False)
        self._back_button.set_visible(index > 0)
        self._back_button.set_sensitive(index > 0 and not busy)
        can_advance = index < len(self._pages) - 1
        if current == "account":
            can_advance = can_advance and self._app_state.login_status == LoginStatus.LOGGED_IN
        self._next_button.set_visible(can_advance)
        self._next_button.set_sensitive(can_advance and not busy)
        if can_advance and (current != "microphone" or summary.get("microphone_ok")):
            self._next_button.add_css_class("suggested-action")
        else:
            self._next_button.remove_css_class("suggested-action")

    def _scroll_to_top(self):
        if self._scroll:
            adjustment = self._scroll.get_vadjustment()
            adjustment.set_value(adjustment.get_lower())
        return GLib.SOURCE_REMOVE

    def _set_page(self, name, *, forward):
        self.set_feedback("")
        self._stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT if forward else
            Gtk.StackTransitionType.SLIDE_RIGHT)
        self._stack.set_visible_child_name(name)

    def _go_previous(self, *_):
        current = self._stack.get_visible_child_name()
        if current in self._pages:
            index = self._pages.index(current)
            if index > 0:
                self._set_page(self._pages[index - 1], forward=False)

    def _go_next(self, *_):
        current = self._stack.get_visible_child_name()
        if current not in self._pages:
            return
        if current == "account" and not self._flush_asr_key():
            return
        if current == "trigger":
            self._continue_from_trigger()
            return
        index = self._pages.index(current)
        if index < len(self._pages) - 1 and self._next_button.get_sensitive():
            self._set_page(self._pages[index + 1], forward=True)

    def _refresh_microphones(self, discovered, *, announce=False):
        selected = self._actions.summary().get("microphone_id", "")
        self._microphone_sources = choices(selected, discovered)
        self._changing_microphone = True
        try:
            populate(self._microphone, self._microphone_sources, selected)
        finally:
            self._changing_microphone = False

    def _microphone_changed(self, *_):
        if self._changing_microphone:
            return
        selected = self._microphone.get_selected()
        if selected >= len(self._microphone_sources):
            return
        try:
            self._actions.apply_microphone(self._microphone_sources[selected][0])
        except (ValueError, OSError) as error:
            self.set_feedback(str(error))
            self._refresh()
            return
        self.set_feedback(tr("Microphone saved. Run the three-second check.",
                             "麦克风已保存，请进行三秒检查。"))

    def _asr_provider_changed(self, *_):
        if self._changing_asr_provider:
            return
        if self._asr_testing:
            self._refresh()
            return
        selected = self._asr_provider.get_selected()
        if selected >= len(ASR_PROVIDERS):
            return
        # Saving can refresh the dropdown, so keep the requested selection but
        # flush the draft while callbacks still refer to its original provider.
        if not self._flush_asr_key():
            self._refresh()
            return
        try:
            self._actions.apply_asr_provider(ASR_PROVIDERS[selected])
        except (ValueError, OSError) as error:
            self.set_feedback(str(error))
            self._refresh()
            return
        self.set_feedback(tr(
            "Recognition service switched. Configure its credentials below to continue.",
            "语音识别服务已切换，请在下方配置对应凭证后继续。"))
        self._asr_status.set_text("")

    def _sync_asr_controls(self):
        if not self._asr_key:
            return
        has_key = self._actions.asr_has_key()
        self._asr_key.set_placeholder_text(tr(
            "Saved — leave blank to keep" if has_key else "Enter speech API key",
            "已保存，留空则保持不变" if has_key else "填写语音 API Key"))
        self._asr_test_button.set_sensitive(
            not self._asr_testing and bool(has_key or self._asr_key.get_text().strip()))

    def _queue_asr_key_save(self, *_):
        self._sync_asr_controls()
        if not self._asr_key or not self._asr_key.get_text().strip():
            return
        if self._asr_key_save_source:
            GLib.source_remove(self._asr_key_save_source)
        self._asr_key_save_source = GLib.timeout_add(500, self._run_asr_key_save)

    def _run_asr_key_save(self):
        self._asr_key_save_source = 0
        self._save_asr_key_now()
        return GLib.SOURCE_REMOVE

    def _save_asr_key_now(self):
        if not self._asr_key:
            return True
        key = self._asr_key.get_text().strip()
        if not key:
            return True
        try:
            self._actions.save_asr(key)
        except (ValueError, OSError) as error:
            self._asr_status.set_text(str(error))
            self.set_feedback(str(error))
            return False
        self._asr_key.set_text("")
        self._asr_key.set_placeholder_text(tr(
            "Saved — leave blank to keep", "已保存，留空则保持不变"))
        message = tr("API key saved automatically.", "API Key 已自动保存。")
        self._asr_status.set_text(message)
        self.set_feedback(message)
        return True

    def _flush_asr_key(self):
        if self._asr_key_save_source:
            GLib.source_remove(self._asr_key_save_source)
            self._asr_key_save_source = 0
        return self._save_asr_key_now()

    def _test_asr_clicked(self, *_):
        if self._asr_testing:
            return
        if self._asr_key_save_source:
            GLib.source_remove(self._asr_key_save_source)
            self._asr_key_save_source = 0
        if not self._save_asr_key_now():
            return
        if not self._actions.asr_has_key():
            self._asr_status.set_text(tr(
                "Enter an API key first.", "请先填写 API Key。"))
            return
        self._asr_testing = True
        start_probe(self._asr_provider, self._asr_test_button, self._asr_status,
                    self._actions.test_asr, self._asr_key.get_text().strip() or None, self._asr_tested)

    def _asr_tested(self, result, error):
        self._asr_testing = False
        message = finish_probe(self._asr_provider, self._asr_test_button, self._asr_status, result, error)
        self.set_feedback(message)
        return GLib.SOURCE_REMOVE

    def _continue_from_trigger(self):
        picker = self._trigger_picker
        if picker.listening:
            picker.status.set_text(tr("Finish or cancel shortcut recording first.", "请先完成或取消快捷键录制。"))
            return
        if not picker.applied_key:
            picker.status.set_text(tr("Choose an enabled trigger to continue.", "请选择一个启用的快捷键后继续。"))
            return
        self._set_page("voice", forward=True)
