"""Exercise GTK settings navigation without hardware, accounts or desktop input."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread, main_thread
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from safety import hard_deadline
from doubao_input.i18n import set_language
from doubao_input.personal import PersonalStore
from doubao_input.result import RecentResult
from doubao_input.settings import Settings
from doubao_input.ui.personal_window import PersonalWindow
from doubao_input.ui.settings_window import SettingsWindow


def drain(ms=100):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def check(language, directory):
    set_language(language)
    store = PersonalStore(Path(directory) / "test.sqlite3")
    saved = []
    recent = RecentResult(text="Example")
    gate = Event()
    calls = []

    def discover():
        calls.append(current_thread())
        first = len(calls) == 1
        gate.wait(3)
        return [("old" if first else "new", "Synthetic microphone")]

    with patch("doubao_input.ui.settings_window.microphones", discover):
        view = SettingsWindow(None, Settings(language=language, polish_enabled=True,
                              polish_model="demo", polish_base_url="https://example.invalid/v1"),
                              saved.append, polish_has_key=lambda: True,
                              save_polish=lambda value, key: saved.append(value),
                              personal_factory=lambda: PersonalWindow(
                                  store, lambda: view._settings, lambda: "", recent, lambda: None))
    try:
        view.show()
        drain()
        nav = view.navigation
        assert len(nav.names) == 8 and nav.rail.get_visible()
        assert view.polish is None and view.personal is None and not calls
        view.select_page("recognition")
        drain()
        assert calls and calls[0] is not main_thread() and view._scan.running
        view.select_page("general")
        view.select_page("recognition")
        gate.set()
        drain(300)
        assert len(calls) == 2 and view.sources[-1][0] == "new" and not saved
        view.window.set_default_size(400, 580)
        drain(200)
        assert nav.dropdown.get_visible() and not nav.rail.get_visible()
        for i, name in enumerate(nav.names):
            nav.dropdown.set_selected(i)
            drain()
            assert nav.current == name and nav.sidebar.get_selected_row().get_index() == i
            assert view.window.get_width() <= 400, (language, name, view.window.get_width())
            page = nav.stack.get_visible_child()
            if isinstance(page, Gtk.ScrolledWindow):
                adj = page.get_hadjustment()
                assert adj.get_upper() <= adj.get_page_size() + 1, (name, adj.get_upper())
        view.select_page("polishing")
        view.polish.model.set_text("edited-model")
        view.select_page("general")
        view.copy_after_input.set_active(not view.copy_after_input.get_active())
        assert saved[-1].polish_model == "edited-model"
        assert saved[-1].copy_after_input == view.copy_after_input.get_active()
        view.select_page("vocabulary")
        view.personal.words_editor.get_buffer().set_text("Demo")
        view.open_page("result")
        assert view.personal.notebook.get_current_page() == 0
        assert view.personal.text(view.personal.recent_editor) == "Example"
        assert view.flush_edits() and store.words() == ["Demo"]
        view.select_page("vocabulary")
        view.personal.words_editor.get_buffer().set_text("a" * 81)
        view.select_page("general")
        view.window.close()
        assert nav.current == "vocabulary" and view.window.get_visible()
        assert view.personal.text(view.personal.words_editor) == "a" * 81
        view.personal.words_editor.get_buffer().set_text("Restored")
        gate.clear()
        view.select_page("recognition")
        drain()
        assert view._scan.running
        view.window.close()
        gate.set()
        drain()
        assert not view.window.get_visible() and store.words() == ["Restored"]
        assert not view._scan.running
        print(f"PASS: {language} eight settings pages, responsive layout, deferred discovery and saved drafts")
    finally:
        gate.set()
        view.window.destroy()


if __name__ == "__main__":
    Gtk.init()
    with hard_deadline():
        for language in ("en", "zh_CN"):
            with TemporaryDirectory() as folder:
                check(language, folder)
