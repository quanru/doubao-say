"""Match English hotwords without changing punctuation, links or identifiers."""
import re

# Skip protected spans before trying a name. Keep Chinese adjacent to English valid.
_PROTECTED = r"```[\s\S]*?(?:```|$)|`[^`\n]*(?:`|$)|(?:https?://|www\.)[^\s，。！？]+"
_LEFT = r"(?<![A-Za-z0-9_@./+#=-])"
_RIGHT = r"(?![A-Za-z0-9_@/+#=-]|\.[A-Za-z0-9])"
_GAP = r"[ \t\u00a0\u3000]*"


def _key(word):
    return "".join(word.split()).lower()


def _pattern(names):
    alternatives = [_GAP.join(name) for name in sorted(names, key=len, reverse=True)]
    return re.compile(_PROTECTED + "|" + _LEFT + "(" + "|".join(alternatives) + ")" + _RIGHT,
                      re.IGNORECASE | re.ASCII)


def _likely_name(match, target):
    source = match[1]
    parts = source.split()
    if len(parts) > 3 or any(len(part) < 2 for part in parts):
        return False
    # A name embedded in Chinese or dictated alone has stronger evidence than
    # an ordinary word or space-separated phrase in an English sentence.
    before = match.string[max(0, match.start() - 8):match.start()].rstrip()[-1:]
    after = match.string[match.end():match.end() + 8].lstrip()[:1]
    embedded = bool(re.search(r"[\u3400-\u9fff]", before + after))
    isolated = len(match.string) <= len(source) + 8 and match.string.strip(" .!?。！？") == source
    if len(parts) > 1:
        return (any(part.isupper() for part in parts) or all(part[0].isupper() for part in parts)
                or (embedded and len(parts) == 2 and min(map(len, parts)) >= 3))
    return embedded or isolated or source.isupper() or any(c.isupper() for c in target[1:])


def english_hints(text, automatic, manual, corrections):
    reserved = {_key(word) for word in manual}
    for item in corrections:
        reserved.update((_key(item["recognized"]), _key(item["corrected"])))
    names = {word.lower(): word for word in automatic
             if re.fullmatch("[A-Za-z]{4,24}", word) and word.lower() not in reserved}
    hints = {}
    if names:
        for match in _pattern(names).finditer(text):
            source = match[1]
            if source:
                target = names[_key(source)]
                if _likely_name(match, target):
                    hints[source] = target
    return hints


def restore_spelling(text, hints):
    """Only restore names matched in this request, never fuzzy or phonetic matches."""
    names = {_key(word): word for word in hints.values()}
    if not names or not text:
        return text

    def replace(match):
        source = match[1]
        if source:
            target = names[_key(source)]
            if _likely_name(match, target):
                return target
        return match[0]

    return _pattern(names).sub(replace, text)
