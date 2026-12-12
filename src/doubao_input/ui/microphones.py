"""Discover PipeWire inputs only while their selector is on screen."""
from threading import Thread

from gi.repository import GLib, Gtk

from doubao_input.i18n import tr


def choices(selected, discovered):
    sources = [("", tr("System default", "系统默认")), *discovered]
    if selected and selected not in dict(sources):
        sources.append((selected, tr("Saved device (unavailable)", "已保存设备（当前不可用）")))
    return sources


def populate(widget, sources, selected):
    widget.set_model(Gtk.StringList.new([label for _, label in sources]))
    widget.set_selected([key for key, _ in sources].index(selected))


class MicrophoneScan:
    """Never run pw-dump or wait for its timeout on the GTK thread."""
    def __init__(self, selector, discover, apply, button=None):
        self.selector = selector
        self.discover = discover
        self.apply = apply
        self.button = button
        self.running = False
        self.rescan = False
        selector.connect("map", lambda *_: self.start())
        selector.connect("unmap", self._unmapped)
        if button is not None:
            button.connect("clicked", lambda *_: self.start(announce=True))

    def _unmapped(self, *_):
        self.rescan = self.running

    def start(self, *, announce=False):
        if self.running:
            return
        self.rescan = False
        self.running = True
        if self.button is not None:
            self.button.set_sensitive(False)

        def worker():
            try:
                devices = self.discover()
            except (OSError, ValueError):
                devices = []
            GLib.idle_add(self._complete, devices, announce)

        Thread(target=worker, name="microphone-discovery", daemon=True).start()

    def _complete(self, discovered, announce):
        self.running = False
        if self.button is not None:
            self.button.set_sensitive(True)
        if self.selector.get_mapped():
            if self.rescan:
                self.start()
            else:
                self.apply(discovered, announce=announce)
        return GLib.SOURCE_REMOVE
