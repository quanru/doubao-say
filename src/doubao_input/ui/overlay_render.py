"""Render Cairo pixels directly in the host byte order for GTK."""
import sys

import cairo
from gi.repository import Gdk, GLib

from doubao_input.ui.waveform import draw_waveform


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    channels = tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))
    return channels  # type: ignore[return-value]


def _hex_to_unit_rgb(value: str) -> tuple[float, float, float]:
    return tuple(channel / 255 for channel in hex_to_rgb(value))


def render_waveform(style, motion, width, height, theme, reduced):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    draw_waveform(cairo.Context(surface), style, motion, width, height,
                  _hex_to_unit_rgb(theme["accent"]), _hex_to_unit_rgb(theme["bright_foreground"]),
                  reduced_motion=reduced)
    surface.flush()
    pixel_format = (Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED if sys.byteorder == "little"
                    else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED)
    return Gdk.MemoryTexture.new(width, height, pixel_format,
                                 GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride())
