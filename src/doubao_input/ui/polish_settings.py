"""OpenAI-compatible polishing controls for the dedicated settings page."""
from dataclasses import replace

from gi.repository import GLib, Gtk, Pango

from doubao_input.i18n import tr
from doubao_input.settings import DEFAULT_POLISH_PROMPT_EN, DEFAULT_POLISH_PROMPT_ZH, polish_origin
from doubao_input.polish import ApiKeyStore
from doubao_input.reasoning import reasoning_policy
from doubao_input.ui.chatgpt_settings import ChatGPTSettings
from doubao_input.ui.style import feedback_label, preference_line, setting_hint


class PolishSettings(Gtk.Box):
    def __init__(self, settings, has_key, save, test):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("polish-card")
        self._settings, self._has_key = settings, has_key
        self._save, self._test = save, test
        self._changing = False
        self._save_source = 0
        self._dirty = False
        self._testing = False

        header = Gtk.Box(spacing=10)
        title = Gtk.Label(label=tr("Voice polishing", "语音润色"), xalign=0, hexpand=True)
        title.add_css_class("title-3")
        self.enabled = Gtk.Switch(active=settings.polish_enabled)
        title.set_mnemonic_widget(self.enabled)
        header.append(title)
        header.append(self.enabled)
        self.append(header)
        self.status = feedback_label()
        self.append(self.status)

        self.details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.append(self.details)

        self.provider = Gtk.ComboBoxText()
        self.provider.append("api", tr("API key", "API Key"))
        self.provider.append("chatgpt", tr("ChatGPT plan", "ChatGPT 套餐"))
        self.provider.set_active_id(settings.polish_provider)
        self.details.append(preference_line(tr("Polishing service", "润色服务"), self.provider))
        self.details.append(setting_hint(tr(
            "Previews and polishing send text to this service. After 5 seconds, the original is used.",
            "预览和润色会将文字发送至所选服务。超过 5 秒保留原文。")))
        self.chatgpt = ChatGPTSettings(settings.polish_chatgpt_model, self._queue_save)
        self.details.append(self.chatgpt)

        self.base_url = Gtk.Entry(text=settings.polish_base_url, hexpand=True)
        self.model = Gtk.Entry(text=settings.polish_model, hexpand=True)
        # Older PyGObject releases cannot convert invisible_char through the
        # constructor's property mapping even though the setter accepts it.
        self.api_key = Gtk.Entry(visibility=False, hexpand=True)
        self.api_key.set_invisible_char("•")
        self.api_key.set_placeholder_text(tr("Saved — leave blank to keep" if has_key else "Required when enabled",
                                             "已保存，留空则保持不变" if has_key else "启用时必填"))
        self.api_rows = []
        fields = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        for label, entry in ((tr("Base URL", "接口地址"), self.base_url),
                             (tr("Model", "模型"), self.model), ("API Key", self.api_key)):
            line = preference_line(label, entry)
            line.get_first_child().set_hexpand(False)
            fields.add_widget(line.get_first_child())
            self.api_rows.append(line)
            self.details.append(line)
        key_notice = setting_hint(tr(
            "Only you can read the local key file. Diagnostics exclude it.",
            "密钥仅当前用户可读，不写入诊断报告。"))
        self.api_rows.append(key_notice)
        self.details.append(key_notice)
        self.reasoning = Gtk.Switch(active=settings.polish_reasoning_enabled)
        self.details.append(preference_line(tr("Reasoning", "推理"), self.reasoning))
        reasoning_hint = tr("Leave off for faster polishing.", "建议保持关闭，润色通常更快。")
        self.details.append(setting_hint(reasoning_hint))
        self.reasoning.update_property([Gtk.AccessibleProperty.DESCRIPTION], [reasoning_hint])
        self.reasoning.connect("notify::active", self._queue_save)
        self.test_button = Gtk.Button(label=tr("Test endpoint", "测试接口"))
        self.test_button.connect("clicked", self._test_clicked)
        self.test_button.get_child().set_wrap(True)
        self.details.append(self.test_button)
        self.test_status = Gtk.Label(xalign=0, wrap=True, selectable=True, visible=False)
        self.test_status.add_css_class("accent")
        self.details.append(self.test_status)

        help_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        help_content.append(setting_hint(tr(
            "Pause to preview. Finish recording to insert the result once.",
            "停顿时预览，录音结束后一次输入。")))
        self.latency_guidance = setting_hint(tr(
            "Use a small, fast model with thinking off, such as DeepSeek Flash or Gemini 2.5 Flash-Lite. Large reasoning models may exceed 5 seconds and fall back to the original.",
            "建议关闭思考，选用 DeepSeek Flash 或 Gemini 2.5 Flash-Lite 等轻量模型。推理模型可能超过 5 秒，届时保留原文。"))
        help_content.append(self.latency_guidance)
        self.reasoning_notice = setting_hint("")
        help_content.append(self.reasoning_notice)
        self.base_url.connect("changed", self._update_reasoning_notice)
        self.model.connect("changed", self._update_reasoning_notice)
        self.reasoning.connect("notify::active", self._update_reasoning_notice)
        self._update_reasoning_notice()
        help_expander = Gtk.Expander(label=tr("Model tips", "模型建议"))
        help_expander.set_child(help_content)
        self.details.append(help_expander)

        self.context = Gtk.Switch(active=settings.screen_context_enabled)
        self.details.append(preference_line(tr("Use window text for spelling", "参考窗口文字"), self.context))
        self.context_notice = setting_hint("")
        self.details.append(self.context_notice)
        self.context.connect("notify::active", self._queue_save)

        self.fcitx = Gtk.Switch(active=settings.fcitx_enabled)
        self.details.append(preference_line(tr("Use Fcitx5 Pinyin dictionary", "参考 Fcitx5 拼音词库"), self.fcitx))
        self.details.append(setting_hint(tr(
            "Previews and polishing send up to five matching suggestions, including matching automatic English hotwords, to your model.",
            "预览和润色时，最多向模型发送 5 条匹配建议，包括命中的英文自动热词。")))
        self.fcitx.connect("notify::active", self._queue_save)

        prompts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        self.prompt_zh = self._prompt_editor(prompts, tr("Chinese", "中文"), settings.polish_prompt_zh)
        self.prompt_en = self._prompt_editor(prompts, tr("English", "英文"), settings.polish_prompt_en)
        prompts.append(setting_hint(tr("Selected by the main language of the transcript.",
                                       "按听写的主要语言自动选择。")))
        restore = Gtk.Button(label=tr("Restore default prompts", "恢复默认提示词"))
        restore.connect("clicked", self._restore_prompts)
        restore.get_child().set_wrap(True)
        restore.get_child().set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        prompts.append(restore)
        advanced_prompts = Gtk.Expander(label=tr("Prompt settings", "提示词"))
        advanced_prompts.set_child(prompts)
        self.details.append(advanced_prompts)

        # Terminal Enter rules remain available even with polishing off.
        self.append(Gtk.Separator())
        self._add_rules(settings)
        self.details.set_visible(settings.polish_enabled)
        self.enabled.connect("notify::active", self._toggled)
        self._key_origin = polish_origin(settings.polish_base_url)
        self.base_url.connect("changed", self._endpoint_changed)
        self.model.connect("changed", self._queue_save)
        self.api_key.connect("changed", self._queue_save)
        self.prompt_zh.get_buffer().connect("changed", self._queue_save)
        self.prompt_en.get_buffer().connect("changed", self._queue_save)
        self.connect("unmap", self._flush)
        self.provider.connect("changed", self._provider_changed)
        self._provider_changed(save=False)

    def _provider_changed(self, *_, save=True):
        using_chatgpt = self.provider.get_active_id() == "chatgpt"
        self.chatgpt.set_visible(using_chatgpt)
        for row in self.api_rows:
            row.set_visible(not using_chatgpt)
        self.latency_guidance.set_visible(not using_chatgpt)
        self.reasoning_notice.set_visible(not using_chatgpt)
        self._update_context_notice()
        if save:
            self._queue_save()

    def _endpoint_changed(self, entry):
        try:
            origin = polish_origin(entry.get_text().strip())
        except ValueError:
            origin = None
        if origin != self._key_origin:
            self._key_origin = origin
            self.api_key.set_text("")
            self._has_key = False
            if origin:
                try:
                    self._has_key = bool(ApiKeyStore.load(entry.get_text().strip()))
                except OSError:
                    self.status.set_text(tr("Could not read the saved API key.", "无法读取已保存的密钥。"))
            self.api_key.set_placeholder_text(tr("Saved for this service" if self._has_key else "Enter key for this service",
                                                 "已为此服务保存" if self._has_key else "请输入此服务的密钥"))
        self._update_context_notice()
        self._queue_save()

    def _update_context_notice(self):
        recipient = ("ChatGPT" if self.provider.get_active_id() == "chatgpt" else
                     self._key_origin or tr("the configured API service", "所设的 API 服务"))
        notice = tr(
            f"Previews and final polishing send up to 3 matching excerpts (300 characters total) from the recording window to {recipient}. Excerpts can include unrelated text on the same line.",
            f"预览和最终润色会向 {recipient} 发送录音窗口中最多 3 段匹配的原文（共 300 字以内），可能包含同一行里的无关文字。")
        self.context_notice.set_text(notice)
        self.context.update_property([Gtk.AccessibleProperty.DESCRIPTION], [notice])

    def _ready(self):
        if self.provider.get_active_id() == "chatgpt":
            return self.chatgpt.ready()
        return bool(self._has_key or self.api_key.get_text().strip())

    @staticmethod
    def _prompt_editor(parent, title, value):
        editor = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        editor.get_buffer().set_text(value)
        label = Gtk.Label(xalign=0, label=title)
        label.set_mnemonic_widget(editor)
        parent.append(label)
        scroll = Gtk.ScrolledWindow(min_content_height=130)
        scroll.set_child(editor)
        parent.append(scroll)
        return editor

    def _add_rules(self, settings):
        self.rules_enabled = Gtk.Switch(active=settings.app_rules_enabled, valign=Gtk.Align.CENTER)
        self.rules_enabled.connect("notify::active", self._queue_save)
        self.rules = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, monospace=True)
        self.rules.get_buffer().set_text(settings.app_rules)
        self.rules.get_buffer().connect("changed", self._queue_save)
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        example = setting_hint(tr(
            "One window class per line, e.g. code=code|PyTorch,SwiftUI",
            "每行一个窗口类名，例如 code=code|PyTorch,SwiftUI"))
        example.set_mnemonic_widget(self.rules)
        section.append(example)
        scroll = Gtk.ScrolledWindow(min_content_height=120)
        scroll.set_child(self.rules)
        section.append(scroll)
        section.append(setting_hint(tr(
            "Styles and terms apply to polishing. Use code, chat, mail, markdown, default or terminal. Terminal also skips automatic Enter.",
            "润色风格可选 code、chat、mail、markdown、default 或 terminal。terminal 还会跳过输入后的自动回车。")))
        self.append(preference_line(tr("Per-app rules", "应用规则"), self.rules_enabled))
        expander = Gtk.Expander(label=tr("Edit application rules", "编辑规则"))
        expander.set_child(section)
        self.append(expander)

    def _update_reasoning_notice(self, *_):
        try:
            _, notice = reasoning_policy(self.base_url.get_text(), self.model.get_text(),
                                         enabled=self.reasoning.get_active())
        except ValueError:
            notice = tr("Enter a valid endpoint URL.", "请填写有效的接口地址。")
        self.reasoning_notice.set_text(notice)

    def _values(self):
        zh_buffer = self.prompt_zh.get_buffer()
        prompt_zh = zh_buffer.get_text(zh_buffer.get_start_iter(),
                                       zh_buffer.get_end_iter(), True)
        en_buffer = self.prompt_en.get_buffer()
        prompt_en = en_buffer.get_text(en_buffer.get_start_iter(),
                                       en_buffer.get_end_iter(), True)
        rules = self.rules.get_buffer()
        settings = replace(self._settings, screen_context_enabled=self.context.get_active(),
            fcitx_enabled=self.fcitx.get_active(),
            app_rules_enabled=self.rules_enabled.get_active(),
            app_rules=rules.get_text(rules.get_start_iter(), rules.get_end_iter(), True),
            polish_enabled=self.enabled.get_active(), polish_reasoning_enabled=self.reasoning.get_active(),
            polish_provider=self.provider.get_active_id(), polish_chatgpt_model=self.chatgpt.model,
            polish_base_url=self.base_url.get_text().strip(),
            polish_model=self.model.get_text().strip(),
            polish_prompt_zh=prompt_zh, polish_prompt_en=prompt_en)
        return settings, self.api_key.get_text().strip() or None

    def _restore_prompts(self, *_):
        self._changing = True
        try:
            self.prompt_zh.get_buffer().set_text(DEFAULT_POLISH_PROMPT_ZH)
            self.prompt_en.get_buffer().set_text(DEFAULT_POLISH_PROMPT_EN)
        finally:
            self._changing = False
        self._queue_save()

    def _toggled(self, *_):
        if self._changing:
            return
        enabled = self.enabled.get_active()
        self.details.set_visible(enabled)
        if enabled and not self._ready():
            self.status.set_text(tr("Connect a service and choose a model.",
                                    "请连接服务并选择模型。"))
            return
        if self._save_now():
            self.status.set_text(tr("Voice polishing enabled." if enabled else "Voice polishing disabled.",
                                    "语音润色已开启。" if enabled else "语音润色已关闭。"))
        else:
            self._changing = True
            try:
                self.enabled.set_active(not enabled)
                self.details.set_visible(not enabled)
            finally:
                self._changing = False

    def _queue_save(self, *_):
        if self._changing:
            return
        self._dirty = True
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(500, self._run_save)

    def _run_save(self):
        self._save_source = 0
        self._save_now()
        return GLib.SOURCE_REMOVE

    def _save_now(self):
        if self._changing:
            return True
        if self.enabled.get_active() and not self._ready():
            self.status.set_text(tr("Connect a service and choose a model.",
                                    "请连接服务并选择模型。"))
            return False
        try:
            settings, key = self._values()
            self._save(settings, key)
            self._settings, self._has_key = settings, self._has_key or bool(key)
            # Immediate saves (toggle/test) supersede pending debounce work.
            # Only a confirmed save may mark the form clean.
            if self._save_source:
                GLib.source_remove(self._save_source)
                self._save_source = 0
            self._dirty = False
            self.status.set_text(tr("Saved automatically.", "已自动保存。"))
            return True
        except (ValueError, OSError) as error:
            self.status.set_text(str(error))
            return False

    def flush_edits(self):
        self._flush()
        return not self._dirty

    def _flush(self, *_):
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        # Unmapping can happen when the polishing page is left, not only when
        # the settings are dirty. Do not write the constructor-time snapshot
        # over newer application settings just because this widget disappeared.
        saved = not self._dirty or self._save_now()
        if saved and self.api_key.get_text():
            self._changing = True
            try:
                self.api_key.set_text("")
            finally:
                self._changing = False

    def _test_clicked(self, *_):
        if self._testing:
            return
        if not self._save_now():
            self._set_test_result(False)
            self.test_status.set_text(self.status.get_text() or tr(
                "Check the endpoint settings and try again.",
                "请检查接口设置后重试。"))
            self.test_status.set_visible(True)
            return
        try:
            settings, key = self._values()
            self._set_testing(True)
            self.test_status.set_text(tr("Testing endpoint…", "正在测试接口…"))
            self.test_status.set_visible(True)
            self._test(settings, key, self._tested)
        except (ValueError, OSError) as error:
            self._set_test_result(False)
            self.test_status.set_text(tr("Endpoint test failed: ", "接口测试失败：") + str(error))
            self.test_status.set_visible(True)

    def _tested(self, result, error):
        self._set_test_result(not error)
        if error:
            message = tr("Endpoint test failed: ", "接口测试失败：") + error
        else:
            message = tr("Endpoint works: ", "接口可用：") + (result or "")
        self.test_status.set_text(message)
        self.test_status.set_visible(True)

    def _set_testing(self, active):
        self._testing = active
        self.test_button.set_sensitive(not active)
        if active:
            self.test_button.set_label(tr("Testing…", "正在测试…"))

    def _set_test_result(self, success):
        self._testing = False
        self.test_button.set_sensitive(True)
        self.test_button.set_label(tr("Endpoint works ✓", "接口可用 ✓") if success else
                                   tr("Test failed — try again", "测试失败，可重试"))
