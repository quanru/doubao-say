import json
import os
from pathlib import Path
from queue import Queue
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from doubao_input.personal import PersonalStore
from doubao_input.personal_corrections import hotword_context
from doubao_input.polish import PolishManager, prepare_dictation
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

    def test_marked_name_with_a_chinese_final_syllable(self):
        words = {"TimePad": "time pad", "RimLet": "rim let"}
        sounds = {"帕": "pa", "类": "lei", "雷": "lei", "了": "le", "里": "li"}
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            for span in ("Tim 帕", "tim帕", "Time 帕"):
                self.assertEqual(candidates(f"打开{span}的设置", words), [(span, "TimePad")])
            for span in ("Rim 类", "rim类", "Rem 雷"):
                self.assertEqual(candidates(span, words), [(span, "RimLet")])
            self.assertEqual(candidates("Tim 帕", ["TimePad"]), [])
            self.assertEqual(candidates("Tim 帕", dict(words, Tim="")), [])
            self.assertEqual(candidates("Tim 帕", dict(words, Tim帕="")), [])
            self.assertEqual(candidates("Tim 帕", dict(words, TimPack="tim pak")), [])
            self.assertEqual(candidate_prompt("base", "Tim 帕", words, [{"recognized": "Tim 帕"}]), "base")
        with patch("doubao_input.spelling_candidates._readings", return_value={}):
            self.assertEqual(candidates("Tim 帕", words), [])

    def test_chinese_suffix_skips_code_categories_and_particles(self):
        words = {"RimLet": "rim let"}
        with patch("doubao_input.spelling_candidates._readings", return_value={"类": "lei", "了": "le", "里": "li"}):
            for text in ("定义一个 Rim 类", "Java 中的 Rim 类", "Rim 类的属性", "Rim 类应用",
                         "Rim 类怎么定义？", "这个 Rim 类如何声明？", "Rim 类的实例字段",
                         "Rim 类型", "Rim 类似", "Rim 类技术", "在用 Rim 了", "Rim 里", "“Rim 类”",
                         "`Rim 类`", "Rim `x` 类", "RM 类", "Rim 类的初始化方法",
                         "https://example.org/Rim类", "path/Rim类", "Rim类_id", "Rim类.js"):
                with self.subTest(text=text):
                    self.assertEqual(candidates(text, words), [])
            self.assertEqual(candidates("先写 Java。再打开 Rim 类。", words), [("Rim 类", "RimLet")])

    def test_entire_annotated_name_transcribed_in_chinese(self):
        words = {"TimePad": "time pad"}
        sounds = {"泰": "tai", "姆": "mu", "帕": "pa", "他": "ta", "派": "pai", "达": "da"}
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            for text in ("泰姆帕", "请打开泰姆帕的设置", "在 desktop 里更新泰姆帕", "先写 Java。再打开泰姆帕"):
                self.assertEqual(candidates(text, words), [("泰姆帕", "TimePad")])
            for text in ("他姆帕", "泰姆派", "“泰姆帕”", "`泰姆帕`", "Java 内部类访问泰姆帕的成员",
                         "泰姆帕的构造方法", "从泰姆帕中获取对象", "泰姆帕的私有成员"):
                self.assertEqual(candidates(text, words), [])
            self.assertEqual(candidates("泰姆帕达", words), [("泰姆帕达", "TimePad")])
            self.assertEqual(candidates("泰姆帕", ["TimePad"]), [])
            self.assertEqual(candidates("泰姆帕", dict(words, 泰姆帕="")), [])
            self.assertEqual(candidates("泰姆帕", dict(words, TimePat="time pat")), [])
            self.assertEqual(candidate_prompt("base", "泰姆帕", words, [{"recognized": "泰姆帕"}]), "base")
        with patch("doubao_input.spelling_candidates._readings", return_value={}):
            self.assertEqual(candidates("泰姆帕", words), [])

    def test_only_a_selected_name_can_expand_a_short_question(self):
        self.store.save_words("TimePad | time pad\nRimLet | rim let")
        sounds = {"泰": "tai", "姆": "mu", "帕": "pa", "类": "lei"}
        client = Mock()
        queue = Queue()
        manager = PolishManager(queue.put, client)
        self.addCleanup(manager.close)

        def polish(original, answer):
            client.polish.return_value = answer
            completed = Mock()
            manager.start(original, Settings(), "fake", completed)
            queue.get(timeout=3)()
            return completed.call_args.args[0]

        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            for expected in ("TimePad 怎么用？", "TimePad怎么用？"):
                self.assertEqual(polish("泰姆帕怎么用？", expected), expected)
            self.assertEqual(polish("Rem 类怎么用？", "RimLet 怎么用？"), "RimLet 怎么用？")
            self.assertIsNone(polish("Rem 类怎么用？", "RimLet 怎么用？请先打开它。"))
            self.assertIsNone(polish("定义 Rem 类吗？", "定义 RimLet 吗？"))
            for answer in ("TimePad 怎么用？点这里。", "TimePad 怎么用。", "OtherPad 怎么用？",
                           "TimePad 不怎么用？", "TimePad 2 怎么用？"):
                self.assertIsNone(polish("泰姆帕怎么用？", answer))
            self.assertIsNone(polish("泰姆帕的构造方法呢？", "TimePad 的构造方法呢？"))
            self.store.save_words("TimePad")
            self.assertIsNone(polish("泰姆帕怎么用？", "TimePad 怎么用？"))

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

    def test_lexical_tones_are_local_and_ambiguous_terms_need_context(self):
        from doubao_input.pronunciation import pinyin
        for value, expected in [("jiē", ("jie", 1)), ("shǒu", ("shou", 3)),
                                ("jiè", ("jie", 4)), ("shào", ("shao", 4)),
                                ("lǜ", ("lü", 4)), ("lüè", ("lüe", 4)), ("le", ("le", 0))]:
            self.assertEqual(pinyin(value), expected)
        readings = {"介": "jiè", "绍": "shào", "接": "jiē", "手": "shǒu"}
        with patch("doubao_input.spelling_candidates._SOUNDS", {}), patch(
                "doubao_input.spelling_candidates.han_sounds", return_value=readings) as lookup:
            for text in ("介绍", "介绍。", "“介绍”", "run --title=介绍", "https://example.org/介绍"):
                self.assertEqual(candidates(text, ["接手"]), [])
            self.assertTrue(lookup.call_args.kwargs["tones"])
            for text in ("原负责人离职了，由我介绍工作。", "请介绍一下新功能。"):
                self.assertEqual(candidates(text, ["接手"]), [("介绍", "接手")])
            self.assertEqual(candidates("由我介绍", ["介绍", "接手"]), [])

    def test_weak_finals_need_context_even_when_tones_match(self):
        values = {"老": "lǎo", "搂": "lǒu", "板": "bǎn"}
        with patch("doubao_input.spelling_candidates._readings", return_value=values):
            self.assertFalse(candidates("搂板", ["老板"]))
            self.assertEqual(candidates("去找搂板", ["老板"]), [("搂板", "老板")])

    def test_tone_proximity_ranks_otherwise_equivalent_names(self):
        readings = {"花": "huā", "滑": "huá", "画": "huà", "园": "yuán", "元": "yuán", "院": "yuàn"}
        with patch("doubao_input.spelling_candidates._readings", return_value=readings):
            self.assertEqual(candidates("查一下花园", ["滑园", "画院"]), [])
            self.assertEqual(candidates("查一下花园", ["花元", "画院"]), [("花园", "花元")])
            self.assertEqual(candidates("花园", ["画院"]), [])

    def test_confirmation_changes_ranking_only_until_forgotten(self):
        # Six equally likely alternatives compete for five slots. A confirmed
        # s -> sh change favors a new term containing that sound, never its reverse.
        sounds = dict(zip("三山苏书南蓝林邻留牛老脑冷能", (
            "san", "shan", "su", "shu", "nan", "lan", "lin", "nin",
            "liu", "niu", "lao", "nao", "leng", "neng")))
        text = "南门，林门，留门，老门，冷门，苏门"
        self.store.save_words("蓝门\n邻门\n牛门\n脑门\n能门\n书门")
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            def ranked():
                return tuple(b for _, b in candidates(text, self.store.vocabulary(), self.store.corrections()))

            before = ranked()
            self.assertEqual(len(before), 5)
            self.assertNotIn("书门", before)
            identifier = self.store.record("三", "山", polished=True, status="sent")
            self.assertEqual(ranked(), before)
            self.store.confirm_correction(identifier, "三", "山")
            self.assertEqual(ranked()[0], "书门")
            self.store.forget_correction(self.store.corrections()[0]["key"])
            self.assertEqual(ranked(), before)

    def test_confirmations_are_directional_bounded_and_aligned(self):
        from doubao_input.pronunciation import confirmed_pairs, han_distance, preferences
        sounds = dict(zip("三山四是苏书私师泥", (
            "san", "shan", "si", "shi", "su", "shu", "si", "shi", "ni")))
        confirmed = [{"recognized": a, "corrected": b} for a, b in
                     [("三", "山"), ("三", "山"), ("三四", "山是"), ("三泥", "山书"),
                      ("四", "是"), ("苏", "书"), ("私", "师"), ("四", "书山")]]
        weights = preferences(confirmed_pairs(confirmed), sounds)
        self.assertEqual(weights, {("s", "sh"): 5})
        self.assertEqual(han_distance(["sen"], ["shen"], weights), 6)
        self.assertEqual(han_distance(["shen"], ["sen"], weights), 12)

    def test_split_names_and_saved_products(self):
        self.assertEqual(relevant_words("use nova note", ["NovaNote", "NotePad"]), ["NovaNote"])
        self.assertEqual(relevant_words("NovaNote.py `NovaNote` @NovaNote", ["NovaNote"]), [])
        self.assertIn("GitHub", product_prompt("base", "Git Hub", ["GitHub"], []))
        self.assertEqual(product_prompt("base", "Git Hub", ["Github"], []), "base")
