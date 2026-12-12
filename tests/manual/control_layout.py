"""Opt-in GTK layout regression; no recording, login, input or settings writes.

PYTHONPATH=src .venv/bin/python tests/manual/control_layout.py
"""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from doubao_input.doubao.app_state import AppState, LoginStatus
from doubao_input.i18n import set_language, tr
from doubao_input.ui.control_window import ControlWindow
from doubao_input.ui.setup_actions import SetupActions
from doubao_input.updates import UpdateInfo


def main():
    Gtk.init()
    for language in ("en", "zh_CN"):
        set_language(language)
        summary = {"asr_provider": "volcengine"}
        actions = SetupActions(lambda: None, lambda: None, lambda: None, lambda: False,
                               summary=lambda: summary)
        state = AppState()
        control = ControlWindow(state, lambda: None, lambda: None,
                                lambda: None, actions=actions)
        control._ensure_window()
        control.set_update(UpdateInfo("9.9.9", "https://github.com/quanru/doubao-say/releases/tag/v9.9.9"))
        assert control._update_button.get_visible()
        assert "9.9.9" in control._update_button.get_tooltip_text()
        control.window.realize()
        root = control.window.get_child()
        minimum = root.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        assert minimum <= 400, (language, "minimum width", minimum)
        back, forward = control._back_button, control._next_button
        assert back.get_icon_name() == "go-previous-symbolic"
        assert back.get_tooltip_text() == tr("Previous step", "上一步")
        assert forward.get_child().get_first_child().get_text() == tr("Next", "继续")
        assert forward.get_child().get_last_child().get_icon_name() == "go-next-symbolic"
        assert control._progress.get_mode() == Gtk.LevelBarMode.DISCRETE
        assert control._progress.get_max_value() == 4
        for index, name in enumerate(control._pages):
            control._stack.set_visible_child_name(name)
            assert control._stack.get_visible_child_name() == name
            assert control._step_label.get_text() == control._page_titles[name]
            assert control._counter.get_text() == f"{index + 1} / 4"
            assert control._progress.get_value() == index + 1
            assert control._start_button.get_visible() == (name == "voice")
            assert not control._start_button.is_ancestor(control._scroll)
            assert back.get_visible() == back.get_sensitive() == (index > 0)
            assert forward.get_visible() == forward.get_sensitive() == (name in ("microphone", "trigger"))
            for width in (400, 609, 680):
                height = root.measure(Gtk.Orientation.VERTICAL, width)[1]
                root.allocate(width, height, -1, None)
                for widget in (back, control._step_label, control._progress, forward):
                    if not widget.get_visible():
                        continue
                    valid, bounds = widget.compute_bounds(root)
                    assert valid and bounds.get_x() >= 0
                    assert bounds.get_x() + bounds.get_width() <= root.get_width() + 1, (
                        language, name, width, bounds.get_x(), bounds.get_width())
                    if widget == control._progress:
                        assert abs(2 * bounds.get_x() + bounds.get_width() - root.get_width()) <= 2
                    elif isinstance(widget, Gtk.Button):
                        assert bounds.get_width() >= 44 and bounds.get_height() >= 44
        control._stack.set_visible_child_name("account")
        state.login_status = LoginStatus.LOGGED_IN
        control.refresh()
        assert not back.get_visible() and forward.get_visible() and forward.get_sensitive()
        forward.emit("clicked")
        assert not forward.has_css_class("suggested-action")
        assert control._step_label.get_text() == tr("Microphone", "麦克风")
        summary["microphone_active"] = True
        control.refresh()
        assert back.get_visible() and forward.get_visible()
        assert not back.get_sensitive() and not forward.get_sensitive()
        assert not control._mic_button.get_sensitive()
        summary.update(microphone_active=False, microphone_ok=True)
        control.refresh()
        assert forward.get_sensitive() and control._mic_button.get_sensitive()
        assert forward.has_css_class("suggested-action")
        forward.emit("clicked")
        forward.emit("clicked")
        assert control._progress.get_value() == 4 and not forward.get_visible()
        back.emit("clicked")
        assert control._progress.get_value() == 3 and forward.get_visible()
        control.destroy()
        print(f"PASS: {language} four pages, segmented navigation at 400/609/680 px")


if __name__ == "__main__":
    main()
