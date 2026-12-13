"""Recording overlay: bottom-anchored on layer-shell, WM-positioned on X11.

The public methods are safe to call from worker threads. GTK work is
marshalled to the main loop while audio samples remain plain Python state
until the next animation frame.
"""
from __future__ import annotations

import logging
import math
import threading
import time
import tomllib
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING
from doubao_input.ui.x11_stacking import X11Stacking
from doubao_input.i18n import tr
from doubao_input.ui.voice_motion import VoiceMotion
from doubao_input.product import VERSION
from doubao_input.trigger.backend import trigger_backend

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # type: ignore
from doubao_input.ui.overlay_render import hex_to_rgb, render_waveform

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell  # type: ignore
except (ImportError, ValueError):
    Gtk4LayerShell = None

if TYPE_CHECKING:
    from doubao_input.doubao.app_state import AppState

logger = logging.getLogger(__name__)

# Voxtype's 400x48 OSD gains one compact line for the live transcript.
OVERLAY_WIDTH = 400
OVERLAY_HEIGHT = 86
BOTTOM_MARGIN = 24
CORNER_PX = 12

CANVAS_WIDTH = 368
CANVAS_HEIGHT = 31
TICK_MS = 33

DEFAULT_THEME = {
    "accent": "#7aa2f7",
    "background": "#1a1b26",
    "muted": "#414868",
    "red": "#f7768e",
    "yellow": "#e0af68",
    "green": "#9ece6a",
    "bright_foreground": "#c0caf5",
}

STATE_BORDER_KEYS = {
    "idle": "muted",
    "starting": "yellow",
    "recording": "accent",
    "stopping": "yellow",
}


