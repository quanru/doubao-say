"""The enable preference owns AIOC standby; reconnect is only an error action."""
from gi.repository import Gtk
from doubao_input.i18n import tr
from doubao_input.ui.style import feedback_label, preference_line, setting_hint
from doubao_input.radio.receiver import radio_sources


class RadioSettings(Gtk.Box):
    def __init__(self, settings, save, toggle, listening):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.settings, self.save, self.toggle, self.listening = settings, save, toggle, listening
        self.updating = False
        self.enabled = Gtk.Switch()
        self.append(preference_line(tr("Walkie-talkie (AIOC)", "对讲机（AIOC）"), self.enabled))
        self.details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.append(self.details)
        self.details.append(setting_hint(tr(
            "Standby resumes on reconnect. Detected speech goes to your recognition service. Hold PTT to speak. Two seconds of silence ends the call. Receive only.",
            "连接后自动待机，只收不发。按住 PTT 说话，语音会上传至识别服务。静音 2 秒结束。")))
        self.source = Gtk.DropDown.new_from_strings([])
        self.details.append(preference_line(tr("Radio input", "音频输入"), self.source))
        self.auto_input = Gtk.CheckButton(label=tr("Enter text into the current window", "将文字输入当前窗口"))
        self.details.append(self.auto_input)
        self.details.append(setting_hint(tr(
            "When off, copy text manually. One follow-up call can wait up to 15 seconds. Other busy calls are skipped.",
            "关闭后可手动复制。连续呼叫时暂存下一段，最长 15 秒。其他操作期间跳过新呼叫。")))
        self.threshold = Gtk.SpinButton.new_with_range(0.001, 0.2, 0.001)
        self.threshold.set_digits(3)
        self.details.append(preference_line(tr("Speech threshold", "声音阈值"), self.threshold))
        actions = Gtk.Box(spacing=10)
        self.listen = Gtk.Button()
        self.listen.connect("clicked", self._toggle)
        refresh = Gtk.Button(label=tr("Refresh devices", "刷新设备"))
        refresh.connect("clicked", lambda *_: self.refresh())
        actions.append(self.listen)
        actions.append(refresh)
        self.details.append(actions)
        self.message = feedback_label()
        self.details.append(self.message)
        self.refresh()
        self.enabled.connect("notify::active", self._enabled_changed)
        self.source.connect("notify::selected", self._changed)
        self.auto_input.connect("toggled", self._changed)
        self.threshold.connect("value-changed", self._changed)

    def refresh(self, message=None):
        self.updating = True
        try:
            value = self.settings()
            self.enabled.set_active(value.aioc_enabled)
            self.details.set_visible(value.aioc_enabled)
            self.choices = [("", tr("One connected AIOC · automatic", "自动选择唯一连接的 AIOC")), *(radio_sources() if value.aioc_enabled else [])]
            if value.aioc_device and value.aioc_device not in dict(self.choices):
                self.choices.append((value.aioc_device, tr("Saved AIOC · disconnected", "已保存的 AIOC · 未连接")))
            self.source.set_model(Gtk.StringList.new([name for _, name in self.choices]))
            self.source.set_selected([key for key, _ in self.choices].index(value.aioc_device))
            self.auto_input.set_active(value.aioc_auto_input)
            self.threshold.set_value(value.aioc_threshold)
            active = self.listening()
            self.listen.set_label(tr("Retry connection", "重新连接"))
            self.listen.set_visible(not active)
            if message is not None:
                self.message.set_text(message)
        finally:
            self.updating = False

    def _enabled_changed(self, *_):
        if self.updating:
            return
        enabled = self.enabled.get_active()
        try:
            if not enabled and self.listening():
                self.toggle()
            self.save(dict(aioc_enabled=enabled))
            self.refresh()
        except (ValueError, OSError) as error:
            self.refresh(str(error))

    def _changed(self, *_):
        if self.updating:
            return
        try:
            self.save(dict(aioc_device=self.choices[self.source.get_selected()][0],
                aioc_auto_input=self.auto_input.get_active(), aioc_threshold=self.threshold.get_value()))
        except (ValueError, OSError) as error:
            self.refresh(str(error))

    def _toggle(self, *_):
        try:
            self.toggle()
            self.refresh()
        except (ValueError, OSError) as error:
            self.refresh(str(error))
