import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from doubao_input.fcitx import _index, candidates, spelling_prompt
from doubao_input.polish import polish_prompt_for_text
from doubao_input.settings import Settings


class FcitxTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=tmp, XDG_CONFIG_HOME=tmp))
        self.path = Path(tmp) / "fcitx5/pinyin/user.dict"
        self.path.parent.mkdir(parents=True)
        self.path.touch()
        self.addCleanup(_index.cache_clear)
        self.dump = self.enterContext(patch("doubao_input.fcitx.subprocess.run"))
        self.dump.return_value.stdout = (
            "飞书多维表格 fei'shu'duo'wei'biao'ge 0\n飞书多为 fei'shu'duo'wei 1\n"
            "打开飞书 da'kai'fei'shu 0\n其他词条 qi'ta'ci'tiao 0\n")
        self.enterContext(patch("doubao_input.fcitx.han_sounds", return_value=dict(zip(
            "打开飞书多维表哥格", "da kai fei shu duo wei biao ge ge".split()))))

    def test_opt_in_and_prompt(self):
        text = "用米德森测试欧马奇，打开飞书多维表哥"
        with patch("doubao_input.personal.PersonalStore") as store:
            store.return_value.words.return_value = []
            store.return_value.corrections.return_value = []
            settings = Settings(polish_enabled=True, polish_prompt_zh="BASE")
            self.assertEqual(polish_prompt_for_text(text, settings), "BASE")
            self.dump.assert_not_called()
            settings = Settings(polish_enabled=True, fcitx_enabled=True)
            prompt = polish_prompt_for_text(text, settings)
            for word in ("Midscene", "Omarchy", "飞书多维表格"):
                self.assertIn(word, prompt)
            self.assertNotIn("其他词条", prompt)

    def test_longest_match_and_cache(self):
        self.assertEqual(candidates("打开飞书多维表哥"), {"飞书多维表哥": "飞书多维表格"})
        self.assertEqual(candidates("打开飞书多维表格"), {})
        self.assertEqual(spelling_prompt("BASE", "我的表哥在飞书工作"), "BASE")
        self.dump.assert_called_once()
        self.path.write_bytes(b"changed")
        self.dump.return_value.stdout = "飞书多维表格 fei'shu'duo'wei'biao'ge 0\n飞书多维表个 fei'shu'duo'wei'biao'ge 0"
        self.assertEqual(candidates("飞书多维表哥"), {})
        self.assertEqual(self.dump.call_count, 2)

    def test_unavailable_dictionary(self):
        self.dump.side_effect = subprocess.TimeoutExpired("dictionary", 1)
        self.assertEqual(candidates("打开飞书多维表哥"), {})
        self.path.unlink()
        self.assertEqual(candidates("米德森和欧马奇"), {"米德森": "Midscene", "欧马奇": "Omarchy"})
