"""Grouped preferences, safe hardware-key capture and allowlisted diagnostics."""
from dataclasses import replace
from gi.repository import GLib, Gtk, Gdk
from doubao_input.ui.trigger_picker import TriggerPicker
from doubao_input.ui.settings_navigation import SettingsNavigation
from doubao_input.ui.microphones import MicrophoneScan, choices, populate
from doubao_input.i18n import LANGUAGES, tr
from doubao_input.doubao.devices import microphones
from doubao_input.diagnostics import report
from doubao_input.product import VERSION
from doubao_input.settings import INPUT_METHODS, WAVEFORM_STYLES
from doubao_input.ui.style import apply_window_style, feedback_label, preference_line, setting_hint
from doubao_input.ui.asr_test import start_probe, finish_probe
from doubao_input.settings import ASR_PROVIDERS
from doubao_input.recognition_providers import (
    recognition_provider,
    recognition_providers,
)


class SettingsWindow:
    def __init__(self, parent, settings, apply, *, capture_key=None,
                 cancel_capture=lambda: None, sign_out=lambda: None,
                 restart=lambda: None, login=lambda: None, preview=lambda: None,
                 apply_key=None, asr_has_key=lambda: False,
                 save_asr=lambda key: None, clear_asr=lambda: None,
                 test_asr=lambda key, completed: None,
                 polish_has_key=lambda: False, save_polish=None, test_polish=None,
                 personal_factory=None, diagnostic_report=None, toggle_radio=lambda: None, radio_listening=lambda: False):
        self.window = Gtk.Window(title=tr("Doubao Say Settings", "豆包说设置"), transient_for=parent, modal=True)
        self.window.set_default_size(780, 620)
        apply_window_style(self.window)
        self._settings = settings
        self._apply = apply
        self._restart = restart
        self._updating = False
        self._asr_has_key = asr_has_key()
        self._asr_has_key_func = asr_has_key
        self._save_asr = save_asr
        self._clear_asr = clear_asr
        self._test_asr = test_asr
        self._asr_save_source = 0
        self._asr_testing = False
        self._diagnostic_report = diagnostic_report or (lambda: report(self._settings))
        self.window.connect("close-request", self._close)
        self._polish_has_key = polish_has_key
        self._save_polish = save_polish
        self._test_polish = test_polish
        self.polish = None
        self._personal_factory = personal_factory
        self.personal = None
        self.navigation = SettingsNavigation(self.window, self._page_changed,
                                             personal=personal_factory is not None)
        general = self.navigation.add_page("general")
        recognition = self.navigation.add_page("recognition")
        shortcuts = self.navigation.add_page("shortcuts")
        self._polishing = self.navigation.add_page("polishing")
        appearance = self.navigation.add_page("appearance")
        about = self.navigation.add_page("about")
        self.status = feedback_label()
        status = self.status

        def group(content, title, action=None):
            section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            header = Gtk.Box(spacing=8)
            header.add_css_class("preferences-header")
            label = Gtk.Label(label=title, xalign=0, hexpand=True)
            label.add_css_class("settings-section-title")
            header.append(label)
            if action:
                header.append(action)
            section.append(header)
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            body.add_css_class("preferences-group")
            section.append(body)
            content.append(section)
            return body

        def row(label, widget, *, target=None):
            box.append(preference_line(label, widget, target=target))
            return widget

        def button(title, callback):
            widget = Gtk.Button(label=title)
            def run(*_):
                try:
                    callback()
                except (ValueError, OSError) as error:
                    status.set_text(str(error))
            widget.connect("clicked", run)
            return widget

        setup_guide = Gtk.LinkButton.new_with_label(
            tr("https://doubao-say.lifeos.md/guide/install#first-run-on-linux",
               "https://doubao-say.lifeos.md/zh/guide/install#linux-%E7%AC%AC%E4%B8%80%E6%AC%A1%E6%89%93%E5%BC%80"),
            tr("Setup guide", "使用指南"))
        box = group(general, tr("General", "通用"), setup_guide)
        self.language = Gtk.DropDown.new_from_strings([tr("System", "跟随系统"), "English", "简体中文"])
        self.language.set_selected(LANGUAGES.index(settings.language))
        row(tr("Language", "界面语言"), self.language)
        self.autostart = row(tr("Start in background at login", "登录后后台启动"),
                             Gtk.Switch(active=settings.autostart))

        box = group(recognition, tr("Recognition", "语音识别"))
        self.sources = choices(settings.microphone, [])
        self.microphone = Gtk.DropDown()
        populate(self.microphone, self.sources, settings.microphone)
        microphone_controls = Gtk.Box(spacing=8)
        microphone_controls.append(self.microphone)
        refresh_label = tr("Refresh microphones", "刷新麦克风列表")
        self.microphone_refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        self.microphone_refresh.set_tooltip_text(refresh_label)
        self.microphone_refresh.update_property([Gtk.AccessibleProperty.LABEL], [refresh_label])
        self._scan = MicrophoneScan(self.microphone, microphones, self._refresh_microphones,
                                    self.microphone_refresh)
        microphone_controls.append(self.microphone_refresh)
        row(tr("Microphone", "麦克风"), microphone_controls, target=self.microphone)
        self.asr_provider = Gtk.DropDown.new_from_strings(
            [provider.name for provider in recognition_providers()])
        self.asr_provider.set_selected(ASR_PROVIDERS.index(settings.asr_provider))
        row(tr("Recognition service", "识别服务"), self.asr_provider)
        self.asr_details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.asr_key = Gtk.Entry(visibility=False, hexpand=True)
        self.asr_key.set_invisible_char("•")
        self.asr_key.set_placeholder_text(tr(
            "Saved — leave blank to keep" if self._asr_has_key else "Enter speech API key",
            "已保存，留空则保持不变" if self._asr_has_key else "填写语音 API Key"))
        self.asr_details.append(preference_line("API Key", self.asr_key))
        selected_provider = recognition_provider(settings.asr_provider)
        self.asr_help = setting_hint(selected_provider.credential_help)
        self.asr_details.append(self.asr_help)
        asr_actions = Gtk.Box(spacing=8, homogeneous=True)
        self.asr_test_button = Gtk.Button(label=tr("Test API key", "测试 API Key"))
        self.asr_test_button.connect("clicked", self._test_asr_clicked)
        self.asr_clear_button = Gtk.Button(label=tr("Clear API key", "清除 API Key"))
        self.asr_clear_button.connect("clicked", self._clear_asr_clicked)
        asr_actions.append(self.asr_test_button)
        asr_actions.append(self.asr_clear_button)
        self.asr_details.append(asr_actions)
        self.asr_status = feedback_label(selectable=True)
        self.asr_status.add_css_class("accent")
        self.asr_details.append(self.asr_status)
        self.asr_details.set_visible(selected_provider.uses_api_key)
        box.append(self.asr_details)

        box = group(general, tr("Input", "输入"))
        self.input_method = Gtk.DropDown.new_from_strings([
            tr("Clipboard paste", "剪贴板粘贴"),
            tr("Direct typing", "直接输入"),
            tr("Automatic", "自动"),
        ])
        self.input_method.set_selected(INPUT_METHODS.index(settings.input_method))
        row(tr("Input method", "输入方式"), self.input_method)
        self.input_hints = {
            "clipboard": "",
            "direct": tr("A line break may send the message.", "换行可能直接发送消息。"),
            "auto": tr("Without a focused field, text is copied instead.", "未选中输入框时，仅复制文字。"),
        }
        self.input_hint = feedback_label()
        self.input_hint.add_css_class("setting-hint")
        self.input_hint.set_text(self.input_hints[settings.input_method])
        box.append(self.input_hint)
        self.copy_after_input = row(tr("Replace clipboard after input", "输入后覆盖剪贴板"),
                                    Gtk.Switch(active=settings.copy_after_input))

        box = group(shortcuts, tr("Shortcuts", "快捷键"))
        def use_key(key, modifiers=()):
            if apply_key:
                apply_key(key, modifiers)
            else:
                apply(replace(self._settings, doubao_key=key, doubao_modifiers=tuple(modifiers)))
            self._settings = replace(self._settings, doubao_key=key,
                                     doubao_modifiers=tuple(modifiers))
        self.trigger_picker = TriggerPicker(
            settings.doubao_key, use_key, capture_key, cancel_capture,
            modifiers=settings.doubao_modifiers, compact=True, title=tr("Dictation shortcut", "听写快捷键"))
        box.append(self.trigger_picker)
        box.append(setting_hint(tr("Tap to start or stop. Hold to talk.", "短按开始或停止，长按说话。")))
        self.enter = row(tr("Double-tap to send Enter", "双击发送回车"),
                         Gtk.Switch(active=settings.double_enter))
        box.append(setting_hint(tr("Enter can send a message or run a terminal command.",
                                   "回车可能发送消息或执行终端命令。")))
        self.hold = Gtk.SpinButton.new_with_range(200, 1500, 50)
        self.hold.set_value(settings.hold_ms)
        self.double = Gtk.SpinButton.new_with_range(150, 600, 25)
        self.double.set_value(settings.double_ms)
        advanced = Gtk.Expander(label=tr("Shortcut timing", "按键时长"))
        timing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10)
        timing.append(preference_line(tr("Hold threshold (ms)", "长按时长（毫秒）"), self.hold))
        timing.append(preference_line(tr("Double-tap interval (ms)", "双击间隔（毫秒）"), self.double))
        advanced.set_child(timing)
        box.append(advanced)

        box = group(shortcuts, tr("Input devices", "输入设备"))
        from doubao_input.ui.radio_settings import RadioSettings
        self.radio_panel = RadioSettings(lambda: self._settings,
            self._save_radio, toggle_radio, radio_listening)
        box.append(self.radio_panel)
        self.vibekey = row(tr("Vibekey (AU05)", "Vibekey（AU05）"),
                           Gtk.Switch(active=settings.vibekey_enabled))
        self.vibekey_details = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.vibekey_details.set_margin_start(12)
        box.append(self.vibekey_details)
        def vibekey_picker(key_field, modifiers_field, title, default_label=None):
            def use_shortcut(key, modifiers=()):
                value = replace(self._settings, **{
                    key_field: key, modifiers_field: tuple(modifiers),
                })
                apply(value)
                self._settings = value
            picker = TriggerPicker(
                getattr(settings, key_field), use_shortcut, capture_key,
                cancel_capture, modifiers=getattr(settings, modifiers_field),
                title=title, compact=True, default_label=default_label)
            self.vibekey_details.append(picker)
            return picker
        self.vibekey_record = vibekey_picker(
            "vibekey_record_key", "vibekey_record_modifiers",
            tr("Record button", "录音按键"),
            tr("Fn (default)", "Fn（默认）"))
        self.vibekey_enter = vibekey_picker(
            "vibekey_enter_key", "vibekey_enter_modifiers",
            tr("Confirm button", "确认按键"),
            tr("Enter (default)", "Enter（默认）"))
        self.vibekey_cancel = vibekey_picker(
            "vibekey_cancel_key", "vibekey_cancel_modifiers",
            tr("Cancel button", "取消按键"),
            tr("Esc (default)", "Esc（默认）"))
        self.vibekey_clockwise = vibekey_picker(
            "vibekey_clockwise_key", "vibekey_clockwise_modifiers",
            tr("Turn right", "向右旋转"))
        self.vibekey_counterclockwise = vibekey_picker(
            "vibekey_counterclockwise_key", "vibekey_counterclockwise_modifiers",
            tr("Turn left", "向左旋转"))
        self.vibekey_press = vibekey_picker(
            "vibekey_press_key", "vibekey_press_modifiers",
            tr("Press dial", "按下旋钮"))
        self.vibekey_pickers = (
            self.vibekey_record, self.vibekey_enter, self.vibekey_cancel,
            self.vibekey_clockwise, self.vibekey_counterclockwise,
            self.vibekey_press)
        self._sync_vibekey_details()
        preview_button = button(tr("Preview", "预览"), preview)
        box = group(appearance, tr("Appearance", "外观"), preview_button)
        self.waveform_style = Gtk.DropDown.new_from_strings([
            tr("Classic bars", "经典声柱"), tr("Soft waves", "柔和声浪"),
            tr("Concentric ripples", "同心涟漪"),
            tr("Basketball rhythm", "篮球律动"),
        ])
        self.waveform_style.set_selected(WAVEFORM_STYLES.index(settings.waveform_style))
        row(tr("Waveform", "波形样式"), self.waveform_style)
        self.motion = row(tr("Reduce waveform updates", "减少波形更新"),
                          Gtk.Switch(active=settings.reduced_motion))

        box = group(recognition, tr("Account & privacy", "账号与隐私"))
        self.privacy_copy = setting_hint("")
        box.append(self.privacy_copy)
        self.account_actions = Gtk.Box(spacing=8, homogeneous=True)
        box.append(self.account_actions)
        self.login_button = button(tr("Sign in to Doubao", "登录豆包"), login)
        self.account_actions.append(self.login_button)

        def confirm_sign_out():
            dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.OK_CANCEL,
                text=tr("Clear saved recognition credentials?", "清除保存的语音识别凭证？"))
            def response(win, choice):
                win.destroy()
                if choice == Gtk.ResponseType.OK:
                    try:
                        sign_out()
                        status.set_text(tr("Saved credentials cleared. Website sessions may remain.", "已清除保存的凭证，网站会话可能仍然存在。"))
                    except (ValueError, OSError) as error:
                        status.set_text(str(error))
            dialog.connect("response", response)
            dialog.present()
        self.clear_credentials_button = button(
            tr("Clear credentials…", "清除凭证…"), confirm_sign_out)
        self.account_actions.append(self.clear_credentials_button)

        box = group(about, tr("About & diagnostics", "关于与诊断"))
        box.append(Gtk.Label(label=tr(f"Doubao Say {VERSION}", f"豆包说 {VERSION}"), xalign=0))
        diagnostics = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        diagnostic_scroll = Gtk.ScrolledWindow(min_content_height=110, max_content_height=180)
        diagnostic_scroll.set_child(diagnostics)
        diagnostic_scroll.set_visible(False)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        box.append(actions)

        def refresh_diagnostics():
            diagnostics.get_buffer().set_text(self._diagnostic_report())
            diagnostic_scroll.set_visible(True)

        def copy_diagnostics():
            Gdk.Display.get_default().get_clipboard().set(self._diagnostic_report())
            status.set_text(tr("Diagnostics copied without transcripts, cookies or account IDs.",
                               "诊断信息已复制，不含转写、Cookie 或账号标识。"))

        actions.append(button(tr("Preview report", "预览诊断"), refresh_diagnostics))
        actions.append(button(tr("Copy diagnostics", "复制诊断"), copy_diagnostics))
        box.append(diagnostic_scroll)
        credits = Gtk.Expander(label=tr("Credits & licenses", "致谢与许可"))
        attribution = setting_hint(
            tr("Based on ", "基于 ") + "wurong98/doubao-input-for-linux" + tr(" and ", " 和 ")
            + "lilong7676/doubao-murmur.\n" + tr(
                "MIT notices retained. Upstream distribution terms await clarification. See LICENSE and NOTICE.",
                "保留 MIT 版权说明，上游分发条款仍待澄清。详见 LICENSE 和 NOTICE。"))
        attribution.set_selectable(True)
        credits.set_child(attribution)
        box.append(credits)

        status.add_css_class("window-feedback")
        self.navigation.body.append(status)

        self.language.connect("notify::selected", self._language_changed)
        self.asr_provider.connect("notify::selected", self._asr_provider_changed)
        self.asr_key.connect("changed", self._queue_asr_key_save)
        self.autostart.connect("notify::active", self._changed)
        self.input_method.connect("notify::selected", self._changed)
        self.copy_after_input.connect("notify::active", self._changed)
        self.enter.connect("notify::active", self._changed)
        self.vibekey.connect("notify::active", self._vibekey_changed)
        self.hold.connect("value-changed", self._changed)
        self.double.connect("value-changed", self._changed)
        self.microphone.connect("notify::selected", self._changed)
        self.waveform_style.connect("notify::selected", self._changed)
        self.motion.connect("notify::active", self._changed)
        self.window.connect("unmap", self._flush_asr_key)
        self._sync_provider_details()

        self.select_page("general")

    def select_page(self, name):
        self.navigation.select(name)

    def _page_changed(self, name):
        self.status.set_text("")
        for picker in (self.trigger_picker, *self.vibekey_pickers):
            picker.cancel()
        if name == "polishing" and self.polish is None:
            from doubao_input.ui.polish_settings import PolishSettings
            self.polish = PolishSettings(self._settings, self._polish_has_key(),
                                         self._apply_polish, self._test_polish)
            if self._test_polish is None:
                self.polish.test_button.set_sensitive(False)
            self._polishing.append(self.polish)
        if name in ("vocabulary", "history"):
            if self.personal is None:
                self.personal = self._personal_factory()
                panel = self.personal.build(host=self.window)
                self.navigation.stack.add_named(panel, "personal")
                self.personal.set_recent(self.personal.recent.text)
            self.navigation.stack.set_visible_child_name("personal")
            self.personal.select(1 if name == "vocabulary" else 2)
            self.personal.refresh()
        else:
            self.navigation.stack.set_visible_child_name(name)

    def open_page(self, page):
        if page == "result":
            self.select_page("history")
            self.personal.select(0)
        else:
            self.select_page(page)

    def _apply_polish(self, draft, key):
        # Merge the delayed edit onto the latest page values in both owners.
        from doubao_input.settings import merge_polishing
        value = merge_polishing(self._settings, draft)
        if self._save_polish:
            self._save_polish(value, key)
        else:
            self._apply(value)
        self._settings = value

    def _save_radio(self, changes):
        if not self._save_current():
            raise ValueError(tr("Correct unsaved settings first.", "请先修正未保存的设置。"))
        value = replace(self._settings, **changes)
        self._apply(value)
        self._settings = value

    def _value(self):
        return replace(self._settings,
            language=LANGUAGES[self.language.get_selected()],
            asr_provider=ASR_PROVIDERS[self.asr_provider.get_selected()],
            doubao_key=self.trigger_picker.applied_key,
            doubao_modifiers=self.trigger_picker.applied_modifiers,
            hold_ms=self.hold.get_value_as_int(),
            double_ms=self.double.get_value_as_int(),
            double_enter=self.enter.get_active(),
            vibekey_enabled=self.vibekey.get_active(),
            vibekey_record_key=self.vibekey_record.applied_key,
            vibekey_record_modifiers=self.vibekey_record.applied_modifiers,
            vibekey_enter_key=self.vibekey_enter.applied_key,
            vibekey_enter_modifiers=self.vibekey_enter.applied_modifiers,
            vibekey_cancel_key=self.vibekey_cancel.applied_key,
            vibekey_cancel_modifiers=self.vibekey_cancel.applied_modifiers,
            vibekey_clockwise_key=self.vibekey_clockwise.applied_key,
            vibekey_clockwise_modifiers=self.vibekey_clockwise.applied_modifiers,
            vibekey_counterclockwise_key=self.vibekey_counterclockwise.applied_key,
            vibekey_counterclockwise_modifiers=self.vibekey_counterclockwise.applied_modifiers,
            vibekey_press_key=self.vibekey_press.applied_key,
            vibekey_press_modifiers=self.vibekey_press.applied_modifiers,
            copy_after_input=self.copy_after_input.get_active(),
            input_method=INPUT_METHODS[self.input_method.get_selected()],
            autostart=self.autostart.get_active(),
            microphone=self.sources[self.microphone.get_selected()][0],
            reduced_motion=self.motion.get_active(),
            waveform_style=WAVEFORM_STYLES[self.waveform_style.get_selected()])

    def _restore_controls(self):
        self._updating = True
        try:
            self.language.set_selected(LANGUAGES.index(self._settings.language))
            self.asr_provider.set_selected(ASR_PROVIDERS.index(self._settings.asr_provider))
            self._sync_provider_details()
            self.autostart.set_active(self._settings.autostart)
            self.enter.set_active(self._settings.double_enter)
            self.vibekey.set_active(self._settings.vibekey_enabled)
            self.vibekey_record.sync(
                self._settings.vibekey_record_key,
                self._settings.vibekey_record_modifiers)
            self.vibekey_enter.sync(
                self._settings.vibekey_enter_key,
                self._settings.vibekey_enter_modifiers)
            self.vibekey_cancel.sync(
                self._settings.vibekey_cancel_key,
                self._settings.vibekey_cancel_modifiers)
            self.vibekey_clockwise.sync(
                self._settings.vibekey_clockwise_key,
                self._settings.vibekey_clockwise_modifiers)
            self.vibekey_counterclockwise.sync(
                self._settings.vibekey_counterclockwise_key,
                self._settings.vibekey_counterclockwise_modifiers)
            self.vibekey_press.sync(
                self._settings.vibekey_press_key,
                self._settings.vibekey_press_modifiers)
            self.copy_after_input.set_active(self._settings.copy_after_input)
            self.input_method.set_selected(INPUT_METHODS.index(self._settings.input_method))
            self.hold.set_value(self._settings.hold_ms)
            self.double.set_value(self._settings.double_ms)
            self.microphone.set_selected(
                [key for key, _ in self.sources].index(self._settings.microphone))
            self.motion.set_active(self._settings.reduced_motion)
            self.waveform_style.set_selected(WAVEFORM_STYLES.index(self._settings.waveform_style))
        finally:
            self._updating = False
        self._sync_vibekey_details()

    def _save_current(self):
        if self._updating:
            return True
        if any(picker.listening for picker in
               (self.trigger_picker, *self.vibekey_pickers)):
            self.status.set_text(tr("Finish or cancel key capture first.",
                                    "请先结束或取消按键录制。"))
            return False
        value = self._value()
        if value == self._settings:
            return True
        try:
            self._apply(value)
        except (ValueError, OSError) as error:
            self._restore_controls()
            self.status.set_text(str(error))
            return False
        self._settings = value
        self.status.set_text(tr("Saved automatically.", "已自动保存。"))
        return True

    def _changed(self, *_):
        self._save_current()
        self.input_hint.set_text(self.input_hints[self._settings.input_method])

    def _sync_vibekey_details(self):
        self.vibekey_details.set_visible(self.vibekey.get_active())

    def _vibekey_changed(self, *_):
        if self._updating:
            self._sync_vibekey_details()
            return
        if not self._save_current():
            self._updating = True
            try:
                self.vibekey.set_active(self._settings.vibekey_enabled)
            finally:
                self._updating = False
        self._sync_vibekey_details()

    def _refresh_microphones(self, discovered, *, announce=False):
        selected = self._settings.microphone
        sources = choices(selected, discovered)
        was_updating = self._updating
        self._updating = True
        try:
            self.sources = sources
            populate(self.microphone, sources, selected)
        finally:
            self._updating = was_updating
        if announce:
            count = len(discovered)
            self.status.set_text(tr(
                f"Microphone devices refreshed: {count} found.",
                f"已刷新麦克风设备：找到 {count} 个。"))

    def _language_changed(self, *_):
        if self._updating:
            return
        if not self.flush_edits():
            self._restore_controls()
            return
        previous = self._settings.language
        if not self._save_current() or self._settings.language == previous:
            return
        try:
            self._restart()
        except (ValueError, OSError) as error:
            self.status.set_text(str(error))

    def _asr_provider_changed(self, *_):
        if self._updating:
            return
        if self._asr_testing:
            self._restore_controls()
            return
        # The application still owns the previous provider until _save_current.
        # Flush its draft before changing the credential store used by callbacks.
        if not self._flush_asr_key():
            self._restore_controls()
            return
        self._sync_provider_details()
        if not self._save_current():
            return
        self._asr_has_key = self._asr_has_key_func()
        self.asr_key.set_placeholder_text(tr(
            "Saved — leave blank to keep" if self._asr_has_key else "Enter speech API key",
            "已保存，留空则保持不变" if self._asr_has_key else "填写语音 API Key"))
        self.asr_status.set_text("")

    def _sync_provider_details(self):
        provider = recognition_provider(
            ASR_PROVIDERS[self.asr_provider.get_selected()])
        self.asr_details.set_visible(provider.uses_api_key)
        self.account_actions.set_visible(provider.interactive_auth)
        self.login_button.set_visible(provider.interactive_auth)
        self.clear_credentials_button.set_visible(provider.interactive_auth)
        self.asr_help.set_text(provider.credential_help)
        self.privacy_copy.set_text(provider.privacy + "\n" + tr(
            "Mic checks stay local. The app saves no audio. Optional history stays on this device for 30 days.",
            "本机检测麦克风，不保存录音。听写历史开启后在本机保留 30 天。"))

    def _queue_asr_key_save(self, *_):
        if self._updating or not self.asr_key.get_text().strip():
            return
        if self._asr_save_source:
            GLib.source_remove(self._asr_save_source)
        self._asr_save_source = GLib.timeout_add(500, self._run_asr_key_save)

    def _run_asr_key_save(self):
        self._asr_save_source = 0
        self._save_asr_key_now()
        return GLib.SOURCE_REMOVE

    def _save_asr_key_now(self):
        key = self.asr_key.get_text().strip()
        if not key:
            return True
        try:
            self._save_asr(key)
        except (ValueError, OSError) as error:
            self.asr_status.set_text(str(error))
            self.status.set_text(tr(
                "API key could not be saved. Try again.", "API Key 保存失败，请重试。"))
            return False
        self._asr_has_key = True
        self._updating = True
        try:
            self.asr_key.set_text("")
            self.asr_key.set_placeholder_text(tr(
                "Saved — leave blank to keep", "已保存，留空则保持不变"))
        finally:
            self._updating = False
        self.asr_status.set_text("")
        self.status.set_text(tr("API key saved automatically.", "API Key 已自动保存。"))
        return True

    def flush_edits(self):
        if self.polish and not self.polish.flush_edits():
            self.select_page("polishing")
            return False
        if self.personal and not self.personal.flush():
            self.select_page("vocabulary")
            return False
        if not self._flush_asr_key():
            message = self.status.get_text()
            self.select_page("recognition")
            self.status.set_text(message)
            return False
        return True

    def _flush_asr_key(self, *_):
        if self._asr_save_source:
            GLib.source_remove(self._asr_save_source)
            self._asr_save_source = 0
        return self._save_asr_key_now()

    def _clear_asr_clicked(self, *_):
        try:
            self._clear_asr()
        except (ValueError, OSError) as error:
            self.asr_status.set_text(str(error))
            return
        self._asr_has_key = False
        self._updating = True
        try:
            self.asr_key.set_text("")
            self.asr_key.set_placeholder_text(tr(
                "Enter speech API key", "填写语音 API Key"))
        finally:
            self._updating = False
        self.asr_status.set_text("")
        self.status.set_text(tr("API key cleared.", "API Key 已清除。"))

    def _test_asr_clicked(self, *_):
        if self._asr_testing:
            return
        if not self._flush_asr_key():
            return
        if not (self._asr_has_key or self.asr_key.get_text().strip()):
            self.asr_status.set_text(tr("Enter an API key first.", "请先填写 API Key。"))
            return
        self._asr_testing = True
        start_probe(self.asr_provider, self.asr_test_button, self.asr_status,
                    self._test_asr, self.asr_key.get_text().strip() or None, self._asr_tested)

    def _asr_tested(self, result, error):
        self._asr_testing = False
        finish_probe(self.asr_provider, self.asr_test_button, self.asr_status, result, error)

    def _close(self, *_):
        for picker in (self.trigger_picker, *self.vibekey_pickers):
            picker.cancel()
        if not self.flush_edits() or not self._save_current():
            return True
        if self.personal:
            self.personal.release()
            self.personal = None
        return False

    def show(self):
        if self.microphone.get_mapped():
            self._scan.start()
        self.window.present()
