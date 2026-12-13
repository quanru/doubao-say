"""Bounded AT-SPI text snapshot for dictation polishing."""
from collections import deque
from pathlib import Path
import json
import re
import subprocess
import sys


def read_screen_context(transcript):
    # libatspi can abort when a desktop session loses its accessibility bus.
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())],
            input=transcript[:4096].encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=0.35)
        return json.loads(result.stdout) if result.returncode == 0 else ("", "")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "", ""


def snapshot(desktop, api, transcript):
    for app in range(min(desktop.get_child_count(), 100)):
        application = desktop.get_child_at_index(app)
        for index in range(min(application.get_child_count(), 32)):
            window = application.get_child_at_index(index)
            if window is None:
                continue
            window.clear_cache()
            if window.get_state_set().contains(api.StateType.ACTIVE):
                return window_text(window, api, transcript)
    return "", ""


def window_text(window, api, transcript):
    queue = deque([window])
    candidates = {}
    controls = {api.Role.MENU_BAR, api.Role.MENU, api.Role.TOOL_BAR, api.Role.SCROLL_BAR}
    for _ in range(160):
        if not queue:
            break
        node = queue.popleft()
        if node is None or node.get_role() in controls | {api.Role.PASSWORD_TEXT}:
            continue
        state = node.get_state_set()
        if not state.contains(api.StateType.SHOWING):
            continue
        focused = state.contains(api.StateType.FOCUSED)
        values = [(node.get_name() or "", 2 if focused else 0)]
        if node.get_text_iface():
            size = node.get_character_count()
            if focused:
                start = max(0, node.get_caret_offset() - 70)
                end = min(size, start + 150)
                if node.get_n_selections():
                    selection = api.Text.get_selection(node, 0)
                    start = max(0, selection.start_offset)
                    end = min(size, selection.end_offset, start + 150)
                nearby = api.Text.get_text(node, start, end)
                values.append((nearby, 3))
            elif 0 < size <= 256:
                values.append((api.Text.get_text(node, 0, size), 0))
        for value, priority in values:
            for line in (value or "").splitlines():
                line = " ".join(line.split())[:150]
                if line:
                    candidates[line] = max(priority, candidates.get(line, 0))
        for index in range(min(node.get_child_count(), 160 - len(queue))):
            queue.append(node.get_child_at_index(index))
    return select_context(transcript, candidates, include_spelling=True)


def han_sounds(text):
    han = sorted(set(re.findall(r"[\u3400-\u9fff]", text)))
    sounds = {}
    if han:
        try:
            result = subprocess.run(["uconv", "-x", "Han-Latin; Latin-ASCII; Lower"],
                input="\n".join(han), capture_output=True, text=True, timeout=0.25)
            if result.returncode == 0:
                sounds = dict(zip(han, result.stdout.splitlines()))
        except (OSError, subprocess.TimeoutExpired):
            pass
    return sounds


def select_context(transcript, candidates, *, include_spelling=False):
    # Reserve the local text budget for focus before considering window labels.
    lines = []
    remaining = 1200
    for line in sorted(candidates, key=candidates.get, reverse=True):
        if re.fullmatch(r"[\d\W_]+", line) or len(line) > remaining:
            continue
        lines.append(line)
        remaining -= len(line)
    sounds = han_sounds(transcript + "".join(lines)) if lines else {}

    if include_spelling:
        utterance = re.fullmatch(r"([\u3400-\u9fff]{2,6})([。！？.!?…]*)", transcript)
        if utterance and all(c in sounds for c in utterance[1]):
            reading = [sounds[c] for c in utterance[1]]
            spellings = [line for line in lines if len(line) == len(reading)
                         and [sounds.get(c) for c in line] == reading]
            if len(spellings) == 1:
                return "", spellings[0] + utterance[2]

    def fuzzy(syllable):
        if syllable.startswith(("zh", "ch", "sh")):
            syllable = syllable[0] + syllable[2:]
        if syllable.endswith(("ang", "eng", "ing")):
            syllable = syllable[:-1]
        return syllable

    fuzzy_sounds = {c: fuzzy(sound) for c, sound in sounds.items()}

    def terms(value):
        words = set(re.findall(r"[a-z0-9]{2,}", value.casefold()))
        for phrase in re.findall(r"[a-z0-9]+(?:[ -]+[a-z0-9]+)+", value.casefold()):
            tokens = re.split(r"[ -]+", phrase)
            words.update(a + b for a, b in zip(tokens, tokens[1:]))
        pairs = set()
        fuzzy_pairs = set()
        for run in re.findall(r"[\u3400-\u9fff]+", value):
            for a, b in zip(run, run[1:]):
                words.add(a + b)
                if a in sounds and b in sounds:
                    pairs.add((sounds[a], sounds[b]))
                    fuzzy_pairs.add((fuzzy_sounds[a], fuzzy_sounds[b]))
        return words, pairs, fuzzy_pairs

    words, pairs, fuzzy_pairs = terms(transcript)
    ranked = []
    for line in lines:
        literal, phonetic, approximate = terms(line)
        score = 3 * len(words & literal) + len(pairs & phonetic) + len(fuzzy_pairs & approximate) + candidates[line]
        if score:
            ranked.append((score, line))
    ranked.sort(key=lambda row: -row[0])
    selected = "\n".join(line for _, line in ranked[:3])[:300]
    return (selected, "") if include_spelling else selected


if __name__ == "__main__":
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    print(json.dumps(snapshot(Atspi.get_desktop(0), Atspi, sys.stdin.buffer.read().decode())))
