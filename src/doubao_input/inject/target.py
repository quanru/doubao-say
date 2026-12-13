"""Best-effort Hyprland/X11 window identity, without recording window titles."""
import json
import os
import re
import subprocess

from doubao_input.desktop import is_x11


def x11_window():
    """Return an external active window's identity and class, or fail closed."""
    if not is_x11():
        return None
    try:
        window = int(subprocess.check_output(
            ["xdotool", "getactivewindow"], timeout=0.5, stderr=subprocess.DEVNULL))
        if window <= 0:
            return None
        window_class, pid = subprocess.check_output(
            ["xdotool", "getwindowclassname", str(window), "getwindowpid", str(window)],
            text=True, timeout=0.5, stderr=subprocess.DEVNULL).strip().splitlines()
        pid = int(pid)
        if (not window_class or window_class.casefold() == "md.lifeos.doubaosay"
                or pid <= 0 or pid == os.getpid()):
            return None
        return f"x11:{window}:{pid}", window_class.casefold()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def focused_target():
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        window = x11_window()
        return window[0] if window else None
    try:
        data = json.loads(subprocess.check_output(
            ["hyprctl", "activewindow", "-j"], timeout=0.5, stderr=subprocess.DEVNULL))
        if not isinstance(data, dict):
            return None
        if data.get("class", "").casefold() == "md.lifeos.doubaosay":
            return None
        address = data.get("address")
        return address if isinstance(address, str) and address not in ("", "0x0") else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def has_focused_input(expected_target):
    """Match Hyprland's active window to Fcitx5's focused Wayland text context."""
    if not expected_target or not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return False
    try:
        window = json.loads(subprocess.check_output(
            ["hyprctl", "activewindow", "-j"], timeout=0.5, stderr=subprocess.DEVNULL))
        if not isinstance(window, dict) or window.get("address") != expected_target:
            return False
        program = window.get("class")
        if not isinstance(program, str) or not program or window.get("xwayland"):
            return False
        result = subprocess.check_output(
            ["busctl", "--user", "--auto-start=no", "--json=short", "call",
             "org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1", "DebugInfo"],
            text=True, timeout=0.5, stderr=subprocess.DEVNULL)
        report, = json.loads(result)["data"]
        return isinstance(report, str) and focused_context_matches(report, program) and focused_target() == expected_target
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


def focused_context_matches(report, program):
    # Fcitx reports per-client Wayland text-input activation. An active window
    # alone also matches browsers with focus on a button or the page background.
    focused = [line.strip() for line in report.splitlines() if line.rstrip().endswith(" focus:1")]
    if len(focused) != 1:
        return False
    match = re.fullmatch(r"IC \[[^\]]+\] program:(.+) frontend:wayland_v2 cap:([0-9a-fA-F]+) focus:1", focused[0])
    if not match or match[1].casefold() != program.casefold():
        return False
    # Fcitx CapabilityFlag::Password, Sensitive and Disable.
    return not int(match[2], 16) & ((1 << 3) | (1 << 36) | (1 << 40))


def active_application(target):
    """Return (app class, PID) only while the captured external window is active."""
    if not target:
        return None
    if target.startswith("x11:"):
        window = x11_window()
        if window and window[0] == target:
            return window[1], int(target.rsplit(":", 1)[1])
        return None
    try:
        window = json.loads(subprocess.check_output(
            ["hyprctl", "activewindow", "-j"], timeout=0.3, stderr=subprocess.DEVNULL))
        if (window["address"] == target and isinstance(window["class"], str)
                and type(window["pid"]) is int and window["pid"] > 0):
            return window["class"], window["pid"]
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        pass
    return None
