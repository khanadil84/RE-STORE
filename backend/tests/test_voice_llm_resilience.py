"""Resilience tests for the voice LLM pipeline.

Covers the failure modes seen against the live Sarvam endpoint: the
tool-variant payload with no reply, malformed JSON (one corrective retry),
fenced content, null content, and transport errors that must not retry.
"""

import unittest
from unittest.mock import patch

import httpx

from backend.app.services import voice_service
from backend.app.services.sarvam_client import (
    SarvamConfigurationError,
    SarvamServiceError,
)

GOOD_REPLY = '{"reply": "नमस्ते, मैं आपकी मदद करूँगा।", "tool": null}'
TOOL_VARIANT = '{"tool": "read_active_mission", "args": {}}'


class FakeResponse:
    def __init__(self, content, status_code=200):
        self._content = content
        self.status_code = status_code
        self.request = httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=self.request,
                response=self,
            )

    def json(self):
        if isinstance(self._content, dict) and "choices" in self._content:
            return self._content
        return {"choices": [{"message": {"content": self._content}}]}


class FakeClient:
    """Scripted stand-in for httpx.AsyncClient."""

    def __init__(self, items):
        self.items = list(items)
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        if not self.items:
            raise AssertionError("unexpected extra HTTP call")
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple) and item[0] == "http":
            return FakeResponse("", status_code=item[1])
        return FakeResponse(item)


def scripted(items):
    client = FakeClient(items)
    factory = lambda *args, **kwargs: client  # noqa: E731
    return client, factory


class RunVoiceLlmTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key_patcher = patch.object(voice_service, "API_KEY", "test-key")
        self.key_patcher.start()
        self.addCleanup(self.key_patcher.stop)

    async def test_reply_only_payload_passes_through(self):
        client, factory = scripted([GOOD_REPLY])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertEqual(result["reply"], "नमस्ते, मैं आपकी मदद करूँगा।")
        self.assertIsNone(result["tool"])
        self.assertEqual(len(client.calls), 1)

    async def test_tool_string_variant_is_accepted_without_retry(self):
        # Production shape seen live: tool as a bare string, reply omitted.
        client, factory = scripted([TOOL_VARIANT])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertEqual(result["reply"], "")
        self.assertEqual(result["tool"], {"name": "read_active_mission", "args": {}})
        self.assertEqual(len(client.calls), 1)

    async def test_malformed_payload_gets_exactly_one_corrective_retry(self):
        client, factory = scripted(['{"thoughts": "hmm"}', GOOD_REPLY])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("नमस्ते", result["reply"])
        self.assertEqual(len(client.calls), 2)
        correction = client.calls[1]["json"]["messages"][-1]
        self.assertEqual(correction["role"], "user")
        self.assertEqual(correction["content"], voice_service.FORMAT_CORRECTION_NOTE)

    async def test_malformed_twice_raises_recoverable_error(self):
        client, factory = scripted(['{"thoughts": "hmm"}', '{"also": "bad"}'])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            with self.assertRaises(voice_service.VoiceLLMMalformedError):
                await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertEqual(len(client.calls), 2)
        # VoiceLLMMalformedError is a SarvamServiceError: existing handlers catch it.
        self.assertTrue(
            issubclass(voice_service.VoiceLLMMalformedError, SarvamServiceError)
        )

    async def test_null_content_is_retried_not_crashed(self):
        # json.loads(None) used to raise an uncaught TypeError.
        client, factory = scripted([None, GOOD_REPLY])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("नमस्ते", result["reply"])
        self.assertEqual(len(client.calls), 2)

    async def test_fenced_json_is_accepted_without_retry(self):
        fenced = "```json\n" + GOOD_REPLY + "\n```"
        client, factory = scripted([fenced])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("नमस्ते", result["reply"])
        self.assertEqual(len(client.calls), 1)

    async def test_non_object_json_is_malformed(self):
        client, factory = scripted(['"just a string"', GOOD_REPLY])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("नमस्ते", result["reply"])
        self.assertEqual(len(client.calls), 2)

    async def test_timeout_raises_service_error_without_retry(self):
        client, factory = scripted([httpx.ConnectTimeout("slow")])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            with self.assertRaises(SarvamServiceError) as ctx:
                await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("ConnectTimeout", str(ctx.exception))
        self.assertEqual(len(client.calls), 1)

    async def test_http_status_error_raises_service_error_without_retry(self):
        client, factory = scripted([("http", 503)])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            with self.assertRaises(SarvamServiceError) as ctx:
                await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertIn("503", str(ctx.exception))
        self.assertEqual(len(client.calls), 1)

    async def test_missing_api_key_raises_configuration_error(self):
        with patch.object(voice_service, "API_KEY", ""):
            with self.assertRaises(SarvamConfigurationError):
                await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])

    async def test_reply_is_truncated_to_4000_chars(self):
        long_reply = '{"reply": "' + ("नमस्ते " * 2000) + '", "tool": null}'
        client, factory = scripted([long_reply])
        with patch.object(voice_service.httpx, "AsyncClient", factory):
            result = await voice_service.run_voice_llm([{"role": "user", "content": "hi"}])
        self.assertEqual(len(result["reply"]), 4000)


class NormalizePayloadTests(unittest.TestCase):
    def test_reply_with_tool_dict_keeps_args(self):
        result = voice_service._normalize_voice_payload(
            {"reply": "hello", "tool": {"name": "read_active_mission"}}
        )
        self.assertEqual(result["reply"], "hello")
        self.assertEqual(result["tool"], {"name": "read_active_mission", "args": {}})

    def test_tool_string_with_top_level_args(self):
        result = voice_service._normalize_voice_payload(
            {"tool": "list_pending_tasks", "args": {"limit": 3}}
        )
        self.assertEqual(result["reply"], "")
        self.assertEqual(
            result["tool"], {"name": "list_pending_tasks", "args": {"limit": 3}}
        )

    def test_missing_reply_and_tool_raises(self):
        with self.assertRaises(voice_service.VoiceLLMMalformedError):
            voice_service._normalize_voice_payload({"thoughts": "no reply here"})

    def test_tool_without_name_raises(self):
        with self.assertRaises(voice_service.VoiceLLMMalformedError):
            voice_service._normalize_voice_payload({"reply": "hi", "tool": {"args": {}}})

    def test_non_dict_tool_args_raises(self):
        with self.assertRaises(voice_service.VoiceLLMMalformedError):
            voice_service._normalize_voice_payload(
                {"reply": "hi", "tool": {"name": "read_active_mission", "args": "nope"}}
            )

    def test_strip_code_fences(self):
        self.assertEqual(
            voice_service._strip_code_fences("```json\n{\"a\": 1}\n```"),
            '{"a": 1}',
        )
        self.assertEqual(voice_service._strip_code_fences('{"a": 1}'), '{"a": 1}')


if __name__ == "__main__":
    unittest.main()
