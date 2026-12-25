"""Compare literal technical spans before punctuation-insensitive scoring."""
import re
import unicodedata

_LITERAL = re.compile(
    r"```[\s\S]*?(?:```|$)|`[^`\n]*(?:`|$)|(?:https?://|www\.)[^\s，。！？]+|"
    r"(?<![\w-])--?[a-zA-Z][\w.-]*(?:=[^\s，。！？]+)?|"
    r"(?<!\w)[a-zA-Z][a-zA-Z0-9]*_[a-zA-Z0-9_]+|[vV+-]?\d+(?:[.:/-]\d+)*%?", re.ASCII)
_NEGATIVE = re.compile(
    r"不|没|(?<![特区分识级告个类])别|禁止|勿|无需|(?<![a-z])(?:no|not|never|without|cannot|[a-z]+n['’]t)(?![a-z])", re.I)
_DECIMAL = re.compile(r"[零〇一二两三四五六七八九]+点[零〇一二两三四五六七八九]+")
_DIGITS = str.maketrans("零〇一二两三四五六七八九点", "001223456789.")


_FULLWIDTH = str.maketrans("０１２３４５６７８９", "0123456789")


def protected(text):
    def decimal(match):
        return match[0].translate(_DIGITS)

    normalized = _DECIMAL.sub(decimal, text).translate(_FULLWIDTH)
    literals = tuple(m[0].rstrip(".,;!?") for m in _LITERAL.finditer(normalized))
    return literals, polarity(text)


def polarity(text):
    # Preserve the position of negations relative to other clauses.
    clauses = re.split(r"[,，。;；!?！？\n]+", text.lower())
    return tuple(len(_NEGATIVE.findall(s)) for s in clauses
                 if re.sub(r"[\s嗯呃啊]", "", s))


def same_facts(before, after):
    left, a = protected(before)
    right, b = protected(after)
    if left != right:
        return False
    if a == b or not (any(a) or any(b)):
        return True
    # Only accept a clear restart when the output preserves the final intent.
    restart = re.split(r"[,，。]\s*(?:不对|说错了|我是说)[,，。]\s*", before)
    return len(restart) > 1 and polarity(restart[-1]) == b and (
        unicodedata.normalize("NFKC", restart[-1]).strip(" 。.!！") ==
        unicodedata.normalize("NFKC", after).strip(" 。.!！"))


# A split minor version in a spoken release command. Do not join arbitrary
# numbers, change digit order, or rewrite a literal embedded in code or a URL.
_SPLIT_VERSION = re.compile(
    r"(?P<context>发布[ \t]*)[vV](?P<major>[0-9]+)\.(?P<first>[0-9]) "
    r"(?P<second>[0-9])\.(?P<patch>[0-9]+)(?=$|[，。！？,!?]|\.$)")


def release_spelling(text):
    if "`" in text or "://" in text:
        return text
    return _SPLIT_VERSION.sub(r"\g<context>v\g<major>.\g<first>\g<second>.\g<patch>", text)
