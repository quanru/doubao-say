import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from doubao_input.automatic_hotwords import _dictionary, rank_hotwords
from doubao_input.doubao.volcengine_protocol import full_request
from doubao_input.personal import PersonalStore


class AutomaticHotwordTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(root)))
        self.store = PersonalStore(root / "personal.sqlite3")
        self.folder = root / "fcitx5/pinyin"
        self.folder.mkdir(parents=True)
        self.custom = self.folder / "customphrase"
        self.custom.write_text("".join(f"key,1={word}\n" for word in (
            "midscene", "omarchy", "vibelet", "飞书多维表格", "飞书文档", "飞书助手", "飞书插件",
            "飞书工作台", "多维表格", "我最近", "帮我打开", "在飞书", "打开系统", "secret")))
        self.addCleanup(_dictionary.cache_clear)

    def record(self, text, polished=True, status="sent"):
        return self.store.record("raw", text, polished, status)

    def test_trial_and_wire(self):
        for text in ("试用 Midscene。", "试用 Omarchy。",
                     "查看飞书多维表格。", "在飞书工作。"):
            self.record(text)
        with patch("doubao_input.automatic_hotwords._dictionary") as index:
            self.assertEqual(self.store.recognition_words(), [])
            index.assert_not_called()
        self.store.set_auto_hotwords(True)
        store = PersonalStore(self.store.path)
        self.assertEqual(store.words(), [])
        self.assertEqual(store.recognition_words(), ["飞书", "Omarchy", "Midscene"])
        payload = json.loads(gzip.decompress(full_request(hotwords=store.recognition_words())[12:]))
        context = payload["request"]["corpus"]["context"]
        self.assertLessEqual(len(" ".join(store.recognition_words()).encode()), 100)
        self.assertEqual([w["word"] for w in json.loads(context)["hotwords"]], store.recognition_words())
        store.set_enabled(False)
        self.assertEqual(store.recognition_words(), [])
        store.set_enabled(True)
        store.clear_history()
        self.assertEqual(store.recognition_words(), [])

    def test_default_volcengine_client_reselects_on_each_connection(self):
        from doubao_input.doubao.volcengine_asr_client import VolcengineASRClient
        from doubao_input.doubao.volcengine_credentials import VolcengineCredentials
        from tests.unit.test_volcengine_asr_client import FakeSocket

        self.store.set_auto_hotwords(True)
        self.record("Midscene")
        with patch("doubao_input.personal.PersonalStore", return_value=self.store):
            for expected in (["Midscene"], ["Vibelet", "Midscene"], []):
                socket = FakeSocket()
                client = VolcengineASRClient(lambda *args, **kwargs: socket)
                self.addCleanup(client.disconnect)
                finished = threading.Event()
                client.on_finish = finished.set
                client.prepare()
                client.send_audio(b"pcm")
                client.finish_sending()
                client.connect(VolcengineCredentials("fake"))
                self.assertTrue(finished.wait(2))
                client.disconnect()
                request = json.loads(gzip.decompress(socket.sent[0][12:]))["request"]
                context = request.get("corpus", {}).get("context", '{"hotwords":[]}')
                from doubao_input.product_vocabulary import PRODUCTS
                sent = [item["word"] for item in json.loads(context)["hotwords"]]
                self.assertEqual(sent[:len(expected)], expected)
                self.assertEqual([w for w in sent if w not in PRODUCTS], expected)
                self.assertEqual(sent[len(expected)], "GitHub")
                if len(expected) == 1:
                    self.record("Vibelet")
                else:
                    self.store.set_auto_hotwords(False)

    def test_large_vocabulary_learns_repeated_edits_only_for_ranking(self):
        words = [f"Tag{i}" for i in range(20)] + ["Vibelet", "Codex"]
        self.store.save_words("\n".join(words))
        for _ in range(2):
            self.store.record("代码助手", "Codex", True, "sent")
        self.record("Vibelet")
        self.assertEqual(self.store.recognition_words()[0], "Vibelet")
        self.record("用代码助手测试", False)
        self.record("Tag17", status="prepared")
        self.record("VibeletExtra", False)
        ranked = self.store.recognition_words()
        self.assertEqual(ranked[:2], ["Codex", "Vibelet"])
        self.assertEqual(self.store.words(), words)
        self.assertEqual(self.store.corrections(), [])
        payload = json.loads(gzip.decompress(full_request(hotwords=ranked)[12:]))
        sent = json.loads(payload["request"]["corpus"]["context"])["hotwords"]
        self.assertEqual(sent[0]["word"], "Codex")
        self.assertLessEqual(len(sent), 16)
        self.store.set_enabled(False)
        self.assertEqual(self.store.recognition_words(), words)
        self.store.set_enabled(True)
        self.store.clear_history()
        self.assertEqual(self.store.recognition_words(), words)

    def test_explicit_priority_and_privacy(self):
        self.store.set_auto_hotwords(True)
        self.store.save_words("manual\nMIDSCENE")
        self.record("Secret", False)
        self.record("Secret", status="prepared")
        self.record("https://Secret.example Secret@email.io abc_Secret Secret123 secret 打开系统")
        self.record("Omarchy Midscene")
        row = self.store.record("Mistake", "Mistake", status="sent")
        self.store.confirm_correction(row, "Mistake", "Correct")
        self.assertEqual(self.store.recognition_words(), ["Correct", "manual", "MIDSCENE", "Omarchy"])
        self.store.set_auto_hotwords(False)
        self.assertEqual(self.store.recognition_words(), ["Correct", "manual", "MIDSCENE"])

    def test_more_than_three_ranked_words_with_bounded_request(self):
        names = ["Trial" + chr(65 + i) for i in range(20)]
        self.custom.write_text("".join(f"test,1={name.lower()}\n" for name in names))
        self.store.set_auto_hotwords(True)
        for name in names:
            self.record(name)
        ranked = self.store.recognition_words()
        self.assertEqual(ranked, names[::-1][:16])
        request = json.loads(gzip.decompress(full_request(hotwords=ranked)[12:]))["request"]
        sent = [x["word"] for x in json.loads(request["corpus"]["context"])["hotwords"]]
        self.assertGreater(len(sent), 3)
        self.assertEqual(sent, ranked[:len(sent)])
        self.assertLessEqual(len(" ".join(sent).encode()), 100)

    def test_frequency_recent_window_and_cache(self):
        self.store.set_auto_hotwords(True)
        self.record("Omarchy")
        for _ in range(64):
            self.record("Midscene")
        self.record("Vibelet Vibelet Vibelet")
        self.assertEqual(self.store.automatic_words(), ["Midscene", "Vibelet"])
        self.custom.write_text("k,1=vibelet\n")
        self.assertEqual(self.store.automatic_words(), ["Vibelet"])
        self.custom.unlink()
        self.assertEqual(self.store.automatic_words(), [])

    def test_binary_fallback_and_ambiguity(self):
        binary = self.folder / "user.dict"
        binary.write_bytes(b"example")
        with patch("doubao_input.automatic_hotwords.subprocess.run") as dump:
            dump.return_value.stdout = "星河数据库 xing'he'shu'ju'ku 1\n"
            self.assertEqual(rank_hotwords([("打开星河数据库",)]), ["星河数据库"])
            binary.write_bytes(b"updated")
            dump.side_effect = subprocess.TimeoutExpired("dictionary", 1)
            self.assertEqual(rank_hotwords([("飞书多维表格",)]), ["飞书多维表格"])
            self.assertEqual(rank_hotwords([("在非洲工作。",)]), [])
