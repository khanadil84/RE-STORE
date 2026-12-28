import json
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from starlette.websockets import WebSocketDisconnect

from backend.app.api import voice_router
from backend.app.services import conversation_memory as memory
from backend.app.services import voice_service

try:
    from test_voice_operator import FakeUpstream, VoiceTestBase
except ImportError:  # pragma: no cover - package-style import
    from backend.tests.test_voice_operator import FakeUpstream, VoiceTestBase


class DyingUpstream:
    """Upstream that dies right after session.begin, like a dropped socket."""

    def __init__(self):
        self.sent = []
        self._step = 0

    async def send(self, message: str) -> None:
        self.sent.append(message)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        if self._step == 0:
            self._step += 1
            return json.dumps({"event": "session.begin", "language": "hi-IN"})
        raise RuntimeError("upstream connection dropped")


class SttRelayRecoveryTests(VoiceTestBase):
    def _connect(self, session_id, mission_id=None):
        url = f"/api/voice/sessions/{session_id}/stt"
        if mission_id is not None:
            url = f"{url}?mission_id={mission_id}"
        return self.client.websocket_connect(url)

    def test_duration_rollover_sends_window_reset_and_keeps_session(self):
        session = self.open_session()

        @asynccontextmanager
        async def fake_open(_language_code):
            yield FakeUpstream()

        with (
            patch.object(voice_router, "open_stt_upstream", fake_open),
            patch.object(voice_service, "STT_MAX_DURATION_SECONDS", 0.05),
            patch.object(voice_router, "STT_WINDOW_DRAIN_TIMEOUT", 2.0),
        ):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")

                rolled = json.loads(ws.receive_text())
                self.assertEqual(rolled["type"], "session_end")

                reset = json.loads(ws.receive_text())
                self.assertEqual(reset["type"], "stt_window_reset")
                self.assertEqual(reset["reason"], "duration_limit")
                self.assertEqual(reset["window"], 1)
                self.assertIn("context is preserved", reset["message"].lower())

                second_window = json.loads(ws.receive_text())
                self.assertEqual(second_window["type"], "session_begin")

                ws.send_text(json.dumps({"type": "stop"}))
                final_end = json.loads(ws.receive_text())
                self.assertEqual(final_end["type"], "session_end")

                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_text()
                self.assertEqual(ctx.exception.code, 1000)

    def test_duration_cap_reports_duration_exceeded_and_closes(self):
        session = self.open_session()

        @asynccontextmanager
        async def fake_open(_language_code):
            yield FakeUpstream()

        with (
            patch.object(voice_router, "open_stt_upstream", fake_open),
            patch.object(voice_service, "STT_MAX_DURATION_SECONDS", 0.05),
            patch.object(voice_router, "STT_WINDOW_DRAIN_TIMEOUT", 2.0),
            patch.object(voice_router, "STT_MAX_WINDOWS", 1),
        ):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")

                rolled = json.loads(ws.receive_text())
                self.assertEqual(rolled["type"], "session_end")

                error = json.loads(ws.receive_text())
                self.assertEqual(error["type"], "error")
                self.assertEqual(error["code"], "duration_exceeded")

                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_text()
                self.assertEqual(ctx.exception.code, 1000)

    def test_upstream_drop_reconnects_and_restores_the_window(self):
        session = self.open_session()
        opened = []

        @asynccontextmanager
        async def fake_open(_language_code):
            if not opened:
                opened.append("dying")
                yield DyingUpstream()
            else:
                opened.append("fresh")
                yield FakeUpstream()

        with (
            patch.object(voice_router, "open_stt_upstream", fake_open),
            patch.object(voice_router, "STT_UPSTREAM_BACKOFF_SECONDS", 0.01),
        ):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")
                self.assertEqual(first["language"], "hi-IN")

                reconnecting = json.loads(ws.receive_text())
                self.assertEqual(reconnecting["type"], "stt_reconnecting")
                self.assertEqual(reconnecting["attempt"], 1)
                self.assertIn("context is preserved", reconnecting["message"].lower())

                recovered = json.loads(ws.receive_text())
                self.assertEqual(recovered["type"], "session_begin")

                ws.send_text(json.dumps({"type": "stop"}))
                session_end = json.loads(ws.receive_text())
                self.assertEqual(session_end["type"], "session_end")

                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_text()
                self.assertEqual(ctx.exception.code, 1000)

        self.assertEqual(opened, ["dying", "fresh"])

    def test_client_disconnect_closes_the_upstream_context(self):
        session = self.open_session()
        exited = []

        @asynccontextmanager
        async def fake_open(_language_code):
            try:
                yield FakeUpstream()
            finally:
                exited.append(True)

        with patch.object(voice_router, "open_stt_upstream", fake_open):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")
                ws.close()

        self.assertEqual(exited, [True])


