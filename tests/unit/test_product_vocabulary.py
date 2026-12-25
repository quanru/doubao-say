import gzip
import json
from pathlib import Path
import tempfile
from unittest import TestCase

from doubao_input.doubao.volcengine_protocol import full_request
from doubao_input.personal import PersonalStore
from doubao_input.product_vocabulary import product_prompt, session_words


class ProductVocabularyTests(TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.store = PersonalStore(Path(root) / "personal.sqlite3")

    def test_fresh_install_and_review(self):
        words = session_words(self.store)
        request = json.loads(gzip.decompress(full_request(hotwords=words)[12:]))["request"]
        sent = [w["word"] for w in json.loads(request["corpus"]["context"])["hotwords"]]
        self.assertEqual(sent[:4], ["GitHub", "DeepSeek", "Mac mini", "ChatGPT"])
        self.assertLessEqual(len(" ".join(sent).encode()), 100)
        self.assertEqual(self.store.words(), [])
        review = json.loads(gzip.decompress(full_request(hotwords=[])[12:]))["request"]
        self.assertNotIn("corpus", review)

    def test_custom_wins(self):
        self.store.save_words("GITHUB\nMacMini\nMyWord")
        words = session_words(self.store)
        self.assertEqual(words[:3], ["GITHUB", "MacMini", "MyWord"])
        self.assertNotIn("Mac mini", words)
        self.assertNotIn("GitHub", words)
        self.store.save_words("\n".join(f"custom{i}" for i in range(200)))
        self.assertEqual(session_words(self.store), self.store.words())

    def test_only_relevant_spelling_hints(self):
        for term, expected in [("Mac 迷你", "Mac mini"), ("git hub", "GitHub"),
                               ("deep seek", "DeepSeek"), ("Chat GPT", "ChatGPT")]:
            self.assertIn(expected, product_prompt("", "打开" + term, [], []))
        for text in ["明天见", "https://example.net/github", "`deep seek`", "github.py", "mygithub"]:
            self.assertEqual(product_prompt("", text, [], []), "")
        self.assertEqual(product_prompt("", "git hub", ["GITHUB"], []), "")
        self.assertEqual(product_prompt("", "git hub", [], [{"recognized":"Git Hub", "corrected":"Example"}]), "")
