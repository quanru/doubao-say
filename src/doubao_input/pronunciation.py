"""Bounded phonetic distances for ranking local spelling suggestions."""
from collections import Counter
import re
import unicodedata


_TONES = {"\u0304": 1, "\u0301": 2, "\u030c": 3, "\u0300": 4}


def pinyin(value):
    """Read ICU's lexical tone. This is not a measurement of spoken pitch."""
    decomposed = unicodedata.normalize("NFD", value).replace("u\u0308", "ü")
    tone = next((_TONES[c] for c in decomposed if c in _TONES), 0)
    return "".join(c for c in decomposed if c not in _TONES), tone


def sound_bucket(syllable):
    """Coarse index only. Keep the original syllables for scoring."""
    syllable = re.sub(r"^([zcs])h", r"\1", syllable)
    syllable = re.sub("^n", "l", re.sub("^f", "h", syllable))
    syllable = re.sub(r"^([zcs])uo$", r"\1ou", syllable)
    # The two falling diphthongs share a rounded offglide. A mismatch
    # costs more than an initial change and needs supporting context.
    syllable = re.sub("ao$", "ou", syllable)
    return re.sub(r"([aei]n)g$", r"\1", syllable)


def _changes(left, right):
    """Separate initials from finals within one Mandarin sound bucket."""
    if left == right:
        return
    a = re.match("[b-df-hj-np-tv-z]*", left)[0]
    b = re.match("[b-df-hj-np-tv-z]*", right)[0]
    if a != b:
        yield a, b
    if left[len(a):] != right[len(b):]:
        yield left[len(a):], right[len(b):]


def confirmed_pairs(corrections):
    """Keep only distinct, alignable terms from explicit correction memory."""
    pairs = set()
    for item in corrections:
        a, b = item["recognized"], item.get("corrected", "")
        if len(a) == len(b) and re.fullmatch("[一-鿿]{1,8}", a) and re.fullmatch("[一-鿿]+", b):
            pairs.add((a, b))
    return pairs


def preferences(pairs, sounds):
    counts = Counter()
    for source, target in pairs:
        changes = set()
        for a, b in zip(source, target):
            left, right = sounds.get(a, a), sounds.get(b, b)
            if sound_bucket(left) != sound_bucket(right):
                break
            changes.update(_changes(left, right))
        else:
            # A correction can vote at most once per directed sound change.
            counts.update(changes)
    return counts


def han_distance(source, target, counts):
    cost = 0
    for a, b in zip(source, target):
        for change in _changes(a, b):
            # Each distinct confirmation discounts two points, at most six.
            base = 20 if "ao" in change else 12
            cost += base - 2 * min(3, counts[change])
    return cost
