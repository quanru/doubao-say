import json
import os
from pathlib import Path
from queue import Queue
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from doubao_input.polish import (ApiKeyStore, PolishClient, PolishManager,
                                 chat_completions_url, polish_prompt_for_text, request_polish)
from doubao_input.settings import (DEFAULT_POLISH_PROMPT_EN,
                                   DEFAULT_POLISH_PROMPT_ZH, Settings)


class Response:
    def __init__(self, data):
        self.data = data
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, _limit):
        return self.data


class StreamResponse(Response):
    def __iter__(self):
        return iter(self.data.splitlines(keepends=True))


class PolishTest(TestCase):
    def setUp(self):
        # Keep prompt assertions independent of the desktop's vocabulary and corrections.
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root))

    def test_screen_context_ranks_and_bounds_references(self):
        from doubao_input.screen_context import select_context
        candidates = {"旧消息归档": 0, "评审负责人：沈栩宁": 0, "11:30": 3}
        self.assertEqual(select_context("请把评审发给沈许宁", candidates), "评审负责人：沈栩宁")
        self.assertEqual(select_context("明天下雨", candidates), "")
        many = {("项目" + "文" * 120 + str(index)): 0 for index in range(5)}
        result = select_context("项目", many)
        self.assertEqual(len(result), 300)
        self.assertEqual(len(result.splitlines()), 3)

    @patch("doubao_input.screen_context.ICU_TIMEOUT_SECONDS", 5)
    def test_existing_window_wording(self):
        from doubao_input.screen_context import select_context
        self.assertEqual(select_context("请打开 deep seek。", {"DeepSeek": 0}), "DeepSeek")
        import shutil
        if shutil.which("uconv"):
            candidates = {"其他草稿": 3, "窝抡狗": 0}
            self.assertEqual(select_context("涡轮狗。", candidates), "窝抡狗")
            candidates["涡轮狗"] = 0
            self.assertEqual(select_context("涡轮狗。", candidates).splitlines()[0], "涡轮狗")

    @patch("doubao_input.screen_context.ICU_TIMEOUT_SECONDS", 5)
    def test_fuzzy_pinyin_offers_context_without_forcing_an_edit(self):
        from doubao_input.screen_context import select_context
        import shutil
        if not shutil.which("uconv"):
            self.skipTest("ICU transliteration unavailable")
        for heard, term in [("摘花", "栽花"), ("初步", "粗布"), ("诗人", "私人"),
                            ("当号", "单号"), ("成列", "陈列"), ("京牌", "金牌")]:
            with self.subTest(heard=heard):
                self.assertEqual(select_context(heard, {term: 0}), term)

    def test_manager_sends_screen_text_as_reference_data(self):
        from doubao_input.app_policy import AppPolicy
        client = Mock()
        client.polish.return_value = "请联系沈栩宁。"
        manager = PolishManager(lambda callback: callback(), client)
        self.addCleanup(manager.close)
        manager.context.session = Mock()
        manager.context.session.references.return_value = (AppPolicy(), "项目成员：沈栩宁")
        done = Event()
        manager.start("请联系沈许宁", Settings(), "key", lambda *_: done.set())
        self.assertTrue(done.wait(1))
        self.assertEqual(json.loads(client.polish.call_args.args[0]), {
            "transcript": "请联系沈许宁", "screen_text": "项目成员：沈栩宁"})


    def test_readable_layout_rules_preserve_paragraph_and_list_spacing(self):
        self.assertIn("各段之间空一行", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("简短表达无需拆段", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("项目之间不额外空行", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("今天核对需求，已经确认。\n\n明天开始开发", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("Related sentences belong together", DEFAULT_POLISH_PROMPT_EN)
        formatted = "引言。\n\n1. 核对需求\n2. 开发\n\n明天验收。"
        body = json.dumps({"choices": [{"message": {"content": formatted}}]}).encode()
        with patch("doubao_input.polish.open_request", return_value=Response(body)):
            result = PolishClient().polish(
                "synthetic text", base_url="https://example.com/v1", api_key="fake-key",
                model="test", prompt=DEFAULT_POLISH_PROMPT_ZH)
        self.assertEqual(result, formatted)


    def test_enumeration_rules_specify_literal_multiline_markdown(self):
        self.assertIn("第一、第二、第三", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("1. 核对需求。\n2. 完成开发。\n3. 验收结果。", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("第一天出发，第二天到达", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("1. Confirm requirements.\n2. Implement.\n3. Verify.", DEFAULT_POLISH_PROMPT_EN)
        self.assertIn("An ordinal referring to a date", DEFAULT_POLISH_PROMPT_EN)


    def test_contextual_sound_rules_reach_request_without_rewriting_input_locally(self):
        raw = "请重心打开设置页面。"
        settings = Settings()
        with patch("doubao_input.polish.open_request", return_value=Response(
                b'{"choices":[{"message":{"content":"result"}}]}')) as call:
            PolishClient().polish(raw, base_url="https://example.com/v1",
                                 api_key="synthetic", model="test",
                                 prompt=polish_prompt_for_text(raw, settings))
        messages = json.loads(call.call_args.args[0].data)["messages"]
        self.assertEqual(messages[1]["content"], raw)
        self.assertEqual(messages[0]["content"], DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("根据整句的意思和动作顺序", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("Keep ambiguous wording", DEFAULT_POLISH_PROMPT_EN)
        self.assertIn("否定表达", DEFAULT_POLISH_PROMPT_ZH)
        self.assertIn("无法排除其他解释", DEFAULT_POLISH_PROMPT_ZH)


    def test_zhipu_low_latency_parameters_in_streaming_and_non_streaming_requests(self):
        for path in ("/api/paas/v4", "/api/coding/paas/v4"):
            for model, expected in (
                    ("glm-4.7", {"thinking": {"type": "disabled"}}),
                    ("glm-5.3-flash", {"reasoning_effort": "low"})):
                for streaming in (False, True):
                    with self.subTest(path=path, model=model, streaming=streaming):
                        response = (StreamResponse(
                            b'data: {"choices":[{"delta":{"content":"polished"}}]}\n\n'
                            b'data: [DONE]\n\n') if streaming else Response(
                                b'{"choices":[{"message":{"content":"polished"}}]}'))
                        seen = []
                        with patch("doubao_input.polish.open_request", return_value=response) as call:
                            result = PolishClient().polish(
                                "synthetic text", base_url="https://open.bigmodel.cn" + path,
                                api_key="fake-key", model=model, prompt="Polish text",
                                on_progress=seen.append if streaming else None)
                        payload = json.loads(call.call_args.args[0].data)
                        self.assertEqual({key: payload[key] for key in
                                          ("thinking", "reasoning_effort") if key in payload}, expected)
                        self.assertEqual(payload["stream"], streaming)
                        self.assertEqual(result, "polished")
                        self.assertEqual(seen, ["polished"] if streaming else [])

    def test_deepseek_and_luna_reasoning_requests_follow_settings(self):
        for url, model in (("https://api.deepseek.com", "deepseek-flash"), ("https://api.openai.com/v1", "gpt-6-luna")):
            for enabled in (False, True):
                settings = Settings(polish_base_url=url, polish_model=model, polish_reasoning_enabled=enabled)
                response = Response(b'{"choices":[{"message":{"content":"done"}}]}')
                with self.subTest(model=model, enabled=enabled), patch("doubao_input.polish.open_request", return_value=response) as call:
                    request_polish(PolishClient(), settings, "synthetic", "text", "Polish")
                    payload = json.loads(call.call_args.args[0].data)
                    if model == "deepseek-flash":
                        self.assertEqual(payload["thinking"]["type"], "enabled" if enabled else "disabled")
                    else:
                        self.assertEqual(payload["reasoning_effort"], "medium" if enabled else "none")
                        self.assertEqual("temperature" in payload, not enabled)

    def test_polish_origin_policy_and_saved_key_scope(self):
        from doubao_input.settings import polish_origin
        for endpoint in ("http://localhost:8000/v1", "http://127.0.0.1/v1", "http://[::1]/v1"):
            self.assertTrue(chat_completions_url(endpoint).endswith("/chat/completions"))
        with self.assertRaises(ValueError):
            chat_completions_url("http://example.test/v1")
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"XDG_CONFIG_HOME": root}):
            base = "https://example.test/v1"
            path = ApiKeyStore.path(base)
            path.parent.mkdir(parents=True)
            (path.parent / "polish_api_key").write_text("legacy")
            self.assertFalse(ApiKeyStore.load(base))
            (path.parent / "settings.json").write_text(json.dumps({
                "polish_base_url": "http://example.test/v1", "polish_enabled": True,
                "microphone": "synthetic-mic"}))
            upgraded = Settings.load()
            self.assertFalse(upgraded.polish_enabled)
            self.assertEqual(upgraded.polish_base_url, base)
            self.assertEqual(upgraded.microphone, "synthetic-mic")
            ApiKeyStore.save("first", base)
            self.assertEqual(ApiKeyStore.load("https://EXAMPLE.test:443/other"), "first")
            self.assertFalse(ApiKeyStore.load("https://example.test:444/v1"))
            self.assertFalse(ApiKeyStore.load("https://other.test/v1"))
            self.assertNotEqual(polish_origin("http://localhost/"), polish_origin("https://localhost/"))

    def test_endpoint_join(self):
        self.assertEqual(chat_completions_url("https://example.test/v1/"),
                         "https://example.test/v1/chat/completions")

    def test_deepseek_fast_mode_extension_is_not_sent_to_unknown_providers(self):
        for base, expected in (("https://api.deepseek.com/v1", True),
                               ("https://example.test/v1", False)):
            response = Response(b'{"choices":[{"message":{"content":"ok"}}]}')
            with patch("doubao_input.polish.open_request", return_value=response) as call:
                PolishClient().polish("text", base_url=base, api_key="key",
                                      model="model", prompt="prompt")
            payload = json.loads(call.call_args.args[0].data)
            self.assertEqual("thinking" in payload, expected)
            if expected:
                self.assertEqual(payload["thinking"], {"type": "disabled"})

    def test_client_parses_compatible_response_without_leaking_key(self):
        response = Response(json.dumps({"choices": [{"message": {"content": " polished "}}]}).encode())
        with patch("doubao_input.polish.open_request", return_value=response) as open_url:
            result = PolishClient().polish("raw", base_url="https://example.test/v1",
                api_key="secret", model="model", prompt="prompt")
        self.assertEqual(result, "polished")
        request = open_url.call_args.args[0]
        self.assertEqual(request.headers["Authorization"], "Bearer secret")

    def test_client_streams_cumulative_replacement_text(self):
        body = (b'data: {"choices":[{"delta":{"content":"clear "}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"text"}}]}\n\n'
                b'data: [DONE]\n\n')
        seen = []
        with patch("doubao_input.polish.open_request",
                   return_value=StreamResponse(body)):
            result = PolishClient().polish("raw", base_url="https://example.test/v1",
                api_key="secret", model="model", prompt="prompt",
                on_progress=seen.append)
        self.assertEqual(result, "clear text")
        self.assertEqual(seen, ["clear ", "clear text"])

    def test_nonstream_rejects_truncated_and_filtered_results(self):
        for reason in ("length", "content_filter", "unknown_failure"):
            body = json.dumps({"choices": [{"message": {"content": "partial"},
                                             "finish_reason": reason}]}).encode()
            with self.subTest(reason=reason), patch("doubao_input.polish.open_request", return_value=Response(body)):
                with self.assertRaisesRegex(ValueError, "ended before completion"):
                    PolishClient().polish("synthetic", base_url="https://example.test/v1",
                                          api_key="synthetic", model="test", prompt="test")

    def test_stream_rejects_partial_text_after_abrupt_eof_or_length_limit(self):
        responses = (
            b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n',
            (b'data: {"choices":[{"delta":{"content":"partial"},'
             b'"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'),
        )
        for body in responses:
            with self.subTest(body=body), self.assertRaisesRegex(
                    ValueError, "ended before completion"):
                PolishClient._read_stream(StreamResponse(body), lambda _text: None)

    def test_stream_accepts_stop_and_ignores_usage_only_event(self):
        body = (b'data: {"choices":[{"delta":{"content":"complete"}}]}\n\n'
                b'data: {"choices":[],"usage":{"total_tokens":1}}\n\n'
                b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n')
        self.assertEqual(PolishClient._read_stream(StreamResponse(body), lambda _text: None),
                         "complete")

    def test_api_key_is_owner_only_and_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"XDG_CONFIG_HOME": root}):
            base = "https://example.test/v1"
            ApiKeyStore.save("secret", base)
            self.assertEqual(ApiKeyStore.load(base), "secret")
            self.assertEqual(ApiKeyStore.path(base).stat().st_mode & 0o777, 0o600)
            ApiKeyStore.path(base).unlink()
            target = Path(root) / "target"
            target.write_text("secret")
            ApiKeyStore.path(base).symlink_to(target)
            with self.assertRaises(OSError):
                ApiKeyStore.load(base)

    def test_cancelled_manager_ignores_late_result(self):
        queued = []
        client = Mock()
        client.polish.return_value = "polished"
        manager = PolishManager(lambda callback: queued.append(callback), client)
        completed = Mock()
        manager.start("raw", Settings(), "key", completed)
        while not queued:
            pass
        manager.cancel()
        queued.pop()()
        completed.assert_not_called()
        manager.close()

    def test_final_request_has_a_separate_lane_from_stale_preview(self):
        dispatches = Queue()
        preview_started = Event()
        release_preview = Event()
        client = Mock()

        def polish(text, **_kwargs):
            text = json.loads(text)["transcript"]
            if text == "preview":
                preview_started.set()
                release_preview.wait()
            return text + " polished"

        client.polish.side_effect = polish
        manager = PolishManager(dispatches.put, client)
        self.addCleanup(manager.close)
        self.addCleanup(release_preview.set)

        preview_done, final_done = Mock(), Mock()
        manager.start("preview", Settings(), "key", preview_done, speculative=True)
        self.assertTrue(preview_started.wait(5), "preview did not reach the client")
        manager.start("final", Settings(), "key", final_done)

        # Final delivery must complete while the preview is still held.
        dispatches.get(timeout=5)()
        final_done.assert_called_once_with("final polished", "")
        preview_done.assert_not_called()

    def test_polish_preferences_validate(self):
        Settings(polish_enabled=True).validate()
        for values in ({"polish_base_url": "file:///tmp/api"},
                       {"polish_model": ""}, {"polish_prompt_zh": ""},
                       {"polish_prompt_en": ""},
                       {"polish_enabled": "yes"}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Settings(**values).validate()

    def test_prompt_selection_uses_dominant_transcript_language(self):
        settings = Settings(polish_prompt_zh="ZH", polish_prompt_en="EN")
        for text, expected in (("目前用 API 测试", "ZH"),
                               ("Please test the API 接口", "EN"),
                               ("1234...", "EN")):
            with self.subTest(text=text):
                self.assertEqual(polish_prompt_for_text(text, settings), expected)
        self.assertNotEqual(DEFAULT_POLISH_PROMPT_ZH, DEFAULT_POLISH_PROMPT_EN)

    def test_five_second_deadline_delivers_once_and_ignores_late_stream(self):
        release = Event()
        entered = Event()
        queued = []
        completed, progress = Mock(), Mock()
        def stalled(*args, **kwargs):
            entered.set()
            release.wait(2)
            kwargs["on_progress"]("late")
            return "late"
        with patch("doubao_input.polish.Timer") as timer:
            manager = PolishManager(queued.append, Mock(polish=stalled))
            try:
                manager.start("original", Settings(), "key", completed, progress=progress)
                self.assertTrue(entered.wait(1))
                self.assertEqual(timer.call_args.args[0], 5)
                timer.call_args.args[1]()
                queued.pop(0)()
                completed.assert_called_once_with(None, "Polishing exceeded 5 seconds")
                release.set()
                manager._executor.shutdown(wait=True)
                for callback in queued:
                    callback()
                progress.assert_not_called()
                self.assertEqual(completed.call_count, 1)
            finally:
                release.set()
                manager.close()