class Overlay:
    """Non-activating recording overlay with waveform, meter and live text."""

    def __init__(self, app_state: AppState | None = None) -> None:
        self._main_thread_id = threading.get_ident()
        self.reduced_motion = False
        self.waveform_style = "bars"
        self._app_state = app_state
        self._window: Gtk.Window | None = None
        self._x11_stacking = X11Stacking()
        self._label: Gtk.Label | None = None
        self._status_label: Gtk.Label | None = None
        self._status_row = None
        self._sparkles = []
        self._hint_label = None
        self._error_actions = None
        self._error_open = None
        self._waveform = None
        self._polishing_since = None
        self._canvas: Gtk.Picture | None = None
        self._panel: Gtk.Box | None = None
        self._css_provider: Gtk.CssProvider | None = None
        self._canvas_texture: Gdk.Texture | None = None
        self._update_info = None
        self._update_button = None

        self._audio_lock = threading.Lock()
        self._latest_rms = 0.0
        self._latest_rms_at = time.monotonic()
        self._last_frame_at = time.monotonic()
        self._motion = VoiceMotion()

        self._result_timer = None
        self._ticker_src: int | None = None
        self._status_text = ""
        self._status_priority = False
        self._text = ""
        self._state = "idle"
        self._visible = False
        self._theme = _load_omarchy_theme()

        if app_state is not None:
            self._state = app_state.recording_state.value
            app_state.connect(
                "recording-state-changed", self._on_recording_state_changed
            )

    # ---- public API ----

    @property
    def error_visible(self) -> bool:
        return self._visible and self._error_open is not None

    def show(self, status: str | None = None) -> None:
        self._run_on_main(self._show, status or tr("Listening…", "聆听中…"))

    @property
    def result_visible(self):
        return self._result_timer is not None

    def show_result(self, status: str) -> None:
        self._run_on_main(self._show_result, status)

    def _show_result(self, status):
        # Delivery events never replace an actionable service error.
        if self.error_visible:
            return
        results = {
            "attempted": (tr("Input sent", "已发送输入操作"), "object-select-symbolic", 700),
            "copied": (tr("Copied", "已复制"), "edit-copy-symbolic", 1100),
            "failed": (tr("Input failed · text kept", "输入失败 · 文字已保留"), "dialog-warning-symbolic", 2200),
            "target_changed": (tr("Window changed · text kept", "窗口已切换 · 文字已保留"), "dialog-warning-symbolic", 2200),
            "enter_skipped": (tr("Enter skipped · check the text", "未发送回车 · 请检查文字"), "dialog-warning-symbolic", 2000),
        }
        if status not in results:
            self._hide()
            return
        title, icon, duration = results[status]
        self._show(title)
        self._stop_ticker()
        self._waveform.set_visible(False)
        self._label.set_visible(False)
        self._status_row.set_vexpand(True)
        self._status_row.set_valign(Gtk.Align.CENTER)
        self._status_row.set_halign(Gtk.Align.CENTER)
        self._status_label.set_hexpand(False)
        self._result_icon.set_from_icon_name(icon)
        self._result_icon.set_visible(True)
        self._panel.add_css_class("success" if status in ("attempted", "copied") else "warning")

        def dismiss():
            self._result_timer = None
            self._hide()
            return GLib.SOURCE_REMOVE

        self._result_timer = GLib.timeout_add(duration, dismiss)

    def _clear_result(self):
        if self._result_timer is not None:
            GLib.source_remove(self._result_timer)
            self._result_timer = None
        if self._panel is not None:
            self._panel.remove_css_class("success")
            self._panel.remove_css_class("warning")
            self._result_icon.set_visible(False)
            self._label.set_visible(True)
            self._status_row.set_vexpand(False)
            self._status_row.set_valign(Gtk.Align.FILL)

    def show_error(self, status: str, detail: str, open_settings) -> None:
        """Keep a service failure visible until the user chooses an action."""
        self._run_on_main(self._show_error, status, detail, open_settings)

    def _show_error(self, status: str, detail: str, open_settings) -> None:
        self._show(status)
        self._set_text(detail)
        self._stop_ticker()
        self._panel.add_css_class("service-error")
        self._label.set_single_line_mode(False)
        self._label.set_wrap(True)
        self._label.set_ellipsize(Pango.EllipsizeMode.NONE)
        self._waveform.set_visible(False)
        self._error_open = open_settings
        self._error_actions.set_visible(True)

    def _clear_error(self) -> None:
        self._error_open = None
        if self._error_actions is not None:
            self._error_actions.set_visible(False)
            self._panel.remove_css_class("service-error")
            self._label.set_wrap(False)
            self._label.set_single_line_mode(True)
            self._label.set_ellipsize(Pango.EllipsizeMode.START)
        if self._waveform is not None:
            self._waveform.set_visible(True)

    def _open_error_settings(self, _button) -> None:
        callback = self._error_open
        self._hide()
        if callback:
            callback()

    def show_polishing(self, text: str) -> None:
        """Keep polishing activity separate from the transcript."""
        self._run_on_main(self._show_polishing, text)

    def _show_polishing(self, text: str) -> None:
        self._show(tr("Polishing…", "润色中"))
        self._polishing_since = time.monotonic()
        self._stop_ticker()
        self._arm_ticker()
        self._panel.add_css_class("polishing")
        self._waveform.set_visible(False)
        self._status_label.set_xalign(0.5)
        self._status_label.set_hexpand(False)
        self._status_row.set_halign(Gtk.Align.CENTER)
        self._status_row.add_css_class("polishing-status")
        self._status_row.set_tooltip_text(
            tr("Press shortcut again to use original", "再次按快捷键使用原文"))
        for star in self._sparkles:
            star.set_opacity(1.0)
            star.set_visible(True)
        self._set_text(text)

    def _clear_polishing(self) -> None:
        self._polishing_since = None
        if self._status_row is not None:
            self._panel.remove_css_class("polishing")
            self._status_label.set_xalign(0.5)
            self._status_label.set_hexpand(True)
            self._status_row.set_halign(Gtk.Align.FILL)
            self._status_row.remove_css_class("polishing-status")
            self._status_row.set_tooltip_text(None)
            self._hint_label.set_visible(False)
            self._waveform.set_visible(True)
            for star in self._sparkles:
                star.set_visible(False)

    def hide(self) -> None:
        self._run_on_main(self._hide)

    def set_text(self, text: str) -> None:
        self._run_on_main(self._set_text, text)

    def set_status(self, status: str) -> None:
        self._run_on_main(self._set_status, status)

    def set_update(self, info) -> None:
        self._run_on_main(self._set_update, info)

    def _set_update(self, info):
        self._update_info = info
        if info is None:
            if self._update_button is not None:
                self._update_button.set_visible(False)
            return
        if self._update_button is not None:
            message = tr(
                f"Doubao Say {info.version} is available (current: {VERSION}). Finish dictation, then open the control center to update.",
                f"豆包说 {info.version} 已发布（当前：{VERSION}）。结束听写后，可在控制中心打开更新页面。")
            self._update_button.set_tooltip_text(message)
            self._update_message.set_text(message)
            self._update_button.set_visible(True)

    def push_rms(self, rms: float) -> None:
        """Accept a linear [0, 1] RMS value from the audio callback thread."""
        level = max(0.0, min(1.0, float(rms)))
        with self._audio_lock:
            self._latest_rms = level
            self._latest_rms_at = time.monotonic()

    def on_keystroke(self) -> None:
        """Keep the legacy hook; fresh text is already visible immediately."""
        self._run_on_main(self._arm_ticker)

    # ---- main-thread operations ----

    def _run_on_main(self, callback, *args) -> None:
        if threading.get_ident() == self._main_thread_id:
            callback(*args)
            return

        def invoke() -> bool:
            callback(*args)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(invoke)

    def _show(self, status: str) -> None:
        self._ensure_window()
        self._clear_result()
        self._clear_polishing()
        self._clear_error()
        self._text = ""
        self._status_text = status
        self._status_priority = True
        self._refresh_label()
        if self._window is not None and not self._visible:
            self._window.set_visible(True)
            self._visible = True
        self._arm_ticker()

    def _hide(self) -> None:
        self._clear_result()
        self._clear_polishing()
        self._clear_error()
        self._motion = VoiceMotion()
        if self._update_button:
            self._update_button.popdown()
        if self._window is not None and self._visible:
            self._window.set_visible(False)
            self._visible = False
        self._stop_ticker()
        with self._audio_lock:
            self._latest_rms = 0.0
            self._latest_rms_at = time.monotonic()

    def _set_text(self, text: str) -> None:
        grew = len(text) > len(self._text)
        self._text = text
        self._status_priority = False
        if self._window is not None:
            self._refresh_label()
            if grew:
                self._arm_ticker()

    def _set_status(self, status: str) -> None:
        self._clear_polishing()
        self._status_text = status
        self._status_priority = True
        if self._window is not None:
            self._refresh_label()

    def _on_recording_state_changed(self, _state, value: str) -> None:
        self._run_on_main(self._apply_state, value)

    def _apply_state(self, value: str) -> None:
        self._state = value
        if self._css_provider is not None:
            self._load_css()
        if (not self._text or value == "stopping") and self._polishing_since is None:
            state_status = {
                "starting": tr("Starting voice recognition…", "正在启动语音识别…"),
                "recording": tr("Listening…", "正在聆听…"),
                "stopping": (tr("Transcribing… · Cancel input to stop", "正在转写… · 可取消输入")
                             if trigger_backend() == "portal" else
                             tr("Transcribing… · Esc to cancel", "正在转写… · Esc 取消")),
            }.get(value)
            if state_status:
                self._status_text = state_status
                self._status_priority = True
                self._refresh_label()

    def _ensure_window(self) -> None:
        if self._window is not None:
            return

        win = Gtk.Window()
        # Settings are modal in the default group. The background overlay must
        # keep receiving its own pointer actions without taking keyboard focus.
        self._window_group = Gtk.WindowGroup()
        self._window_group.add_window(win)
        win.set_title("Doubao Say overlay")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_default_size(OVERLAY_WIDTH, OVERLAY_HEIGHT)
        win.set_size_request(OVERLAY_WIDTH, OVERLAY_HEIGHT)
        win.set_focus_on_click(False)
        win.set_focusable(False)
        win.set_can_focus(False)
        win.add_css_class("doubao-overlay")

        # GTK can use X11 even inside a Wayland session. Inspect its display,
        # independently of the desktop protocol used to identify paste targets.
        if win.get_display().__gtype__.name == "GdkX11Display":
            gi.require_version("GdkX11", "4.0")
            from gi.repository import GdkX11
            win.connect("realize", lambda window: GdkX11.X11Surface.set_user_time(
                window.get_surface(), 0))
            win.connect("map", self._x11_stacking.request)
            win.connect("unmap", self._x11_stacking.cancel)
            win.connect("unrealize", self._x11_stacking.cancel)
        elif Gtk4LayerShell is not None and Gtk4LayerShell.is_supported():
            try:
                Gtk4LayerShell.init_for_window(win)
                Gtk4LayerShell.set_namespace(win, "doubao-say-overlay")
                Gtk4LayerShell.set_layer(win, Gtk4LayerShell.Layer.OVERLAY)
                Gtk4LayerShell.set_anchor(
                    win, Gtk4LayerShell.Edge.BOTTOM, True
                )
                Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.TOP, False)
                Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.LEFT, False)
                Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.RIGHT, False)
                Gtk4LayerShell.set_margin(
                    win, Gtk4LayerShell.Edge.BOTTOM, BOTTOM_MARGIN
                )
                Gtk4LayerShell.set_keyboard_mode(
                    win, Gtk4LayerShell.KeyboardMode.NONE
                )
            except Exception:
                logger.exception("Could not initialize gtk4-layer-shell")
        else:
            logger.warning(
                "Layer-shell unavailable or unsupported; compositor will choose overlay position"
            )

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        panel.set_hexpand(True)
        panel.set_vexpand(True)
        panel.set_halign(Gtk.Align.FILL)
        panel.set_valign(Gtk.Align.FILL)
        panel.add_css_class("doubao-overlay-panel")

        canvas = Gtk.Picture()
        canvas.set_size_request(CANVAS_WIDTH, CANVAS_HEIGHT)
        canvas.set_can_shrink(False)
        canvas.set_halign(Gtk.Align.CENTER)
        waveform = Gtk.Overlay()
        self._waveform = waveform
        waveform.set_child(canvas)
        self._update_button = Gtk.MenuButton(label="", visible=False)
        self._update_button.set_direction(Gtk.ArrowType.NONE)
        self._update_button.set_halign(Gtk.Align.END)
        self._update_button.set_valign(Gtk.Align.START)
        self._update_button.set_focus_on_click(False)
        self._update_button.set_has_frame(False)
        self._update_button.add_css_class("doubao-update")
        self._update_button.set_tooltip_text(tr("Update available", "有新版本"))
        update_dot = Gtk.Box()
        update_dot.set_size_request(8, 8)
        self._update_button.set_child(update_dot)
        button_css = Gtk.CssProvider()
        button_css.load_from_data(
            b"button { background: transparent; padding: 4px; min-height: 0; "
            b"min-width: 0; border: 0; box-shadow: none; }")
        self._update_button.get_first_child().get_style_context().add_provider(
            button_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        dot_css = Gtk.CssProvider()
        dot_css.load_from_data(
            b"box { background: #c53b53; min-height: 8px; min-width: 8px; "
            b"border-radius: 999px; }")
        update_dot.get_style_context().add_provider(
            dot_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        popover = Gtk.Popover()
        self._update_message = Gtk.Label(wrap=True, max_width_chars=32)
        for side in ("start", "end", "top", "bottom"):
            getattr(self._update_message, "set_margin_" + side)(10)
        popover.set_child(self._update_message)
        self._update_button.set_popover(popover)
        waveform.add_overlay(self._update_button)
        panel.append(waveform)
        if self._update_info:
            self._set_update(self._update_info)

        self._status_label = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self._status_label.add_css_class("doubao-overlay-label")
        self._status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._status_row.set_halign(Gtk.Align.FILL)
        self._status_label.set_hexpand(True)
        self._result_icon = Gtk.Image(visible=False)
        self._result_icon.set_pixel_size(19)
        self._status_row.append(self._result_icon)
        self._status_row.append(self._status_label)
        for glyph in ("✦", "✧", "✦"):
            star = Gtk.Label(label=glyph, visible=False)
            self._sparkles.append(star)
            self._status_row.append(star)
        panel.append(self._status_row)

        label = Gtk.Label()
        label.set_max_width_chars(42)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0.5)
        label.set_yalign(0.5)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_single_line_mode(True)
        label.set_ellipsize(Pango.EllipsizeMode.START)
        label.set_hexpand(True)
        label.add_css_class("doubao-overlay-label")
        label.add_css_class("transcript")
        panel.append(label)
        error_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        error_actions.set_halign(Gtk.Align.CENTER)
        open_button = Gtk.Button(label=tr("Open settings", "打开设置"))
        open_button.connect("clicked", self._open_error_settings)
        error_actions.append(open_button)
        close_button = Gtk.Button(label=tr("Close", "关闭"))
        close_button.connect("clicked", lambda _button: self.hide())
        error_actions.append(close_button)
        error_actions.set_visible(False)
        panel.append(error_actions)
        self._error_actions = error_actions
        self._hint_label = Gtk.Label(
            label=tr("Press shortcut again to use original", "再次按快捷键使用原文"),
            visible=False)
        self._hint_label.add_css_class("doubao-polish-hint")
        panel.append(self._hint_label)

        self._window = win
        self._panel = panel
        self._canvas = canvas
        self._label = label
        self._css_provider = Gtk.CssProvider()
        self._load_css()
        panel.get_style_context().add_provider(
            self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        win.get_style_context().add_provider(
            self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        for widget in (self._status_row, self._status_label, self._hint_label, self._result_icon, label):
            widget.get_style_context().add_provider(
                self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win.set_child(panel)
        self._render_canvas()

    def _load_css(self) -> None:
        if self._css_provider is None:
            return
        border_key = STATE_BORDER_KEYS.get(self._state, "muted")
        border = self._theme[border_key]
        background = hex_to_rgb(self._theme["background"])
        css = f"""
            window.doubao-overlay {{
                background: transparent;
            }}
            .doubao-overlay-panel {{
                color: {self._theme['bright_foreground']};
                background-color: rgba(
                    {background[0]}, {background[1]}, {background[2]}, 0.95
                );
                border: 1px solid {border};
                border-radius: {CORNER_PX}px;
                padding: 5px 15px 4px 15px;
            }}
            .doubao-overlay-panel.success {{
                border-color: {self._theme["green"]};
            }}
            .doubao-overlay-panel.warning {{
                border-color: {self._theme["yellow"]};
            }}
            .doubao-overlay-panel.service-error {{
                border-color: {self._theme["red"]};
            }}
            .doubao-overlay-panel.polishing {{
                border-color: {self._theme["accent"]};
            }}
            .success image {{
                color: {self._theme["green"]};
            }}
            .warning image {{
                color: {self._theme["yellow"]};
            }}
            .service-error .doubao-overlay-label {{
                margin: 3px 0;
            }}
            .doubao-overlay-label.transcript {{
                font-weight: 400;
                font-size: 13px;
            }}
            .polishing-status {{
                color: {self._theme['accent']};
                padding: 6px 0 8px 0;
            }}
            .polishing-status .doubao-overlay-label {{
                color: {self._theme['accent']};
            }}
            .doubao-polish-hint {{
                font-size: 12px;
                margin-top: 6px;
                opacity: 0.88;
            }}
            .doubao-overlay-label {{
                color: {self._theme['bright_foreground']};
                font-size: 12px;
                font-weight: 600;
                min-height: 17px;
            }}
        """
        try:
            self._css_provider.load_from_data(css.encode("utf-8"))
        except TypeError:
            self._css_provider.load_from_data(css)

    def _refresh_label(self) -> None:
        if self._label is None:
            return
        self._status_label.set_text(self._status_text)
        display = self._text[-600:]
        self._label.set_markup(escape(display))
        # Live text is already visible here; a tooltip creates a second bubble.
        self._label.set_tooltip_text(None)

    def _stop_ticker(self):
        if self._ticker_src is not None:
            GLib.source_remove(self._ticker_src)
            self._ticker_src = None

    def _arm_ticker(self) -> None:
        if self._ticker_src is None and self._visible and not self.error_visible and not self.result_visible:
            self._last_frame_at = time.monotonic()
            self._ticker_src = GLib.timeout_add(
                250 if self.reduced_motion else (80 if self._polishing_since is not None else TICK_MS),
                self._tick)

    def _tick(self) -> bool:
        if not self._visible or self._window is None or self._canvas is None:
            self._ticker_src = None
            return GLib.SOURCE_REMOVE

        now = time.monotonic()
        elapsed = max(0.0, now - self._last_frame_at)
        self._last_frame_at = now
        if self._polishing_since is not None:
            age = now - self._polishing_since
            for index, star in enumerate(self._sparkles):
                opacity = 1.0 if self.reduced_motion else (
                    0.35 + 0.65 * (0.5 + 0.5 * math.sin(age * math.tau / 2.4 - index * 1.2)))
                star.set_opacity(opacity)
            self._hint_label.set_visible(age >= 3.0)
            return GLib.SOURCE_CONTINUE
        with self._audio_lock:
            since_sample = max(0.0, now - self._latest_rms_at)
            rms = self._latest_rms
        self._motion.advance(rms, since_sample, elapsed)
        self._render_canvas()
        return GLib.SOURCE_CONTINUE

    def _render_canvas(self) -> None:
        if self._canvas is None:
            return
        try:
            texture = render_waveform(self.waveform_style, self._motion,
                                      CANVAS_WIDTH, CANVAS_HEIGHT, self._theme, self.reduced_motion)
            self._canvas.set_paintable(texture)
            self._canvas_texture = texture
        except Exception:
            logger.exception("Could not render overlay waveform")


def _load_omarchy_theme() -> dict[str, str]:
    theme = dict(DEFAULT_THEME)
    colors_path = (
        Path.home() / ".local/state/omarchy/current/theme/colors.toml"
    )
    try:
        values = tomllib.loads(colors_path.read_text(encoding="utf-8"))
        for key in theme:
            value = values.get(key)
            if isinstance(value, str) and _valid_hex_color(value):
                theme[key] = value
    except (OSError, tomllib.TOMLDecodeError):
        logger.debug("Using built-in Tokyo Night overlay colors", exc_info=True)
    return theme


def _valid_hex_color(value: str) -> bool:
    if len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True
