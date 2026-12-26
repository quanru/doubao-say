import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from doubao_input.personal import PersonalStore
from doubao_input.personal_corrections import hotword_context
from doubao_input.polish import prepare_dictation
from doubao_input.product_vocabulary import product_prompt
from doubao_input.settings import Settings
from doubao_input.spelling_candidates import candidate_prompt, candidates, relevant_words


class PronunciationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = patch.dict(os.environ, {"XDG_CONFIG_HOME": folder.name})
        config.start()
        self.addCleanup(config.stop)
        self.store = PersonalStore()

    def test_existing_database_and_reading_round_trip(self):
        path = Path(self.store.path)
        path.parent.mkdir(parents=True)
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE words (term TEXT PRIMARY KEY)")
            db.execute("INSERT INTO words VALUES ('Atlas')")
        db.close()
        self.assertEqual(self.store.vocabulary(), {"Atlas": ""})
        self.store.save_words("Atlas\nNovaNote|诺瓦 note")
        self.assertEqual(PersonalStore().vocabulary(), {"Atlas": "", "NovaNote": "诺瓦 note"})
        self.assertEqual(self.store.words(), ["Atlas", "NovaNote"])
        self.assertEqual(self.store.corrections(), [])
        self.store.save_words("NovaNote")
        self.assertEqual(self.store.vocabulary(), {"NovaNote": ""})

    def test_invalid_input_does_not_erase_last_good_reading(self):
        self.store.save_words("Atlas | 阿特拉斯")
        for invalid in ("Atlas | ", "| a", "Atlas | a | b", "Atlas | A\natlas", "Atlas | a!"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.save_words(invalid)
            self.assertEqual(self.store.vocabulary(), {"Atlas": "阿特拉斯"})

    def test_readings_stay_out_of_hotwords_and_unrelated_prompts(self):
        words = [f"Example{i}" for i in range(180)]
        self.store.save_words("\n".join(words + ["NovaNote | 诺瓦 note"]))
        selected = hotword_context(self.store.recognition_words())
        self.assertEqual(json.loads(selected)["hotwords"][0]["word"], "NovaNote")
        self.assertNotIn("诺瓦", str(selected))
        prompt, local = prepare_dictation("请打开诺瓦note", Settings())
        self.assertIn('["诺瓦note", "NovaNote"]', prompt)
        self.assertNotIn("Example", prompt)
        self.assertNotIn("诺瓦 note", prompt)
        self.assertEqual(local, {})
        unrelated, _ = prepare_dictation("无关内容", Settings(polish_prompt_zh="base"))
        self.assertEqual(unrelated, "base")

    def test_reading_tolerates_spacing_but_not_identifiers(self):
        words = {"NovaNote": "诺瓦 note", "Other": ""}
        for span in ("诺瓦Note", "诺 瓦 note", "诺瓦 note"):
            self.assertEqual(candidates(span, words), [(span, "NovaNote")])
        for span in ("诺瓦notebook", "诺瓦note.io", "`诺瓦note`", "“诺瓦note”",
                     "https://example.org/诺瓦note", "诺瓦note_User", "a" * 520 + "诺瓦note"):
            self.assertEqual(candidates(span, words), [])
        self.assertEqual(candidates("诺瓦note", dict(words, NovaBook="诺瓦 note")), [])
        self.assertEqual(candidate_prompt("base", "诺瓦note", words, [{"recognized": "诺瓦note"}]), "base")

    def test_weak_english_similarity_requires_a_reading(self):
        self.assertEqual(candidates("Wenbot", ["VinBot"]), [])
        self.assertIn("VinBot", candidate_prompt("base", "Wenbot 怎么使用？", {"VinBot": "文 bot"}))
        self.assertEqual(candidates("Wenbot", {"VinBot": "文 bot"}), [("Wenbot", "VinBot")])
        words = {"VinBot": "文 bot", "Wenbot": ""}
        self.assertEqual(candidates("Wenbot", words), [])
        self.assertEqual(candidates("Wenbot", dict(words, Wenbot="文 bot")), [])

    def test_a_chinese_syllable_can_be_part_of_a_marked_english_name(self):
        words = {"VinBot": "vin bot"}
        with patch("doubao_input.spelling_candidates._readings", return_value={"温": "wen"}):
            for source in ("温bot", "温 Bot"):
                self.assertEqual(candidates(source, words), [(source, "VinBot")])
            self.assertEqual(candidates("温 Bot", dict(words, Bot="")), [])
            self.assertEqual(candidates("温bot", ["VinBot"]), [])
            self.assertEqual(candidates("温bot", dict(words, WenBat="wen bat")), [])
        self.assertEqual(candidates("WenBot", words), [])

    def test_chinese_near_sounds_can_affect_both_syllables(self):
        sounds = {"浓": "nong", "龙": "long", "州": "zhou", "走": "zou"}
        with patch("doubao_input.spelling_candidates._SOUNDS", {}), patch(
                "doubao_input.spelling_candidates.han_sounds", side_effect=[{}, sounds]) as lookup:
            self.assertEqual(candidates("浓走", ["龙州"]), [])
            self.assertEqual(candidates("浓走", ["龙州"]), [("浓走", "龙州")])
            self.assertEqual(candidates("浓走", ["龙州", "龙走"]), [])
            self.assertEqual(candidates("浓走", ["龙州", "浓走"]), [])
            self.assertEqual(lookup.call_count, 2)

    def test_device_labels_do_not_get_fuzzy_hints(self):
        sounds = {"铃": "lin", "灵": "lin", "声": "sen"}
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            self.assertEqual(candidates("铃声", ["灵声"]), [("铃声", "灵声")])
            self.assertEqual(candidates("手机铃声", ["灵声"]), [])
            self.assertEqual(candidates("铃声时长", ["灵声"]), [])

    def test_short_abbreviations_retain_identifier_context(self):
        self.assertEqual(candidates("NTB", {"NoteLab": "note lab"}), [("NTB", "NoteLab")])
        self.assertEqual(candidates("字段 NTB", {"NoteLab": "note lab"}), [])
        self.assertEqual(candidates("demo NTB_2", {"NoteLab": "note lab"}), [])
        self.assertEqual(candidates("要去 BL 吗", ["blue"]), [("BL", "blue")])
        self.assertEqual(candidates("BL", ["blue"]), [])
        self.assertEqual(candidates("用户 BL", ["blue"]), [])

    def test_split_names_and_saved_products(self):
        self.assertEqual(relevant_words("use nova note", ["NovaNote", "NotePad"]), ["NovaNote"])
        self.assertEqual(relevant_words("NovaNote.py `NovaNote` @NovaNote", ["NovaNote"]), [])
        self.assertIn("GitHub", product_prompt("base", "Git Hub", ["GitHub"], []))
        self.assertEqual(product_prompt("base", "Git Hub", ["Github"], []), "base")