class VoiceTurnMemoryTests(VoiceTestBase):
    def test_turn_meta_carries_detected_language_and_memory_notes(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={"reply": "Theek hai, baadh ki jaankari save kar li hai.", "tool": None}
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(
                session["id"], "बाढ़ में घर डूब गया", "client-turn-lang01"
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        meta = events[0]
        self.assertEqual(meta["type"], "meta")
        self.assertEqual(meta["detected_language"], "hi-IN")

        memory_notes = meta.get("memory") or {}
        recorded = memory_notes.get("recorded_facts") or []
        self.assertTrue(recorded)
        self.assertEqual(recorded[0]["key"], "disaster_type")
        self.assertEqual(recorded[0]["value"], "flood")
        self.assertEqual(recorded[0]["provenance"], memory.PROVENANCE_USER_STATED)
        self.assertIn("disaster_type", memory_notes.get("answered_topics") or [])

        with self.raw_db() as conn:
            row = conn.execute(
                """
                SELECT provenance FROM conversation_memory
                WHERE mission_id = ? AND fact_key = 'disaster_type'
                """,
                (self.mission_id,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["provenance"], memory.PROVENANCE_USER_STATED)

    def test_uncertain_transcript_is_flagged_for_confirmation(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": "Kya aap kehna kya chahte hain?", "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(
                session["id"], "[inaudible] kya hua", "client-turn-unc01"
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertIn("stt_uncertain", events[0]["risk_flags"])

    def test_duplicate_question_about_answered_topic_is_prevented(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {"reply": "Theek hai, document ki jaankari save kar di hai.", "tool": None},
                {
                    "reply": (
                        "Kya aapke paas ration card hai? "
                        "Main aapki madad karunga."
                    ),
                    "tool": None,
                },
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            first = self.post_turn(
                session["id"],
                "mera aadhaar card aur ration card gayab ho gaye",
                "client-turn-dup01",
            )
            self.assertEqual(first.status_code, 200, first.text)

            second = self.post_turn(
                session["id"],
                "ab kya karoon",
                "client-turn-dup02",
            )
            self.assertEqual(second.status_code, 200, second.text)

        events = self.parse_events(second)
        meta = events[0]
        self.assertIn("duplicate_question_prevented", meta["risk_flags"])
        self.assertNotIn("ration card hai", meta["assistant_text"])
        self.assertEqual(meta["assistant_text"], "Main aapki madad karunga.")

    def test_wrong_language_reply_is_retried_once_in_hindi(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {"reply": "Your documents are safe with us.", "tool": None},
                {"reply": "आपके दस्तावेज़ सुरक्षित हैं।", "tool": None},
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "मेरा आधार कार्ड डूब गया",
                "client-turn-langretry01",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        flags = events[0]["risk_flags"]
        self.assertIn("language_retry", flags)
        self.assertNotIn("language_mismatch", flags)
        self.assertEqual(events[0]["assistant_text"], "आपके दस्तावेज़ सुरक्षित हैं।")
        self.assertEqual(llm.await_count, 2)

    def test_language_retry_failure_is_flagged_as_mismatch(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {"reply": "Your documents are safe with us.", "tool": None},
                {"reply": "Still answering in English only.", "tool": None},
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "मेरा आधार कार्ड डूब गया",
                "client-turn-langretry02",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        flags = events[0]["risk_flags"]
        self.assertIn("language_retry", flags)
        self.assertIn("language_mismatch", flags)
        self.assertEqual(llm.await_count, 2)

    def test_canned_safety_reply_skips_language_retry(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={
                "reply": "Koshish kar raha hoon.",
                "tool": {"name": "delete_everything", "args": {}},
            }
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "sab kuch hata do",
                "client-turn-langretry03",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.TOOL_FAILURE_REPLY)
        self.assertNotIn("language_retry", events[0]["risk_flags"])
        llm.assert_awaited_once()

    @staticmethod
    def _fake_stream(*_args, **_kwargs):
        async def generator():
            yield b"ID3-fake-audio"

        return generator()


if __name__ == "__main__":
    unittest.main()
