"""Bounded phonetic distances for ranking local spelling suggestions."""
from collections import Counter
import re
from typing import NamedTuple
import unicodedata


_TONES = {"\u0304": 1, "\u0301": 2, "\u030c": 3, "\u0300": 4}
_INITIAL = re.compile(r"^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])?(.*)$")


def pinyin(value):
    """Read ICU's lexical tone. This is not a measurement of spoken pitch."""
    decomposed = unicodedata.normalize("NFD", value).replace("u\u0308", "ü")
    tone = next((_TONES[c] for c in decomposed if c in _TONES), 0)
    return "".join(c for c in decomposed if c not in _TONES), tone


def split_syllable(syllable):
    """Split a Mandarin pinyin syllable into (initial, final)."""
    match = _INITIAL.match(syllable)
    return (match[1] or "", match[2]) if match else ("", syllable)


def sound_bucket(syllable):
    """Coarse index only. Keep the original syllables for scoring."""
    syllable = re.sub(r"^([zcs])h", r"\1", syllable)
    syllable = re.sub("^n", "l", re.sub("^f", "h", syllable))
    syllable = re.sub(r"^([zcs])uo$", r"\1ou", syllable)
    # The back-rounded diphthongs ao/ou share a rounded offglide and are
    # frequently confused by Mandarin ASR; score them higher than initials.
    syllable = re.sub("ao$", "ou", syllable)
    return re.sub(r"([aei]n)g$", r"\1", syllable)


def _changes(left, right):
    """Separate initials from finals within one Mandarin syllable pair."""
    if left == right:
        return
    a_init, a_final = split_syllable(left)
    b_init, b_final = split_syllable(right)
    if a_init != b_init:
        yield a_init, b_init
    if a_final != b_final:
        yield a_final, b_final


def confirmed_pairs(corrections):
    """Keep only distinct, alignable terms from explicit correction memory."""
    pairs = set()
    for item in corrections:
        a, b = item["recognized"], item.get("corrected", "")
        if len(a) == len(b) and re.fullmatch("[一-鿿]{1,8}", a) and re.fullmatch("[一-鿿]+", b):
            pairs.add((a, b))
    return pairs


def _alignable_syllables(left, right):
    if sound_bucket(left) == sound_bucket(right):
        return True
    a_init, a_final = split_syllable(left)
    b_init, b_final = split_syllable(right)
    return (a_init == b_init and bool(a_init)) or (a_final == b_final and bool(a_final))


def preferences(pairs, sounds):
    counts = Counter()
    for source, target in pairs:
        changes = set()
        for a, b in zip(source, target):
            left, right = sounds.get(a, a), sounds.get(b, b)
            if not _alignable_syllables(left, right):
                break
            changes.update(_changes(left, right))
        else:
            # A correction can vote at most once per directed sound change.
            counts.update(changes)
    return counts


def tone_cost(source_tone, target_tone):
    """Graduated lexical tone penalty. Confusable 2/3 contours cost less."""
    if not source_tone or not target_tone or source_tone == target_tone:
        return 0
    if {source_tone, target_tone} == {2, 3}:
        return 6
    return 8


def han_tone_distance(source_tones, target_tones):
    return sum(tone_cost(a, b) for a, b in zip(source_tones, target_tones))


def han_distance(source, target, counts):
    cost = 0
    for a, b in zip(source, target):
        for change in _changes(a, b):
            # Each distinct confirmation discounts two points, at most six.
            base = 20 if "ao" in change else 12
            cost += base - 2 * min(3, counts[change])
    return cost


class Reading(NamedTuple):
    consonants: str
    first: str
    last: str


def _normalize_latin(value):
    value = value.lower().replace("ph", "f").replace("ck", "k")
    return re.sub("c(?=[aou])", "k", value)


def consonant_skeleton(value):
    """Coarse phonetic consonant skeleton for cross-script & abbreviation lookup."""
    text = _normalize_latin(value).replace("v", "w").replace("r", "l")
    text = re.sub("[aeiou]w$", "", text)
    return re.sub(r"(.)\1+", r"\1", re.sub("[aeiou \t-]", "", text))


def reading_key(reading):
    """An approximate consonant skeleton with both outer vowel sounds."""
    value = _normalize_latin(reading)
    parts = re.split(r"[ \t-]+", value.strip())
    vowels = []
    for part in parts:
        part = re.sub(r"i([^aeiou])e$", r"ai\1", part)
        vowels.extend(re.findall("[aeiou]+", part))
    collapsed = re.sub("[aeiou]w$", "", value)
    consonants = re.sub(r"(.)\1+", r"\1", re.sub("[aeiou \t-]", "", collapsed))
    return Reading(consonants, vowels[0] if vowels else "", vowels[-1] if vowels else "")


def abbrev_match(span, target):
    """Match a 3-letter uppercase consonant abbreviation to a marked proper name."""
    if len(span) != 3 or not span.isupper():
        return False
    source = consonant_skeleton(span)
    skeleton = consonant_skeleton(target)
    if len(skeleton) < 3:
        return False
    if source == skeleton:
        return True
    # Allow dropping a weak trailing stop (e.g. VBL -> Vibelet) or a liquid (e.g. NTB -> NoteLab).
    if len(skeleton) == 4 and skeleton[-1] in "bptdk" and source == skeleton[:-1]:
        return True
    return source == skeleton.replace("l", "")


def _vowel_match(a, b, *, han=False, end=False):
    if a == b:
        return True
    if not han:
        return False
    # Mandarin pinyin represents foreign 'o' as 'uo' (e.g. no -> nuo, lo -> luo)
    # and English short/mid 'e' as 'ei' in open syllables.
    pair = {a, b}
    if pair == {"o", "uo"}:
        return True
    return end and pair == {"e", "ei"}


def name_distance(source, target, *, han_start=False, han_end=False):
    """Score a marked name across scripts. Reject unrelated consonants."""
    a, b = source.consonants, target.consonants
    cost = 0
    if len(b) == len(a) + 1 and b[-1] in "bptdk":
        cost += 12
        b = b[:-1]
    if len(a) != len(b):
        return None
    for index, (x, y) in enumerate(zip(a, b)):
        if x == y:
            continue
        if {x, y} == {"v", "w"}:
            cost += 8
        elif {x, y} == {"r", "l"}:
            cost += 10
        elif index == len(a) - 1 and {x, y} <= set("vwl"):
            cost += 14
        else:
            return None
    # Written English vowels vary more than transcribed Mandarin syllables.
    if source.first != target.first:
        if han_start and not _vowel_match(source.first, target.first, han=True):
            return None
        cost += 4
    if source.last != target.last:
        if han_end and not _vowel_match(source.last, target.last, han=True, end=True):
            return None
        cost += 4
    return cost if cost <= 42 else None
