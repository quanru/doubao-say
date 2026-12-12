"""Adaptive sidebar for settings, with one selection shared by both layouts."""
from gi.repository import Gtk

from doubao_input.i18n import tr


class SettingsNavigation:
    def __init__(self, window, change, *, personal):
        self.change = change
        self.current = None
        self.pages = [
            ("general", tr("General", "通用"), "preferences-system-symbolic"),
            ("recognition", tr("Recognition", "语音识别"), "audio-input-microphone-symbolic"),
            ("shortcuts", tr("Shortcuts", "快捷键"), "input-keyboard-symbolic"),
            ("polishing", tr("Voice polishing", "语音润色"), "document-edit-symbolic"),
        ]
        if personal:
            self.pages.extend([
                ("vocabulary", tr("Vocabulary", "个人词汇"), "accessories-dictionary-symbolic"),
                ("history", tr("Dictation history", "听写历史"), "document-open-recent-symbolic"),
            ])
        self.pages.extend([
            ("appearance", tr("Appearance", "外观"), "applications-graphics-symbolic"),
            ("about", tr("About", "关于"), "help-about-symbolic"),
        ])
        self.names = [name for name, _, _ in self.pages]
        self.root = Gtk.Box()
        window.set_child(self.root)
        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.add_css_class("settings-sidebar")
        for _, title, icon in self.pages:
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Image.new_from_icon_name(icon))
            row.append(Gtk.Label(label=title, xalign=0))
            self.sidebar.append(row)
        self.rail = Gtk.ScrolledWindow(min_content_width=146)
        self.rail.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.rail.set_child(self.sidebar)
        self.root.append(self.rail)
        self.divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.root.append(self.divider)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.root.append(self.body)
        self.dropdown = Gtk.DropDown.new_from_strings([title for _, title, _ in self.pages])
        self.dropdown.set_tooltip_text(tr("Settings page", "设置页面"))
        self.dropdown.add_css_class("settings-selector")
        self.body.append(self.dropdown)
        self.stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False, vexpand=True)
        self.body.append(self.stack)
        self.sidebar.connect("row-selected", self._row_selected)
        self.dropdown.connect("notify::selected", self._dropdown_selected)
        self._layout(None, window.get_default_size()[0], 0)
        window.connect("realize", lambda w: w.get_surface().connect("layout", self._layout))

    def _layout(self, _surface, width, _height):
        wide = width >= 680
        self.rail.set_visible(wide)
        self.divider.set_visible(wide)
        self.dropdown.set_visible(not wide)

    def _row_selected(self, _list, row):
        if row is not None:
            self.select(self.names[row.get_index()])

    def _dropdown_selected(self, dropdown, _spec):
        self.select(self.names[dropdown.get_selected()])

    def select(self, name):
        if self.current == name:
            return
        index = self.names.index(name)
        self.current = name
        self.sidebar.select_row(self.sidebar.get_row_at_index(index))
        self.dropdown.set_selected(index)
        self.change(name)

    def add_page(self, name):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        for side in ("start", "end", "top", "bottom"):
            getattr(content, "set_margin_" + side)(16 if side in ("start", "end") else 20)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(content)
        self.stack.add_named(scroll, name)
        return content
