"""Public spellings. Keep in sync with PersonalCorrections.products on Mac."""
import json
import re

from doubao_input.english_spelling import _PROTECTED

PRODUCTS = {
    "GitHub": ('Git Hub',),
    "DeepSeek": ('Deep Seek', 'Deep Sick'),
    "Mac mini": ('Mac 迷你', 'Mac迷你', 'Macmini'),
    "ChatGPT": ('Chat GPT', 'Chat G P T'),
    "OpenAI": ('Open AI',),
    "VS Code": ('VSCode',),
    "Docker": (),
    "Python": (),
    "Linux": (),
    "Omarchy": (),
    "macOS": ('Mac OS',),
    "iPhone": (),
    "Android": (),
    "Windows": (),
}


def _key(word):
    return "".join(word.casefold().split())


def available(words, corrections):
    reserved = {_key(word) for word in words}
    for pair in corrections:
        reserved.update((_key(pair["recognized"]), _key(pair["corrected"])))
    return [name for name, aliases in PRODUCTS.items()
            if not any(_key(term) in reserved for term in (name, *aliases))]


def session_words(store):
    words = store.recognition_words()
    return (words + available(words, store.corrections()))[:200]


def product_prompt(prompt, text, manual, corrections):
    plain = re.sub(_PROTECTED, " ", text)
    hints = {}
    # A saved standard spelling should still benefit from its public aliases.
    for name in available([w for w in manual if w not in PRODUCTS], corrections):
        for term in (name, *PRODUCTS[name]):
            pattern = r"(?<![A-Za-z0-9_@./+#=-])" + re.escape(term) + r"(?![A-Za-z0-9_@/+#=-]|\.[A-Za-z0-9])"
            match = re.search(pattern, plain, re.I | re.ASCII)
            if match and match[0] != name:
                hints[match[0]] = name
                break
    if not hints:
        return prompt
    return prompt + "\nOptional product spellings, only in clear product context. Preserve code, URLs and personal preferences.\n" + json.dumps(hints, ensure_ascii=False)
