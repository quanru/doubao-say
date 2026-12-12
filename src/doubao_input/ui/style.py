"""Shared, theme-aware styling for Doubao Say's ordinary GTK windows."""
from gi.repository import Gtk


_CSS = """
.doubao-window scrolledwindow.list-scroll-edges > undershoot.top {
  background: linear-gradient(to bottom, @theme_bg_color, alpha(@theme_bg_color, 0));
  box-shadow: none;
}

.doubao-window scrolledwindow.list-scroll-edges > undershoot.bottom {
  background: linear-gradient(to top, @theme_bg_color, alpha(@theme_bg_color, 0));
  box-shadow: none;
}

.doubao-window {
  font-size: 15px;
}

.doubao-window .app-header {
  margin-bottom: 2px;
}

.doubao-window .app-title {
  font-size: 24px;
  font-weight: 700;
}

.doubao-window .step-navigation {
  min-height: 44px;
}

.doubao-window .step-navigation button {
  min-width: 44px;
  min-height: 44px;
  padding: 0;
  border: none;
  border-radius: 999px;
  background: alpha(@theme_fg_color, 0.065);
  box-shadow: none;
  text-shadow: none;
  font-weight: 600;
}

.doubao-window .step-navigation button.step-next {
  padding: 0 14px 0 19px;
}

.doubao-window .step-navigation button:hover:not(:disabled) {
  background: alpha(@theme_fg_color, 0.12);
}

.doubao-window .step-navigation button.suggested-action:not(:disabled) {
  background: mix(@theme_selected_bg_color, @theme_fg_color, 0.22);
  color: @theme_selected_fg_color;
}

.doubao-window .step-navigation button.suggested-action:hover:not(:disabled) {
  background: shade(mix(@theme_selected_bg_color, @theme_fg_color, 0.22), 0.93);
}

.doubao-window .step-navigation button:active:not(:disabled) {
  opacity: 0.82;
}

.doubao-window .step-count {
  font-size: 14px;
  font-weight: 500;
  opacity: 0.72;
}

.doubao-window .step-current {
  font-size: 15px;
  font-weight: 700;
}

.doubao-window .step-navigation levelbar trough {
  padding: 0;
  background: none;
  border: none;
}

.doubao-window .step-navigation levelbar block {
  min-height: 4px;
  min-width: 27px;
  margin: 0 2px;
  border: none;
  border-radius: 4px;
  background: alpha(@theme_fg_color, 0.13);
}

.doubao-window .step-navigation levelbar block.filled {
  background: mix(shade(@theme_selected_bg_color, 1.2), @theme_fg_color, 0.32);
}

.doubao-window .setup-card,
.doubao-window .polish-card {
  background-color: alpha(@theme_fg_color, 0.04);
  border: 1px solid alpha(@theme_fg_color, 0.09);
  border-radius: 18px;
  padding: 16px;
}

.doubao-window .polish-card {
  margin-top: 8px;
}

.doubao-window .step-title {
  font-size: 26px;
  font-weight: 750;
}

.doubao-window .supporting-copy {
  opacity: 0.82;
}

.doubao-window button {
  min-height: 40px;
  border-radius: 12px;
  padding-left: 14px;
  padding-right: 14px;
}

.doubao-window button.suggested-action:active:not(:disabled) {
  box-shadow: inset 0 2px 4px alpha(@theme_fg_color, 0.24);
  opacity: 0.82;
}

.doubao-window entry,
.doubao-window dropdown,
.doubao-window spinbutton,
.doubao-window textview {
  border-radius: 10px;
}

.doubao-window .inline-feedback,
.doubao-window .window-feedback {
  background-color: alpha(@accent_bg_color, 0.13);
  border-radius: 10px;
  padding: 10px 12px;
}

.doubao-window .settings-sidebar {
  padding: 14px 8px;
  background-color: alpha(@theme_fg_color, 0.035);
  font-size: 0.95em;
}

.doubao-window .settings-sidebar row {
  padding: 10px;
  margin: 2px 0;
  border-radius: 9px;
}

.doubao-window .settings-sidebar row:selected {
  background-color: alpha(@theme_selected_bg_color, 0.17);
  color: @theme_fg_color;
  font-weight: 600;
}

.doubao-window .settings-selector {
  margin: 12px 16px 0;
}

.doubao-window .settings-section-title {
  font-size: 16px;
  font-weight: 700;
}

.doubao-window .preferences-group {
  background-color: alpha(@theme_fg_color, 0.04);
  border: 1px solid alpha(@theme_fg_color, 0.08);
  border-radius: 14px;
  padding: 12px 14px;
}

.doubao-window .preferences-group button,
.doubao-window .preferences-header button,
.doubao-window .polish-card button {
  min-height: 32px;
  padding: 3px 10px;
  border-radius: 9px;
}

.doubao-window .polish-card textview {
  padding: 10px;
}

.doubao-window .preferences-group expander,
.doubao-window .polish-card expander {
  background: none;
  padding: 4px 0;
}

.doubao-window .preferences-line {
  min-height: 32px;
}

.doubao-window .setting-hint {
  font-size: 0.93em;
  opacity: 0.82;
}

.doubao-window .settings-row {
  background-color: alpha(@theme_fg_color, 0.035);
  border-radius: 12px;
  padding: 10px 12px;
}

.doubao-window expander {
  background-color: alpha(@theme_fg_color, 0.035);
  border-radius: 12px;
  padding: 10px 12px;
}
"""

_provider = None
_display = None


def apply_window_style(window):
    """Apply the shared style once per display and scope it to this window."""
    global _provider, _display
    window.add_css_class("doubao-window")
    display = window.get_display()
    if _provider is not None and _display == display:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _provider, _display = provider, display


def setting_hint(text):
    label = Gtk.Label(label=text, xalign=0, wrap=True)
    label.add_css_class("setting-hint")
    return label


def feedback_label(*, selectable=False):
    """Reserve space for feedback only when there is a message."""
    label = Gtk.Label(xalign=0, wrap=True, selectable=selectable, visible=False)
    label.connect("notify::label", lambda item, _: item.set_visible(bool(item.get_text())))
    return label


def preference_line(label, widget, *, target=None):
    line = Gtk.Box(spacing=12)
    line.add_css_class("preferences-line")
    text = Gtk.Label(label=label, xalign=0, hexpand=True, wrap=True)
    text.set_mnemonic_widget(target or widget)
    widget.set_valign(Gtk.Align.CENTER)
    line.append(text)
    line.append(widget)
    return line
