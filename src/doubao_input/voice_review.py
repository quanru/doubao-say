"""On-demand second pass and local evaluation of a short dictation."""
from difflib import SequenceMatcher
import re
from threading import Event

from doubao_input.protected_text import same_facts

from doubao_input.doubao.volcengine_asr_client import VolcengineASRClient
from doubao_input.doubao.volcengine_credentials import VolcengineCredentialsStore


def replay(pcm):
    """Compare with an independent pass without the first request's hotword bias."""
    if not pcm or len(pcm) > 30 * 32000 or len(pcm) % 2:
        raise ValueError("Invalid review buffer")
    client = VolcengineASRClient(hotwords=lambda: [])
    done = Event()
    partial = []
    final = []

    def finish():
        if partial:
            final.append(partial[-1])
        done.set()

    client.on_result = partial.append
    client.on_finish = finish
    client.on_error = lambda error: done.set()
    client.on_auth_error = done.set
    client.prepare()
    try:
        for offset in range(0, len(pcm), 6400):
            client.send_audio(pcm[offset:offset + 6400])
        client.finish_sending()
        client.connect(VolcengineCredentialsStore.load())
        if not done.wait(20) or not final:
            raise RuntimeError("No final review result")
        return final[0]
    finally:
        client.disconnect()


def _phrase_edit(before, left, right, i, j, k, end):
    """Anchor one inserted/deleted Han character to a short, unique phrase."""
    delta = left[i:j] + right[k:end]
    han = re.compile("[一-鿿]")
    if len(delta) != 1 or not han.fullmatch(delta[0]) or delta[0] in "的了啊吗呢吧呀在是和也就都把将会要再先已":
        return None
    # Prefer a following bigram for missing prefixes, e.g. 入框 -> 输入框.
    lo, hi = i, j
    while hi < len(left) and hi - j < 2 and han.fullmatch(left[hi]):
        hi += 1
    while lo and i - lo < 2 and hi - j < 2 and han.fullmatch(left[lo-1]):
        lo -= 1
    source = "".join(left[lo:hi])
    target = "".join(right[k-(i-lo):end+(hi-j)])
    if min(len(source), len(target)) < 2 or before.count(source) != 1:
        return None
    start = len("".join(left[:lo]))
    return source, target, (start, start + len(source))


def single_edit(before, after):
    """Only learn a single word replacement, never a rewritten sentence."""
    if not before or before == after or max(len(before), len(after)) > 512:
        return None
    tokens = r"[a-zA-Z0-9_]+|."
    left, right = (re.findall(tokens, text, re.S) for text in (before, after))
    changes = [op for op in SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
               if op[0] != "equal"]
    if len(changes) != 1 or not same_facts(before, after):
        return None
    action, i, j, k, end = changes[0]
    if action != "replace":
        return _phrase_edit(before, left, right, i, j, k, end)
    source, target = "".join(left[i:j]), "".join(right[k:end])
    if not all(re.fullmatch(r"[\w-]{2,24}", term) and not term.isnumeric()
               for term in (source, target)):
        return None
    start = len("".join(left[:i]))
    return source, target, (start, start + len(source))


def edit_distance(reference, candidate):
    """Character edits ignoring punctuation, spacing and letter case."""
    def clean(text):
        return re.sub(r"[^\w]", "", text.casefold())

    left, right = clean(reference), clean(candidate)
    if not left or max(len(left), len(right)) > 512:
        return None
    costs = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        row = [i]
        for j, b in enumerate(right, 1):
            row.append(min(row[-1] + 1, costs[j] + 1, costs[j-1] + (a != b)))
        costs = row
    return max(costs[-1], int(not same_facts(reference, candidate)))
