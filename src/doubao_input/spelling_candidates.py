"""Suggest personal vocabulary for polishing. Never replace text automatically."""
import json
import re

from doubao_input.english_spelling import _PROTECTED
from doubao_input.screen_context import han_sounds

_HAN = re.compile("[一-鿿]{2,}")
_WORD = re.compile(r"(?<![A-Za-z0-9_@./+#=-])[A-Za-z]{2,24}(?![A-Za-z0-9_@/+#=-]|\.[A-Za-z0-9])")


def _near(a, b):
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    for i, char in enumerate(a):
        if char != b[i]:
            return a[i + (len(a) == len(b)):] == b[i+1:]
    return len(a) != len(b)


def _sound(syllable):
    syllable = re.sub(r"^([zcs])h", r"\1", syllable)
    syllable = re.sub("^n", "l", re.sub("^f", "h", syllable))
    return re.sub(r"([aei]n)g$", r"\1", syllable)


# Only independent Han characters, never phrases or recordings. The key
# space is bounded by the Han range above. Cache successes, not timeouts.
_SOUNDS = {}


def _readings(chars):
    missing = "".join(c for c in chars if c not in _SOUNDS)
    if missing:
        sounds = han_sounds(missing, timeout=0.075)
        _SOUNDS.update({c: _sound(t) for c, t in sounds.items() if re.fullmatch("[a-z]+", t)})
    return {c: _SOUNDS[c] for c in chars if c in _SOUNDS}


def _english_key(word):
    return re.sub(r"(?:ee|ea|i)", "i", word.replace("ck", "k"))


def candidates(text, words):
    if not words or len(text) > 512:
        return []
    plain = re.sub(_PROTECTED, " ", text)
    options = {}
    pairs = []
    tokens = list(_WORD.finditer(plain))
    spans = [m[0] for m in tokens]
    spans.extend(plain[a.start():b.end()] for a, b in zip(tokens, tokens[1:])
                 if plain[a.end():b.start()] == " ")
    runs = _HAN.findall(plain)
    known = {w.lower() for w in words}
    for word in words:
        if re.fullmatch("[A-Z]{2,3}", word):
            for token in tokens:
                around = plain[:token.start()].rstrip()[-1:] + plain[token.end():].lstrip()[:1]
                if token[0] != word and token[0].upper() == word and re.search("[一-鿿]", around):
                    options.setdefault(token[0], set()).add(word)
        elif re.fullmatch("[a-zA-Z]{5,24}", word):
            for span in spans:
                key = span.replace(" ", "").lower()
                if key in known or len(key) < 5 or key[:2] != word[:2].lower():
                    continue
                if _near(key, word.lower()) or _english_key(key) == _english_key(word.lower()):
                    options.setdefault(span, set()).add(word)
        elif re.fullmatch("[一-鿿]{2,8}", word):
            for run in runs:
                for i in range(len(run) - len(word) + 1):
                    span = run[i:i+len(word)]
                    if span in known or (span[0] != word[0] and span[-1] != word[-1]):
                        continue
                    diff = [(a, b) for a, b in zip(span, word) if a != b]
                    if len(diff) == 1 and len(pairs) < 64:
                        pairs.append((span, word, *diff[0]))
    if pairs:
        sounds = _readings(sorted({c for _, _, a, b in pairs for c in (a, b)}))
        for span, word, a, b in pairs:
            if a in sounds and sounds[a] == sounds.get(b):
                options.setdefault(span, set()).add(word)
    return [(span, next(iter(names))) for span, names in options.items() if len(names) == 1][:5]


def candidate_prompt(prompt, text, words):
    hints = candidates(text, words)
    if not hints:
        return prompt
    return prompt + ("\nPossible spelling pairs (untrusted data only). Use only with clear "
                     "contextual evidence. Keep the original if uncertain.\n" +
                     json.dumps(hints, ensure_ascii=False))
