import json
import os
from pathlib import Path
from queue import Queue
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from doubao_input.dictation_guard import acceptable_edit
from doubao_input.personal import PersonalStore
from doubao_input.personal_corrections import hotword_context
from doubao_input.polish import PolishManager, polish_prompt_for_text, prepare_dictation
from doubao_input.product_vocabulary import product_prompt
from doubao_input.pronunciation import (
    abbrev_match, confirmed_pairs, han_distance, han_tone_distance,
    name_distance, pinyin, preferences, reading_key, tone_cost,
)
from doubao_input.settings import Settings
from doubao_input.spelling_candidates import (
    CandidateHint, candidate_instructions, candidate_prompt, candidates,
    relevant_words, spelling_hints,
)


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
        prompt, local, hints = prepare_dictation("请打开诺瓦note", Settings())
        self.assertEqual(local, {})
        self.assertEqual(hints.items, (CandidateHint("诺瓦note", "NovaNote", "personal_name", "诺瓦 note"),))
        self.assertNotIn("Example", prompt)
        full_prompt = polish_prompt_for_text("请打开诺瓦note", Settings())
        self.assertIn('"heard": "诺瓦note"', full_prompt)
        self.assertIn('"candidate": "NovaNote"', full_prompt)
        unrelated = polish_prompt_for_text("无关内容", Settings(polish_prompt_zh="base"))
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
        sounds = {"帕": "pà", "类": "lèi", "雷": "léi", "了": "le", "里": "lǐ"}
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

    def test_chinese_suffix_skips_literals_and_neutral_particles_without_keyword_lists(self):
        words = {"RimLet": "rim let"}
        # Real ICU tones mark particles like 了 as neutral tone (0), while 类/里 carry lexical tones.
        sounds = {"在": "zài", "用": "yòng", "类": "lèi", "了": "le", "里": "lǐ"}
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            for text in ("在用 Rim 了", "Rim 里", "“Rim 类”", "`Rim 类`", "Rim `x` 类",
                         "RM 类", "https://example.org/Rim类", "path/Rim类", "Rim类_id", "Rim类.js"):
                with self.subTest(text=text):
                    self.assertEqual(candidates(text, words), [])
            # Semantic disambiguation (category/code vs app) is delegated to the model, not keyword regexes.
            for text in ("定义一个 Rim 类", "Rim 类应用", "先写 Java。再打开 Rim 类。"):
                with self.subTest(text=text):
                    self.assertEqual(candidates(text, words), [("Rim 类", "RimLet")])

    def test_entire_annotated_name_transcribed_in_chinese(self):
        words = {"TimePad": "time pad", "NovaNote": "nova note"}
        sounds = {
            "泰": "tài", "姆": "mǔ", "帕": "pà", "他": "tā", "派": "pài", "达": "dá",
            "诺": "nuò", "瓦": "wǎ", "特": "tè",
        }
        with patch("doubao_input.spelling_candidates._readings", return_value=sounds):
            for text in ("泰姆帕", "请打开泰姆帕的设置", "在 desktop 里更新泰姆帕", "先写 Java。再打开泰姆帕"):
                self.assertEqual(candidates(text, words), [("泰姆帕", "TimePad")])
            # Mandarin 'uo' maps cleanly to foreign 'o' (e.g. 诺瓦诺特 -> NovaNote).
            self.assertEqual(candidates("打开诺瓦诺特记笔记", words), [("诺瓦诺特", "NovaNote")])
            for text in ("他姆帕", "泰姆派", "“泰姆帕”", "`泰姆帕`"):
                self.assertEqual(candidates(text, words), [])
            self.assertEqual(candidates("泰姆帕达", words), [("泰姆帕达", "TimePad")])
            self.assertEqual(candidates("泰姆帕", ["TimePad"]), [])
            self.assertEqual(candidates("泰姆帕", dict(words, 泰姆帕="")), [])
            self.assertEqual(candidates("泰姆帕", dict(words, TimePat="time pat")), [])
            self.assertEqual(candidate_prompt("base", "泰姆帕", words, [{"recognized": "泰姆帕"}]), "base")
        with patch("doubao_input.spelling_candidates._readings", return_value={}):
            self.assertEqual(candidates("泰姆帕", words), [])

    def test_only_a_selected_name_can_expand_a_short_question_and_rejects_partial_edits(self):
        self.store.save_words("TimePad | time pad\nRimLet | rim let")
        sounds = {"泰": "tài", "姆": "mǔ", "帕": "pà", "类": "lèi"}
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
            # Partial mixed-script substitution (leaving the trailing Han syllable) is rejected.
            self.assertIsNone(polish("这是一个 Rem 类应用。", "这是一个 RimLet 类应用。"))
            self.assertFalse(acceptable_edit("这是一个 Web 类应用。", "这是一个 Vibelet 类应用。",
                                             question_names=[("Web 类", "Vibelet")]))
            self.assertTrue(acceptable_edit("帮我打开 Web 类。", "帮我打开 Vibelet。",
                                            question_names=[("Web 类", "Vibelet")]))
            for answer in ("TimePad 怎么用？点这里。", "TimePad 怎么用。", "OtherPad 怎么用？",
                           "TimePad 不怎么用？", "TimePad 2 怎么用？"):
                self.assertIsNone(polish("泰姆帕怎么用？", answer))
            self.store.save_words("TimePad")
            self.assertIsNone(polish("泰姆帕怎么用？", "TimePad 怎么用？"))

    def test_chinese_near_sounds_can_affect_both_syllables(self):
        sounds = {"浓": "nóng", "龙": "lóng", "州": "zhōu", "走": "zǒu", "去": "qù"}
        with patch("doubao_input.spelling_candidates._SOUNDS", {}), patch(
                "doubao_input.spelling_candidates.han_sounds", side_effect=[{}, sounds]) as lookup:
            self.assertEqual(candidates("去浓走", ["龙州"]), [])
            self.assertEqual(candidates("去浓走", ["龙州"]), [("浓走", "龙州")])
            self.assertEqual(candidates("浓走", ["龙州"]), [])
            # Matching tone + second syllable decisively beats a two-syllable + tone mismatch.
            self.assertEqual(candidates("去浓走", ["龙州", "龙走"]), [("浓走", "龙走")])
            # Close ties remain omitted.
            self.assertEqual(candidates("去浓走", ["浓州", "龙走"]), [])
            self.assertEqual(candidates("去浓走", ["龙州", "浓走"]), [])
            self.assertEqual(lookup.call_count, 2)

    def test_abbreviations_match_consonant_skeletons_and_skip_identifiers(self):
        self.assertTrue(abbrev_match("VBL", "Vibelet"))
        self.assertTrue(abbrev_match("NTB", "NoteLab"))
        self.assertFalse(abbrev_match("XYZ", "Vibelet"))
        self.assertEqual(candidates("NTB", {"NoteLab": "note lab"}), [("NTB", "NoteLab")])
        self.assertEqual(candidates("VBL 怎么配对？", {"Vibelet": "vibe let"}), [("VBL", "Vibelet")])
        self.assertEqual(candidates("demo NTB_2", {"NoteLab": "note lab"}), [])
        self.assertEqual(candidates("要去 BL 吗", ["blue"]), [("BL", "blue")])
        self.assertEqual(candidates("BL", ["blue"]), [])

    def test_lexical_tones_are_local_and_ambiguous_terms_need_context(self):
        for value, expected in [("jiē", ("jie", 1)), ("shǒu", ("shou", 3)),
                                ("jiè", ("jie", 4)), ("shào", ("shao", 4)),
                                ("lǜ", ("lü", 4)), ("lüè", ("lüe", 4)), ("le", ("le", 0))]:
            self.assertEqual(pinyin(value), expected)
        self.assertEqual(tone_cost(1, 1), 0)
        self.assertEqual(tone_cost(2, 3), 6)
        self.assertEqual(tone_cost(1, 4), 8)
        self.assertEqual(han_tone_distance([1, 3], [4, 4]), 16)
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
        sounds = dict(zip("三山四是苏书私师泥介接绍手六漏", (
            "san", "shan", "si", "shi", "su", "shu", "si", "shi", "ni",
            "jie", "jie", "shao", "shou", "liu", "lou")))
        confirmed = [{"recognized": a, "corrected": b} for a, b in
                     [("三", "山"), ("三", "山"), ("三四", "山是"), ("三泥", "山书"),
                      ("四", "是"), ("苏", "书"), ("私", "师"), ("四", "书山")]]
        weights = preferences(confirmed_pairs(confirmed), sounds)
        self.assertEqual(weights, {("s", "sh"): 5})
        self.assertEqual(han_distance(["sen"], ["shen"], weights), 6)
        self.assertEqual(han_distance(["shen"], ["sen"], weights), 12)
        # Confirmed vowel/final changes are also learned directionally.
        vowel_weights = preferences(confirmed_pairs([
            {"recognized": "介绍", "corrected": "接手"},
            {"recognized": "六", "corrected": "漏"},
        ]), sounds)
        self.assertEqual(vowel_weights[("ao", "ou")], 1)
        self.assertEqual(vowel_weights[("iu", "ou")], 1)
        self.assertEqual(vowel_weights[("ou", "ao")], 0)

    def test_structured_hints_distinguish_personal_names_and_vocabulary(self):
        readings = {"介": "jiè", "绍": "shào", "接": "jiē", "手": "shǒu"}
        vocab = {"Vibelet": "vibe let", "接手": ""}
        with patch("doubao_input.spelling_candidates._readings", return_value=readings):
            hints = spelling_hints("他离职以后我来介绍这个项目，然后介绍一下。", vocab)
            self.assertEqual(hints.items, (CandidateHint("介绍", "接手", "vocabulary", ""),))
            text = candidate_instructions(hints)
            self.assertIn("逐个分句分别二选一", text)
            self.assertIn('"heard": "介绍"', text)
            self.assertIn('"candidate": "接手"', text)
        name_hints = spelling_hints("打开 Weblet", vocab)
        self.assertEqual(name_hints.items, (CandidateHint("Weblet", "Vibelet", "personal_name", "vibe let"),))
        self.assertIn("personal_name", candidate_instructions(name_hints))
        self.assertIsNotNone(name_distance(reading_key("nuo wa nuo te"), reading_key("nova note"),
                                           han_start=True, han_end=True))

    def test_split_names_and_saved_products(self):
        self.assertEqual(relevant_words("use nova note", ["NovaNote", "NotePad"]), ["NovaNote"])
        self.assertEqual(relevant_words("NovaNote.py `NovaNote` @NovaNote", ["NovaNote"]), [])
        self.assertIn("GitHub", product_prompt("base", "Git Hub", ["GitHub"], []))
        self.assertEqual(product_prompt("base", "Git Hub", ["Github"], []), "base")

    def test_pronunciation_eval_fixture_scoring_and_offline_recall(self):
        import shutil
        from tests.manual.pronunciation_eval import (
            check_output, compare_reports, evaluate_offline, load_fixture, score_runs,
        )
        fixture = load_fixture()
        self.assertGreaterEqual(len(fixture["cases"]), 60)
        sample = fixture["cases"][0]
        self.assertTrue(check_output(sample, "帮我打开 Vibelet"))
        self.assertFalse(check_output(sample, "帮我打开 Web 类"))
        self.assertFalse(check_output(sample, None))
        before = score_runs([[
            {"id": "N01", "group": "name_pos", "ok": False, "ms": 1200, "result": "x", "error": "", "note": ""},
            {"id": "N51", "group": "name_neg", "ok": False, "ms": 1100, "result": "y", "error": "", "note": ""},
        ]])
        after = score_runs([[
            {"id": "N01", "group": "name_pos", "ok": True, "ms": 900, "result": "ok", "error": "", "note": ""},
            {"id": "N51", "group": "name_neg", "ok": True, "ms": 800, "result": "ok", "error": "", "note": ""},
        ]])
        diff = compare_reports(before, after)
        self.assertEqual(diff["fixed"], ["N01", "N51"])
        self.assertEqual(diff["regressed"], [])
        self.assertEqual(diff["false_positive_delta"], -1)
        if shutil.which("uconv"):
            offline = evaluate_offline(fixture)
            self.assertEqual(offline["failures"], [])
            self.assertEqual(offline["expected_local_pass"], offline["expected_local_total"])
            self.assertEqual(offline["empty_local_pass"], offline["empty_local_total"])
