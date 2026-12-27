"""Personal vocabulary, recent recovery and the local 30-day input ledger."""
from datetime import datetime
import json
import sqlite3
from threading import Thread

from gi.repository import Gdk, GLib, Gtk

from doubao_input.i18n import tr
from doubao_input.personal import SUGGESTION_PROMPT, parse_suggestions
from doubao_input.polish import PolishClient, request_polish
from doubao_input.ui.style import apply_window_style


class PersonalWindow:
    def __init__(self, store, settings, api_key, recent, retry):
        self.store, self.settings, self.api_key = store, settings, api_key
        self.recent, self.retry = recent, retry
        self.window = None
        self.timer = 0
        self.dirty = False
        self.loading = False
        self.busy = False
        self.generation = 0
        self.preview_generation = 0
        self.limit = 100
        self.candidates = []
        self.choices = []
        self.correction_window = None

    def label(self, text):
        return Gtk.Label(label=text, xalign=0, wrap=True)

    def button(self, box, text, action):
        button = Gtk.Button(label=text)
        button.connect("clicked", lambda *_: action())
        box.append(button)
        return button

    def editor(self, height=150):
        text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        for side in ("top", "bottom", "left", "right"):
            getattr(text, "set_" + side + "_margin")(12)
        scroll = Gtk.ScrolledWindow(min_content_height=height, vexpand=True)
        scroll.set_child(text)
        return text, scroll

    def page(self, notebook, title, *, scroll=False):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + side)(16)
        if scroll:
            viewport = Gtk.ScrolledWindow(vexpand=True)
            viewport.set_child(box)
            notebook.append_page(viewport, Gtk.Label(label=title))
        else:
            notebook.append_page(box, Gtk.Label(label=title))
        return box

    def show(self, *, recent=False):
        if self.window is None:
            self.build()
        self.set_recent(self.recent.text)
        self.refresh()
        if recent:
            self.notebook.set_current_page(0)
        self.window.present()

    def set_recent(self, text, status=None):
        if self.window:
            self.recent_editor.get_buffer().set_text(text)
            self.update_review()
            if status is not None:
                self.recent_status.set_text(status)

    def toggle_review(self, button):
        self.recent.review_enabled = button.get_active()
        if not self.recent.review_enabled:
            self.recent.audio = b""
            self.recent.alternative = ""
        self.update_review()

    def update_review(self):
        recent = self.recent
        self.review_button.set_sensitive(bool(recent.audio) and not getattr(self, "reviewing", False))
        lines = []
        if recent.audio_counts:
            received, sent = recent.audio_counts
            lines.append(tr("Captured / sent / gap (ms)", "采集 / 已发送 / 差值（毫秒）")
                         + f"  {received/32:.1f} / {sent/32:.1f} / {(received-sent)/32:.1f}")
        if recent.alternative:
            lines.append(tr("Review  ", "复核结果  ") + recent.alternative)
        self.review_label.set_text("\n".join(lines))

    def review_audio(self):
        from doubao_input.voice_review import replay
        audio = self.recent.audio
        if not audio or getattr(self, "reviewing", False):
            return
        self.reviewing = True
        self.review_button.set_sensitive(False)
        self.review_label.set_text(tr("Reviewing…", "正在复核…"))

        def finish(text):
            self.reviewing = False
            if audio is self.recent.audio:
                self.recent.alternative = text
            if self.window:
                self.update_review()
                if not text and audio is self.recent.audio:
                    self.review_label.set_text(tr("Review failed", "复核失败"))

        def run():
            try:
                text = replay(audio)
            except Exception:
                text = ""
            GLib.idle_add(finish, text)

        Thread(target=run, daemon=True).start()

    def evaluate(self):
        from doubao_input.voice_review import edit_distance
        values = []
        for label, text in ((tr("ASR", "识别"), self.recent.original),
                            (tr("Output", "上屏"), self.recent.delivered),
                            (tr("Review", "复核"), self.recent.alternative)):
            if text:
                distance = edit_distance(self.recent.text, text)
                if distance is not None:
                    values.append(f"{label} {distance}")
        self.recent_status.set_text(tr("Character edits  ", "字符差异数  ") + " · ".join(values)
                                    if values else tr("Edit a short dictation first", "请先校正一条短听写"))

    def remember_phrases(self):
        recent = self.recent
        try:
            count = self.store.learn_phrases(recent.history_id, recent.delivered, recent.text)
        except (ValueError, OSError, sqlite3.Error):
            self.recent_status.set_text(tr("Enable history and edit short phrases without changing punctuation.",
                                           "请开启历史并修改短句，保留原标点。"))
            return
        recent.history_id = None
        self.refresh()
        self.recent_status.set_text(tr("Saved corrections", "已记住短句") + f" ×{count}")

    def learn_recent(self):
        from doubao_input.voice_review import single_edit
        recent = self.recent
        if not recent.learn_edits or not recent.history_id:
            return
        edit = single_edit(recent.delivered, recent.text)
        if edit:
            try:
                if self.store.enabled():
                    self.store.confirm_correction(recent.history_id, *edit)
                    recent.history_id = None
                    self.refresh_hotwords()
            except (OSError, ValueError, sqlite3.Error):
                self.recent_status.set_text(tr("Could not learn this edit", "未能记住这次修改"))

    def copy_recent(self):
        Gdk.Display.get_default().get_clipboard().set(self.text(self.recent_editor))
        self.learn_recent()

    def retry_recent(self):
        self.learn_recent()
        self.retry()

    def select(self, index):
        self.notebook.set_current_page(index)

    def build(self, host=None):
        self.window = host
        if host is None:
            self.window = Gtk.Window(title=tr("Vocabulary & history", "个人词汇与历史"),
                                     default_width=740, default_height=640)
            self.window.connect("close-request", self.close)
            apply_window_style(self.window)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        notebook = Gtk.Notebook(vexpand=True)
        self.notebook = notebook
        outer.append(notebook)
        recent = self.page(notebook, tr("Recent text", "最近文字"), scroll=True)
        recent.append(self.label(tr("Edit the latest text before copying or retrying.", "可编辑最近文字，再复制或重试输入。")))
        self.recent_editor, scroll = self.editor()
        self.recent_editor.get_buffer().connect("changed", lambda buffer: setattr(self.recent, "text", self.text(self.recent_editor)))
        recent.append(scroll)
        self.recent_status = self.label("")
        recent.append(self.recent_status)
        buttons = Gtk.Box(spacing=8)
        self.button(buttons, tr("Copy", "复制"), self.copy_recent)
        self.button(buttons, tr("Retry in 3 seconds", "三秒后重试"), self.retry_recent)
        recent.append(buttons)
        learn = Gtk.CheckButton(label=tr("Learn single-word edits on copy or retry this session",
                                        "本次运行中，复制或重试时学习单个词的修改"))
        learn.set_active(self.recent.learn_edits)
        learn.connect("toggled", lambda button: setattr(self.recent, "learn_edits", button.get_active()))
        recent.append(learn)
        recent.append(self.label(tr(
            "With history on, saved edits can send terms to Volcengine and matching context to your polishing provider.",
            "开启历史后，记住的纠正词可发给火山引擎，匹配的上下文可发给润色服务。")))
        retain = Gtk.CheckButton(label=tr("Keep the next and subsequent short recordings in memory this session",
                                         "本次运行中，从下一次起在内存保留最近一条短录音"))
        retain.set_active(self.recent.review_enabled)
        retain.connect("toggled", self.toggle_review)
        recent.append(retain)
        recent.append(self.label(tr(
            "Volcengine only, up to 30 seconds. Review resends audio without hotwords and may incur charges.",
            "仅火山引擎，限 30 秒。复核会将原音再次发给火山引擎，不带热词，可能产生费用。")))
        actions = Gtk.Box(spacing=8)
        self.review_button = self.button(actions, tr("Review audio", "原音复核"), self.review_audio)
        self.button(actions, tr("Compare with edited text", "以编辑结果评测"), self.evaluate)
        recent.append(actions)
        self.button(recent, tr("Remember edited phrases", "记住短句纠正"), self.remember_phrases)
        recent.append(self.label(tr("Exact phrases only. Polishing sends the corrected text. Clear history to forget.",
                                    "仅匹配完整短句。润色会发送纠正后的文字，清空历史可忘记。")))
        self.review_label = self.label("")
        self.review_label.set_selectable(True)
        recent.append(self.review_label)
        self.update_review()

        vocabulary = self.page(notebook, tr("Personal vocabulary", "个人词汇"), scroll=True)
        vocabulary.append(self.label(tr(
            "One term per line. Add an optional pronunciation with |, e.g. NovaNote | nova note. Volcengine receives selected spellings only.",
            "每行一词，可用 | 标注读音，例如 NovaNote | 诺瓦 note。火山引擎热词只接收选中的标准写法。")))
        self.words_editor, scroll = self.editor(130)
        self.words_editor.get_buffer().connect("changed", self.changed)
        vocabulary.append(scroll)
        self.auto_hotwords = Gtk.CheckButton(label=tr("Auto-select Fcitx5 hotwords",
                                                      "自动选择 Fcitx5 热词"))
        self.auto_hotwords.connect("toggled", self.toggle_auto_hotwords)
        vocabulary.append(self.auto_hotwords)
        vocabulary.append(self.label(tr(
            "Send up to 16 dictionary terms from recent dictations to Volcengine. Pausing history stops automatic selection.",
            "从近期听写中匹配词库，每次最多向火山引擎发送 16 个自动热词。暂停历史记录后停止自动选词。")))
        self.hotword_preview = self.label("")
        vocabulary.append(self.hotword_preview)
        buttons = Gtk.Box(spacing=8)
        self.local_button = self.button(buttons, tr("Local frequencies", "本地词频"), self.statistics)
        self.ai_button = self.button(buttons, tr("AI organize frequencies", "AI 整理高频词"), self.organize)
        vocabulary.append(buttons)
        vocabulary.append(self.label(tr("Counts cover 30 days of sent, polished text and confirmed corrections. Only terms and counts go to the polishing service when you use AI.", "统计近 30 天已发送的润色结果和已确认的纠正。AI 整理仅向润色服务发送候选词和次数。")))
        self.candidate_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        candidate_scroll = Gtk.ScrolledWindow(min_content_height=120, vexpand=True, visible=False)
        self.candidate_scroll = candidate_scroll
        candidate_scroll.add_css_class("list-scroll-edges")
        candidate_scroll.set_child(self.candidate_box); vocabulary.append(candidate_scroll)
        self.add_button = self.button(vocabulary, tr("Add selected terms", "添加所选词汇"), self.add_selected)
        self.add_button.set_visible(False)
        vocabulary.append(Gtk.Separator())
        vocabulary.append(self.label(tr("Confirmed correction memory", "已确认的纠错记忆")))
        vocabulary.append(self.label(tr("Only confirmed corrections and their context are remembered.", "只记住你在历史中确认的纠正及其语境。")))
        self.memory_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        memory_scroll = Gtk.ScrolledWindow(min_content_height=100, vexpand=True)
        memory_scroll.add_css_class("list-scroll-edges")
        memory_scroll.set_child(self.memory_box); vocabulary.append(memory_scroll)

        history = self.page(notebook, tr("30-day history", "30 天历史"))
        self.enabled = Gtk.CheckButton(label=tr("Keep dictation history for 30 days", "保留 30 天听写历史"))
        self.enabled.connect("toggled", self.toggle_history); history.append(self.enabled)
        history.append(self.label(tr("Stored locally and deleted on expiry. No audio or typing in other apps is recorded.", "仅存本机，到期自动删除。不记录音频或其他应用的键盘输入。")))
        buttons = Gtk.Box(spacing=8)
        self.button(buttons, tr("Refresh", "刷新"), self.refresh)
        self.button(buttons, tr("Clear history…", "清空历史…"), self.confirm_clear)
        history.append(buttons)
        self.metrics = self.label("")
        history.append(self.metrics)
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add_css_class("list-scroll-edges")
        scroll.set_child(self.history_box)
        history.append(scroll)
        self.load_more = self.button(history, tr("Load more", "加载更多"), self.more)
        self.feedback = self.label("")
        self.feedback.set_margin_start(16); self.feedback.set_margin_end(16); self.feedback.set_margin_bottom(12)
        outer.append(self.feedback)
        if host is None:
            self.window.set_child(outer)
        else:
            notebook.set_show_tabs(False)
            notebook.set_show_border(False)
            for page, title, link, target in (
                (recent, tr("Recent text", "最近文字"), tr("Dictation history", "听写历史"), 2),
                (vocabulary, tr("Vocabulary", "个人词汇"), None, None),
                (history, tr("Dictation history", "听写历史"), tr("Recent text", "最近文字"), 0),
            ):
                header = Gtk.Box(spacing=8)
                label = Gtk.Label(label=title, xalign=0, hexpand=True, wrap=True)
                label.add_css_class("settings-section-title")
                header.append(label)
                if link:
                    self.button(header, link, lambda index=target: self.select(index))
                page.prepend(header)
        return outer

    @staticmethod
    def text(editor):
        buffer = editor.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)

    @staticmethod
    def empty(box):
        while box.get_first_child():
            box.remove(box.get_first_child())

    def changed(self, *_):
        if self.loading:
            return
        self.dirty = True
        if self.timer:
            GLib.source_remove(self.timer)
        def save():
            self.timer = 0; self.flush(); return False
        self.timer = GLib.timeout_add(600, save)

    def flush(self):
        if not self.dirty:
            return True
        if self.timer:
            GLib.source_remove(self.timer); self.timer = 0
        try:
            self.store.save_words(self.text(self.words_editor))
            self.dirty = False
            self.refresh_hotwords()
            self.feedback.set_text(tr("Vocabulary saved automatically.", "个人词汇已自动保存。"))
            return True
        except Exception:
            self.feedback.set_text(tr("Check duplicate terms and readings. Use up to 200 lines, 80 characters each.", "保存失败，请检查重复词和读音。最多 200 行，每行 80 字。"))
            return False

    def refresh(self):
        self.loading = True
        try:
            if not self.dirty:
                lines = [f"{word} | {reading}" if reading else word
                         for word, reading in self.store.vocabulary().items()]
                self.words_editor.get_buffer().set_text("\n".join(lines))
            self.enabled.set_active(self.store.enabled())
            self.auto_hotwords.set_active(self.store.auto_hotwords_enabled())
            rows = self.store.history(limit=self.limit)
            from doubao_input.input_latency import latency_summary
            from doubao_input.personal_corrections import repeated_edits
            from doubao_input.voice_review import comparison_totals
            summary = latency_summary(rows)
            count, raw, output = comparison_totals(rows[:100])
            if count:
                summary += "\n" + tr(f"Edited samples {count} · Character edits: ASR {raw}, output {output}",
                                     f"已校正 {count} 条 · 字符差异合计：识别 {raw}，上屏 {output}")
            self.metrics.set_text(summary)
            self.empty(self.history_box)
            for source, target, count, example in repeated_edits(rows):
                self.button(self.history_box, tr("Review repeated edit", "检查重复纠正") + f" · {source} → {target} ×{count}",
                            lambda row=example, pair=(source, target): self.edit_correction(row, suggestion=pair))
            for item in rows:
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                status = tr("Input sent", "已发送输入操作") if item["status"] in ("sent", "attempted") else tr("Kept / not confirmed", "已保留／未确认输入")
                kind = tr("Polished", "已润色") if item["polished"] else tr("Original", "原文")
                box.append(self.label(f'{datetime.fromtimestamp(item["created"]).strftime("%Y-%m-%d %H:%M:%S")} · {kind} · {status}'))
                text = item["confirmed"] or item["output"]
                output = self.label(text); output.set_selectable(True); box.append(output)
                if item["confirmed"]:
                    box.append(self.label(tr("Correction confirmed by you", "你已确认纠正")))
                    expander = Gtk.Expander(label=tr("Before your correction", "确认前的文字"))
                    expander.set_child(self.label(item["output"])); box.append(expander)
                if item["original"] != item["output"]:
                    expander = Gtk.Expander(label=tr("Recognition original", "识别原文"))
                    original = self.label(item["original"]); original.set_selectable(True); expander.set_child(original); box.append(expander)
                    self.button(box, tr("Restore original to Recent text", "撤销润色并放入最近文字"),
                                lambda original=item["original"]: self.restore_original(original))
                self.button(box, tr("Use in Recent text", "放入最近文字"), lambda text=text: self.use_recent(text))
                self.button(box, tr("Correct & remember…", "纠正并记住…"), lambda item=item, output=output: self.edit_correction(item, output))
                timing = json.loads(item["timing_data"])
                if timing:
                    box.append(self.label(tr("After stop: ASR / polish / input / total (ms): ", "结束录音后：识别／润色／输入／总耗时（毫秒）：") + " / ".join(str(timing.get(key, 0)) for key in ("asr", "polish", "delivery", "total"))))
                box.append(Gtk.Separator()); self.history_box.append(box)
            self.load_more.set_visible(len(rows) >= self.limit)
            if not rows:
                self.history_box.append(self.label(tr("No dictations yet.", "暂无听写历史。")))
            self.empty(self.memory_box)
            memories = self.store.corrections()
            self.refresh_hotwords()
            self.hit_labels = {}
            for item in memories:
                row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                row.append(self.label(item["recognized"] + " → " + item["corrected"]))
                row.append(self.label(item["context"]))
                self.hit_labels[item["key"]] = self.label(tr("Select Local frequencies for match counts", "点击本地词频查看命中统计"))
                row.append(self.hit_labels[item["key"]])
                self.button(row, tr("Forget", "忘记"), lambda key=item["key"]: self.forget_correction(key))
                self.memory_box.append(row)
            if not memories:
                self.memory_box.append(self.label(tr("No confirmed corrections yet.", "暂无已确认的纠错记忆。")))
        except Exception:
            self.feedback.set_text(tr("Could not read local vocabulary or history.", "无法读取本地词汇或历史。"))
        finally:
            self.loading = False

    def refresh_hotwords(self):
        from doubao_input.personal_corrections import hotword_context
        self.preview_generation += 1
        generation = self.preview_generation

        def display(words):
            if generation == self.preview_generation:
                self.hotword_preview.set_text(tr("Official ASR hotword preview: ", "官方 ASR 热词预览：")
                                              + (" · ".join(words) or tr("None", "暂无")))
            return False

        def load():
            try:
                from doubao_input.product_vocabulary import session_words
                context = hotword_context(session_words(self.store))
                words = [item["word"] for item in json.loads(context)["hotwords"]] if context else []
            except Exception:
                words = [tr("Preview unavailable", "预览不可用")]
            GLib.idle_add(display, words)

        self.hotword_preview.set_text(tr("Loading hotword preview…", "正在加载热词预览…"))
        Thread(target=load, daemon=True).start()

    def toggle_auto_hotwords(self, *_):
        if self.loading:
            return
        try:
            self.store.set_auto_hotwords(self.auto_hotwords.get_active())
            self.refresh_hotwords()
        except Exception:
            self.loading = True
            self.auto_hotwords.set_active(not self.auto_hotwords.get_active())
            self.loading = False
            self.feedback.set_text(tr("Could not update hotwords.", "无法更新热词。"))

    def toggle_history(self, *_):
        if not self.loading:
            try:
                self.store.set_enabled(self.enabled.get_active())
                self.refresh_hotwords()
            except Exception:
                self.feedback.set_text(tr("Could not save history preference.", "历史记录设置保存失败。"))

    def forget_correction(self, key):
        try:
            self.store.forget_correction(key); self.refresh()
            self.feedback.set_text(tr("Correction forgotten.", "已忘记这条纠错记忆。"))
        except Exception:
            self.feedback.set_text(tr("Could not remove correction memory.", "无法删除纠错记忆。"))

    def use_recent(self, text):
        self.recent.reset_review()
        self.set_recent(text, "")
        self.select(0)

    def restore_original(self, original):
        self.use_recent(original)
        self.feedback.set_text(tr("Original restored in Recent text. Other apps are unchanged.",
                                  "原文已恢复到最近文字，其他应用中的文字保持不变。"))

    def edit_correction(self, item, selected_label=None, suggestion=None):
        from doubao_input.personal_corrections import confirmation
        if self.correction_window:
            self.correction_window.present(); return
        dialog = Gtk.Window(title=tr("Confirm & remember a correction", "确认并记住这次纠正"), transient_for=self.window, modal=True, default_width=540)
        self.correction_window = dialog
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + side)(20)
        current = item["confirmed"] or item["output"]
        sample_scroll = Gtk.ScrolledWindow(min_content_height=70, max_content_height=120)
        sample = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        sample.set_top_margin(10); sample.set_left_margin(10)
        sample.get_buffer().set_text(current)
        sample_scroll.set_child(sample); box.append(sample_scroll)
        box.append(self.label(tr("Select the wrong word below to fill it in, then enter the correct spelling.", "选中错词即可带入，再填写正确写法。")))
        box.append(self.label(tr("Misrecognized word or phrase", "误识别的词或短语")))
        source = Gtk.Entry(placeholder_text=tr("For example: Midjourney", "例如：Midjourney")); box.append(source)
        box.append(self.label(tr("Correct spelling", "正确写法")))
        target = Gtk.Entry(placeholder_text=tr("For example: Midscene", "例如：Midscene")); box.append(target)
        box.append(self.label(tr("After confirmation", "确认后的文字")))
        preview = self.label("")
        preview_scroll = Gtk.ScrolledWindow(min_content_height=60, max_content_height=120)
        preview_scroll.set_child(preview); box.append(preview_scroll)
        box.append(self.label(tr("Future polishing uses the example context to help avoid unrelated replacements. No other app's typing is monitored.", "之后润色会参考示例语境，减少误改其他地方的词。不监控其他应用的键盘输入。")))
        error = self.label(""); box.append(error)
        buttons = Gtk.Box(spacing=8); box.append(buttons)
        def close(*_):
            self.correction_window = None; dialog.destroy()
        self.button(buttons, tr("Cancel", "取消"), close)
        def confirm():
            try:
                self.store.confirm_correction(item["id"], source.get_text(), target.get_text(), selection[0])
                close(); self.refresh()
                self.feedback.set_text(tr("Correction remembered. Future matching contexts can use it.", "已记住这次纠正，之后遇到相似语境时参考。"))
            except Exception:
                error.set_text(tr("Could not confirm. Check both terms and refresh the history entry.", "无法确认，请检查两个词，并确认这条历史仍然存在。"))
        button = self.button(buttons, tr("Confirm & remember", "确认并记住"), confirm)
        button.add_css_class("suggested-action"); button.set_sensitive(False)
        def changed(*_):
            try:
                value = confirmation(item["original"], current, source.get_text(), target.get_text(), selection[0])[2]
                preview.set_text(value); button.set_sensitive(True)
            except ValueError:
                preview.set_text(tr("Enter a term from this entry and its correct spelling. Review before confirming.", "填写这条记录中出现的词和正确写法，检查后再确认。")); button.set_sensitive(False)
        selection = [None]
        def source_changed(*_):
            selection[0] = None; changed()
        def selected(label, *_):
            bounds = label.get_selection_bounds()
            if len(bounds) == 3:
                if not bounds[0]:
                    return
                bounds = bounds[1:]
            if bounds and len(bounds) == 2 and bounds[0] != bounds[1]:
                start, end = sorted(bounds)
                term = current[start:end]
                if 0 < len(term) <= 80 and "\n" not in term:
                    source.set_text(term); selection[0] = (start, end); changed()
        source.connect("changed", source_changed); target.connect("changed", changed)
        def buffer_selected(buffer, *_):
            bounds = buffer.get_selection_bounds()
            if len(bounds) == 2:
                start, end = sorted(iterator.get_offset() for iterator in bounds)
                term = current[start:end]
                if 0 < len(term) <= 80 and "\n" not in term:
                    source.set_text(term); selection[0] = (start, end); changed()
        sample.get_buffer().connect("mark-set", buffer_selected)
        if suggestion:
            source.set_text(suggestion[0]); target.set_text(suggestion[1])
        if selected_label:
            selected(selected_label)
        changed(); dialog.set_child(box)
        dialog.connect("close-request", lambda *_: (close(), True)[1])
        dialog.present()

    def more(self):
        self.limit += 100; self.refresh()

    def confirm_clear(self):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.OK_CANCEL, text=tr("Clear all local input history? Vocabulary and correction memory are retained.", "清空全部本地输入历史？个人词汇和纠错记忆会保留。"))
        def response(window, choice):
            if choice == Gtk.ResponseType.OK:
                try:
                    self.generation += 1; self._set_busy(False)
                    self.store.clear_history(); self.candidates = []; self.render_candidates(); self.refresh()
                    self.feedback.set_text(tr("Local history cleared.", "本地历史已清空。"))
                except Exception:
                    self.feedback.set_text(tr("Could not clear local history.", "本地历史清空失败。"))
            window.destroy()
        dialog.connect("response", response); dialog.present()

    def _set_busy(self, busy):
        self.busy = busy
        self.local_button.set_sensitive(not busy)
        self.ai_button.set_sensitive(not busy)

    def statistics(self, then=None):
        if self.busy:
            return
        self._set_busy(True)
        token = self.generation = self.generation + 1
        self.feedback.set_text(tr("Counting terms locally…", "正在本机统计词频…"))

        def done(result):
            if token != self.generation:
                return False
            self._set_busy(False)
            if result is None:
                self.feedback.set_text(tr("Could not calculate local frequencies.", "本地词频统计失败。"))
                return False
            self.candidates, stats = result
            self.render_candidates()
            for key, (hits, matches) in stats.items():
                if key in self.hit_labels:
                    self.hit_labels[key].set_text(tr("Since confirmation, target present / matching inputs",
                        "确认后，润色含目标词／原文匹配次数") + f" · {hits}/{matches}")
            self.feedback.set_text(tr("Select useful candidates before adding.", "请选择有用的本地候选再添加。")
                if self.candidates else tr("No repeated terms yet.", "暂无重复词汇。"))
            if then and self.candidates:
                then()
            return False

        def worker():
            try:
                result = self.store.candidates(), self.store.correction_stats()
            except Exception:
                result = None
            GLib.idle_add(done, result)
        Thread(target=worker, name="local-frequencies", daemon=True).start()

    def render_candidates(self):
        self.candidate_scroll.set_visible(bool(self.candidates))
        self.add_button.set_visible(bool(self.candidates))
        self.empty(self.candidate_box); self.choices = []
        for term, count in self.candidates:
            check = Gtk.CheckButton(label=f"{term} · {count}")
            self.choices.append((term, check)); self.candidate_box.append(check)

    def organize(self):
        if self.busy or not self.flush():
            return
        self.statistics(self._send_candidates)

    def _send_candidates(self):
        try:
            key = self.api_key()
        except Exception:
            key = ""
        if not key:
            self.feedback.set_text(tr("Configure your polishing service first.", "请先配置润色服务。")); return
        snapshot, settings = list(self.candidates), self.settings()
        self._set_busy(True)
        token = self.generation = self.generation + 1
        self.feedback.set_text(tr("AI is organizing candidate term counts…", "AI 正在整理候选词频…"))
        def done(result):
            if token != self.generation:
                return False
            self._set_busy(False)
            if result is None:
                self.feedback.set_text(tr("AI organization failed. Local candidates remain available.", "AI 整理失败，本地候选仍可使用。"))
            else:
                self.candidates = [(term, count) for term, count in snapshot if term in result]
                self.render_candidates(); self.feedback.set_text(tr("Review and select AI suggestions before adding.", "请检查并选择 AI 候选，再添加。"))
            return False
        def worker():
            try:
                content = request_polish(PolishClient(), settings, key, json.dumps([{"term": term, "count": count} for term, count in snapshot], ensure_ascii=False),
                    prompt=SUGGESTION_PROMPT, timeout=25)
                result = parse_suggestions(content, snapshot)
            except Exception:
                result = None
            GLib.idle_add(done, result)
        Thread(target=worker, name="personal-vocabulary-ai", daemon=True).start()

    def add_selected(self):
        selected = [term for term, check in self.choices if check.get_active()]
        if not selected:
            return
        self.words_editor.get_buffer().set_text(self.text(self.words_editor) + "\n" + "\n".join(selected))
        if self.flush():
            self.refresh(); self.render_candidates()

    def release(self):
        self.preview_generation += 1
        if self.correction_window:
            self.correction_window.close()
        self.generation += 1
        self._set_busy(False)
        self.store.release_statistics()

    def close(self, *_):
        if not self.flush():
            return True
        self.release()
        self.window.set_visible(False)
        return True
