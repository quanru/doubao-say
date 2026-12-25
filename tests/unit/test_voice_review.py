from unittest import TestCase
from unittest.mock import Mock, patch

from doubao_input.doubao.audio_capture import AudioCapture, StandbyMicrophone
from doubao_input.doubao.volcengine_asr_client import VolcengineASRClient
from doubao_input.voice_review import edit_distance, single_edit


class VoiceReviewTests(TestCase):
    def test_standby_keeps_only_last_300_ms_and_never_reuses_cancelled_audio(self):
        with patch.object(AudioCapture, "start"):
            mic = StandbyMicrophone("", None)
        mic._input = Mock()
        mic._receive(b"a" * 8192)
        mic._receive(b"b" * 8192)
        data = []
        mic.start(data.append)
        self.assertEqual(data, [b"a" * 1408 + b"b" * 8192])
        mic.stop()
        mic.start(data.append)
        self.assertEqual(len(data), 1)

    def test_review_is_opt_in_and_never_replays_a_truncated_clip(self):
        client = VolcengineASRClient()
        client.prepare()
        client.send_audio(b"ab")
        self.assertEqual(client.audio_snapshot(), (2, 0, b""))
        client.prepare()
        client.enable_review()
        client.send_audio(b"ab")
        self.assertEqual(client.audio_snapshot(), (2, 0, b"ab"))
        client.send_audio(bytes(960000))
        self.assertEqual(client.audio_snapshot(), (960002, 0, b""))
        client.disconnect()
        self.assertEqual(client.audio_snapshot(), (0, 0, b""))

    def test_edit_spans_and_evaluation(self):
        self.assertEqual(single_edit("打开Codecs试试", "打开Codex试试"),
                         ("Codecs", "Codex", (2, 8)))
        self.assertIsNone(single_edit("前面内容", "前面内容追加"))
        self.assertIsNone(single_edit("abc 123", "abc 456"))
        self.assertIsNone(single_edit("one and two", "three and four"))
        self.assertEqual(edit_distance("打开 Codex。", "打开CODEX"), 0)
        self.assertEqual(edit_distance("打开 Codex", "打 Codex"), 1)
