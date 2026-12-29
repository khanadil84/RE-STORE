import asyncio
import base64
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import main as app_main
from backend.app.api import voice_router
from backend.app.core import database
from backend.app.services import voice_service
from backend.app.services.sarvam_client import SarvamServiceError

SAFE_REPLY = "नमस्ते, मैं आपकी मदद करना चाहता हूँ।"


def _fake_stream(*_args, **_kwargs):
    async def generator():
        yield b"ID3-fake-audio"

    return generator()


async def _failing_stream(*_args, **_kwargs):
    raise SarvamServiceError("TTS stream unavailable")
    yield b""  # pragma: no cover


class FakeUpstream:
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
        if self._step == 1:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if any('"event": "end"' in item or '"event":"end"' in item for item in self.sent):
                    break
                await asyncio.sleep(0.005)
            self._step += 1
            return json.dumps({"event": "session.end", "audio_duration_s": 1.5})
        raise StopAsyncIteration

    def sent_events(self):
        return [json.loads(item) for item in self.sent]


class VoiceTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.test_db = self.tmp_path / "test_restore.db"

        @contextmanager
        def closing_connection():
            conn = sqlite3.connect(self.test_db, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()

        self.connection_factory = closing_connection
        self.db_patcher = patch.object(database, "DB_PATH", self.test_db)
        self.conn_patcher_db = patch.object(
            database, "get_connection", closing_connection
        )
        self.conn_patcher_main = patch.object(
            app_main, "get_connection", closing_connection
        )
        self.conn_patcher_voice = patch.object(
            voice_service, "get_connection", closing_connection
        )
        self.conn_patcher_router = patch.object(
            voice_router, "get_connection", closing_connection
        )
        self.db_patcher.start()
        self.conn_patcher_db.start()
        self.conn_patcher_main.start()
        self.conn_patcher_voice.start()
        self.conn_patcher_router.start()

        database.initialize_database()
        self.client = TestClient(app_main.app)

        mission_res = self.client.post(
            "/api/missions",
            json={
                "title": "Voice operator mission",
                "description": "Disaster recovery mission for voice tests.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

    def tearDown(self):
        self.client.close()
        self.conn_patcher_router.stop()
        self.conn_patcher_voice.stop()
        self.conn_patcher_main.stop()
        self.conn_patcher_db.stop()
        self.db_patcher.stop()
        self.tmpdir.cleanup()

    @contextmanager
    def raw_db(self):
        conn = sqlite3.connect(self.test_db, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def create_session(self, **overrides):
        payload = {
            "mission_id": self.mission_id,
            "language_code": "hi-IN",
            "consent": True,
        }
        payload.update(overrides)
        res = self.client.post("/api/voice/sessions", json=payload)
        return res

    def open_session(self, **overrides):
        res = self.create_session(**overrides)
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["session"]

    def post_turn(self, session_id, transcript, client_turn_id):
        return self.client.post(
            f"/api/voice/sessions/{session_id}/turns",
            json={"transcript": transcript, "client_turn_id": client_turn_id},
        )

    @staticmethod
    def parse_events(response):
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]


class VoiceSessionApiTests(VoiceTestBase):
    def test_create_requires_explicit_consent(self):
        res = self.create_session(consent=False)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["detail"]["code"], "consent_required")

    def test_create_rejects_invalid_language(self):
        res = self.create_session(language_code="fr-FR")
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()["detail"]["code"], "invalid_language")

    def test_create_rejects_unknown_mission(self):
        res = self.create_session(mission_id="does-not-exist")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()["detail"]["code"], "mission_not_found")

    def test_session_lifecycle_and_mission_scoping(self):
        session = self.open_session()
        self.assertEqual(session["status"], "open")
        self.assertTrue(session["consent_at"])

        ok = self.client.get(
            f"/api/voice/sessions/{session['id']}",
            params={"mission_id": self.mission_id},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["success"])

        mismatch = self.client.get(
            f"/api/voice/sessions/{session['id']}",
            params={"mission_id": "other-mission"},
        )
        self.assertEqual(mismatch.status_code, 403)
        self.assertEqual(mismatch.json()["detail"]["code"], "mission_mismatch")

        missing = self.client.get("/api/voice/sessions/no-such-session")
        self.assertEqual(missing.status_code, 404)

        ended = self.client.post(
            f"/api/voice/sessions/{session['id']}/end",
            params={"mission_id": self.mission_id},
        )
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(ended.json()["session"]["status"], "ended")

        after_end = self.client.get(f"/api/voice/sessions/{session['id']}")
        self.assertEqual(after_end.status_code, 200)
        self.assertEqual(after_end.json()["session"]["status"], "ended")

        turn_on_ended = self.post_turn(session["id"], "hello there", "turn-ended-1")
        self.assertEqual(turn_on_ended.status_code, 409)
        self.assertEqual(turn_on_ended.json()["detail"]["code"], "session_ended")


class VoiceTurnApiTests(VoiceTestBase):
    def test_turn_streams_ndjson_meta_audio_done(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(session["id"], "namaste, meri madad karo", "client-turn-0001")

        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn("application/x-ndjson", res.headers["content-type"])
        events = self.parse_events(res)
        self.assertEqual([e["type"] for e in events], ["meta", "audio", "done"])
        self.assertFalse(events[0]["duplicate"])
        self.assertEqual(events[0]["assistant_text"], SAFE_REPLY)
        self.assertEqual(events[0]["execution"], "NOT_EXECUTED")
        self.assertIsNone(events[0]["tool"])
        self.assertEqual(
            events[1]["data"], base64.b64encode(b"ID3-fake-audio").decode("ascii")
        )
        self.assertEqual(events[2]["status"], "completed")
        llm.assert_awaited_once()

        with self.raw_db() as conn:
            turn = conn.execute(
                "SELECT * FROM voice_turns WHERE session_id = ?", (session["id"],)
            ).fetchone()
            updated_session = conn.execute(
                "SELECT * FROM voice_sessions WHERE id = ?", (session["id"],)
            ).fetchone()
        self.assertEqual(turn["status"], "completed")
        self.assertEqual(turn["assistant_reply"], SAFE_REPLY)
        self.assertEqual(turn["execution"], "NOT_EXECUTED")
        self.assertEqual(updated_session["turn_count"], 1)

    def test_duplicate_client_turn_id_is_idempotent(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={"reply": "Hello! How can I help you?", "tool": None}
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            first = self.post_turn(session["id"], "hello", "client-turn-dup01")
            second = self.post_turn(session["id"], "hello", "client-turn-dup01")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_events = self.parse_events(first)
        second_events = self.parse_events(second)
        self.assertFalse(first_events[0]["duplicate"])
        self.assertTrue(second_events[0]["duplicate"])
        self.assertEqual(
            first_events[0]["turn_id"], second_events[0]["turn_id"]
        )
        llm.assert_awaited_once()

        with self.raw_db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()[0]
            turn_count = conn.execute(
                "SELECT turn_count FROM voice_sessions WHERE id = ?",
                (session["id"],),
            ).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertEqual(turn_count, 1)

    def test_secret_transcript_short_circuits_before_llm(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "mera OTP 482913 bata raha hoon",
                "client-turn-otp01",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.SENSITIVE_DATA_REPLY)
        self.assertIn("sensitive_data_shared", events[0]["risk_flags"])
        llm.assert_not_awaited()

        with self.raw_db() as conn:
            stored = conn.execute(
                "SELECT user_transcript FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()
        self.assertNotIn("482913", stored["user_transcript"])
        self.assertIn("[REDACTED]", stored["user_transcript"])

    def test_aadhaar_like_number_is_redacted_but_processed(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "mera aadhaar 123456789012 hai",
                "client-turn-aad01",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], SAFE_REPLY)
        self.assertIn("aadhaar_like_number", events[0]["risk_flags"])
        llm.assert_awaited_once()

        with self.raw_db() as conn:
            stored = conn.execute(
                "SELECT user_transcript FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()
        self.assertNotIn("123456789012", stored["user_transcript"])

    def test_read_tool_executes_and_grounds_reply(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {"reply": "Mission ki jaankari le raha hoon.", "tool": {"name": "read_active_mission", "args": {}}},
                {"reply": "Aapka flood recovery mission khula hai.", "tool": None},
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(session["id"], "mera mission kya hai", "client-turn-rd001")

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        tool = events[0]["tool"]
        self.assertEqual(tool["name"], "read_active_mission")
        self.assertEqual(tool["status"], "executed")
        self.assertEqual(tool["result"]["mission"]["id"], self.mission_id)
        self.assertEqual(events[0]["assistant_text"], "Aapka flood recovery mission khula hai.")
        self.assertEqual(llm.await_count, 2)

    def test_unknown_tool_fails_closed(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={
                "reply": "Koshish kar raha hoon.",
                "tool": {"name": "delete_everything", "args": {}},
            }
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(session["id"], "sab kuch hata do", "client-turn-bad01")

        events = self.parse_events(res)
        self.assertEqual(events[0]["tool"]["status"], "failed")
        self.assertEqual(events[0]["assistant_text"], voice_service.TOOL_FAILURE_REPLY)
        self.assertIn("unknown_tool", events[0]["risk_flags"])

    def test_collect_household_information_requires_confirmation(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {
                    "reply": "Parivar ki jaankari jod raha hoon.",
                    "tool": {
                        "name": "collect_household_information",
                        "args": {"facts": [{"key": "family_members", "value": "4"}]},
                    },
                },
                {
                    "reply": "Jaankari save karne ke liye confirm karein.",
                    "tool": None,
                },
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "hamare ghar mein 4 log hain",
                "client-turn-col01",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["tool"]["status"], "requires_confirmation")
        self.assertEqual(events[0]["execution"], "NOT_EXECUTED")
        self.assertEqual(
            events[0]["staged_facts"],
            [{"key": "family_members", "value": "4"}],
        )

        with self.raw_db() as conn:
            fact_count = conn.execute("SELECT COUNT(*) FROM household_facts").fetchone()[0]
        self.assertEqual(fact_count, 0, "spoken words must not store facts")

        turns_res = self.client.get(f"/api/voice/sessions/{session['id']}/turns")
        self.assertEqual(turns_res.status_code, 200)
        turn = turns_res.json()["turns"][0]
        self.assertEqual(turn["tool_status"], "requires_confirmation")

        confirm_res = self.client.post(
            f"/api/voice/sessions/{session['id']}/turns/{turn['id']}/confirm",
            json={"confirm": True},
        )
        self.assertEqual(confirm_res.status_code, 200, confirm_res.text)
        self.assertEqual(confirm_res.json()["execution"], "NOT_EXECUTED")

        with self.raw_db() as conn:
            fact = conn.execute("SELECT * FROM household_facts").fetchone()
            updated = conn.execute(
                "SELECT tool_status FROM voice_turns WHERE id = ?", (turn["id"],)
            ).fetchone()
        self.assertEqual(fact["fact_key"], "family_members")
        self.assertEqual(fact["fact_value"], "4")
        self.assertEqual(fact["mission_id"], self.mission_id)
        self.assertTrue(fact["consent_at"])
        self.assertEqual(updated["tool_status"], "confirmed")

        repeat = self.client.post(
            f"/api/voice/sessions/{session['id']}/turns/{turn['id']}/confirm",
            json={"confirm": True},
        )
        self.assertEqual(repeat.status_code, 409)
        self.assertEqual(repeat.json()["detail"]["code"], "already_resolved")

    def test_rejecting_staged_facts_discards_them(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {
                    "reply": "Jaankari jod raha hoon.",
                    "tool": {
                        "name": "collect_household_information",
                        "args": {"facts": [{"key": "damaged_rooms", "value": "2"}]},
                    },
                },
                {"reply": "Confirm karein.", "tool": None},
            ]
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            self.post_turn(session["id"], "do kamre toot gaye", "client-turn-rej01")

        turns_res = self.client.get(f"/api/voice/sessions/{session['id']}/turns")
        turn = turns_res.json()["turns"][0]
        reject_res = self.client.post(
            f"/api/voice/sessions/{session['id']}/turns/{turn['id']}/confirm",
            json={"confirm": False},
        )
        self.assertEqual(reject_res.status_code, 200)
        self.assertEqual(reject_res.json()["turn"]["tool_status"], "rejected")

        with self.raw_db() as conn:
            fact_count = conn.execute("SELECT COUNT(*) FROM household_facts").fetchone()[0]
        self.assertEqual(fact_count, 0)

    def test_approval_request_stays_not_executed(self):
        session = self.open_session()
        llm = AsyncMock(
            side_effect=[
                {
                    "reply": "Approval ke liye bhej raha hoon.",
                    "tool": {
                        "name": "prepare_approval_request",
                        "args": {"action": "temporary_housing", "details": "Needs review"},
                    },
                },
                {"reply": "Approval Center mein bheja gaya hai.", "tool": None},
            ]
        )

        with self.raw_db() as conn:
            conn.execute(
                "INSERT INTO ai_recovery_plans (mission_id, model, plan_json, created_at) VALUES (?, ?, ?, ?)",
                (self.mission_id, "sarvam-pro", "{}", datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "temporary housing approval chahiye",
                "client-turn-apr01",
            )

        events = self.parse_events(res)
        self.assertEqual(events[0]["tool"]["status"], "executed")
        result = events[0]["tool"]["result"]
        self.assertEqual(result["execution"], "NOT_EXECUTED")
        self.assertEqual(result["status"], "pending")

        with self.raw_db() as conn:
            approval = conn.execute(
                "SELECT * FROM approval_requests WHERE mission_id = ?", (self.mission_id,)
            ).fetchone()
            mission = conn.execute(
                "SELECT status FROM missions WHERE id = ?", (self.mission_id,)
            ).fetchone()
        self.assertEqual(approval["status"], "pending")
        self.assertEqual(mission["status"], "awaiting_approval")

    def test_approval_without_ai_plan_fails_closed(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={
                "reply": "Approval bhej raha hoon.",
                "tool": {
                    "name": "prepare_approval_request",
                    "args": {"action": "cash_assist", "details": "urgent"},
                },
            }
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "cash assistance approval do",
                "client-turn-apr02",
            )

        events = self.parse_events(res)
        self.assertEqual(events[0]["tool"]["status"], "failed")
        self.assertEqual(events[0]["assistant_text"], voice_service.TOOL_FAILURE_REPLY)

        with self.raw_db() as conn:
            count = conn.execute("SELECT COUNT(*) FROM approval_requests").fetchone()[0]
        self.assertEqual(count, 0)

    def test_forbidden_reply_claims_are_replaced(self):
        session = self.open_session()
        llm = AsyncMock(
            return_value={
                "reply": "The application has been submitted and is approved.",
                "tool": None,
            }
        )

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(session["id"], "kya mera form bhar gaya", "client-turn-sf001")

        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.SAFE_FALLBACK_REPLY)
        self.assertIn("claimed_submission", events[0]["risk_flags"])
        self.assertIn("claimed_approval", events[0]["risk_flags"])

    def test_llm_failure_yields_error_and_allows_retry(self):
        session = self.open_session()
        failing_llm = AsyncMock(side_effect=SarvamServiceError("llm down"))
        working_llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", failing_llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            failed = self.post_turn(session["id"], "hello", "client-turn-err01")

        self.assertEqual(failed.status_code, 200)
        failed_events = self.parse_events(failed)
        self.assertEqual(failed_events[0]["type"], "error")
        self.assertEqual(failed_events[0]["code"], "llm_error")
        self.assertEqual(failed_events[1]["status"], "error")

        with patch.object(voice_service, "run_voice_llm", working_llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            retried = self.post_turn(session["id"], "hello", "client-turn-err01")

        self.assertEqual(retried.status_code, 200)
        retry_events = self.parse_events(retried)
        self.assertFalse(retry_events[0]["duplicate"])
        self.assertEqual(retry_events[-1]["status"], "completed")

        with self.raw_db() as conn:
            rows = conn.execute(
                "SELECT status FROM voice_turns WHERE session_id = ?", (session["id"],)
            ).fetchall()
            turn_count = conn.execute(
                "SELECT turn_count FROM voice_sessions WHERE id = ?", (session["id"],)
            ).fetchone()[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "completed")
        self.assertEqual(turn_count, 1)

    def test_tts_failure_reports_error_event(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _failing_stream
        ):
            res = self.post_turn(session["id"], "hello", "client-turn-tts01")

        events = self.parse_events(res)
        self.assertEqual([e["type"] for e in events], ["meta", "error", "done"])
        self.assertEqual(events[1]["code"], "tts_error")
        self.assertEqual(events[2]["status"], "error")

        with self.raw_db() as conn:
            turn = conn.execute(
                "SELECT status, error FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()
        self.assertEqual(turn["error"], "tts_error")

    def test_turn_limit_returns_429(self):
        session = self.open_session()
        with self.raw_db() as conn:
            conn.execute(
                "UPDATE voice_sessions SET turn_count = 100 WHERE id = ?",
                (session["id"],),
            )
            conn.commit()

        res = self.post_turn(session["id"], "hello", "client-turn-lim01")
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.json()["detail"]["code"], "turn_limit_reached")

    def test_expired_session_returns_410(self):
        session = self.open_session()
        expired = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with self.raw_db() as conn:
            conn.execute(
                "UPDATE voice_sessions SET created_at = ? WHERE id = ?",
                (expired, session["id"]),
            )
            conn.commit()

        res = self.post_turn(session["id"], "hello", "client-turn-exp01")
        self.assertEqual(res.status_code, 410)
        self.assertEqual(res.json()["detail"]["code"], "session_expired")

    def test_transcript_validation_rejections(self):
        session = self.open_session()
        too_long = "x" * (voice_service.MAX_TRANSCRIPT_CHARS + 1)
        res = self.post_turn(session["id"], too_long, "client-turn-val01")
        self.assertEqual(res.status_code, 422)

        short_id = self.post_turn(session["id"], "hello", "abc")
        self.assertEqual(short_id.status_code, 422)


class VoiceTurnRecoveryTests(VoiceTestBase):
    """Turn-level recovery for the production voice pipeline failures."""

    def test_tool_variant_payload_completes_turn_without_llm_error(self):
        # Live Sarvam shape: {"tool": "name", "args": {}} with no reply at all.
        session = self.open_session()
        post = AsyncMock(
            side_effect=[
                {"tool": "read_active_mission", "args": {}},
                {"reply": "यह आपकी सक्रिय मिशनस्थिति है।", "tool": None},
            ]
        )

        with patch.object(voice_service, "_post_chat_completion", post), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"],
                "नमस्ते, मेरी मिशन स्थिति बताइए",
                "client-turn-var01",
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual([e["type"] for e in events], ["meta", "audio", "done"])
        self.assertEqual(events[0]["assistant_text"], "यह आपकी सक्रिय मिशनस्थिति है।")
        self.assertEqual(events[0]["tool"]["name"], "read_active_mission")
        self.assertEqual(events[0]["tool"]["status"], "executed")
        self.assertNotIn("llm_error", events[0]["risk_flags"])
        self.assertEqual(events[-1]["status"], "completed")
        self.assertEqual(post.await_count, 2)

        with self.raw_db() as conn:
            turn = conn.execute(
                "SELECT status, tool_name FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()
        self.assertEqual(turn["status"], "completed")
        self.assertEqual(turn["tool_name"], "read_active_mission")

    def test_empty_reply_speaks_honest_fallback_and_completes(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": "", "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(session["id"], "नमस्ते", "client-turn-empty01")

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.REPLY_UNAVAILABLE_REPLY)
        self.assertIn("empty_reply_fallback", events[0]["risk_flags"])
        self.assertEqual(events[-1]["status"], "completed")

        with self.raw_db() as conn:
            turn = conn.execute(
                "SELECT status, error FROM voice_turns WHERE session_id = ?",
                (session["id"],),
            ).fetchone()
        self.assertEqual(turn["status"], "completed")
        self.assertIsNone(turn["error"])

    def test_tool_only_payload_with_failed_grounding_speaks_tool_failure(self):
        session = self.open_session()
        post = AsyncMock(
            side_effect=[
                {"tool": "read_active_mission", "args": {}},
                SarvamServiceError("grounding down"),
            ]
        )

        with patch.object(voice_service, "_post_chat_completion", post), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"], "mera mission batao", "client-turn-var02"
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.TOOL_FAILURE_REPLY)
        self.assertIn("llm_fallback", events[0]["risk_flags"])
        self.assertIn("empty_reply_fallback", events[0]["risk_flags"])
        self.assertEqual(events[0]["tool"]["status"], "executed")
        self.assertEqual(events[-1]["status"], "completed")

    def test_english_duplicate_fallback_is_used_for_english_replies(self):
        session = self.open_session()
        with self.raw_db() as conn:
            answered = voice_service.memory.mark_topics_answered(
                conn,
                self.mission_id,
                "मेरा आधार कार्ड नष्ट हुआ",
                "turn-pre",
            )
            conn.commit()
        self.assertIn("damaged_documents", answered)

        llm = AsyncMock(return_value={"reply": "Which documents were damaged?", "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            res = self.post_turn(
                session["id"], "what about my documents", "client-turn-dupen01"
            )

        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        self.assertEqual(events[0]["assistant_text"], voice_service.DUPLICATE_FALLBACK_EN)
        self.assertIn("duplicate_question_prevented", events[0]["risk_flags"])
        self.assertEqual(events[-1]["status"], "completed")

    def test_short_ack_is_not_flagged_uncertain_but_gibberish_is(self):
        session = self.open_session()
        llm = AsyncMock(return_value={"reply": SAFE_REPLY, "tool": None})

        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", _fake_stream
        ):
            ack = self.post_turn(session["id"], "हाँ", "client-turn-ack01")
            gibberish = self.post_turn(
                session["id"],
                "ही हस द डंब्रो। आईक बूदर हगारी में ब्रब।",
                "client-turn-ack02",
            )

        ack_events = self.parse_events(ack)
        self.assertNotIn("stt_uncertain", ack_events[0]["risk_flags"])
        self.assertEqual(ack_events[-1]["status"], "completed")

        gibberish_events = self.parse_events(gibberish)
        self.assertIn("stt_uncertain", gibberish_events[0]["risk_flags"])
        self.assertEqual(gibberish_events[-1]["status"], "completed")


class VoiceSttWebSocketTests(VoiceTestBase):
    def _connect(self, session_id, mission_id=None):
        url = f"/api/voice/sessions/{session_id}/stt"
        if mission_id is not None:
            url = f"{url}?mission_id={mission_id}"
        return self.client.websocket_connect(url)

    def test_unknown_session_closes_4404(self):
        with self._connect("missing-session", self.mission_id) as ws:
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_text()
        self.assertEqual(ctx.exception.code, 4404)

    def test_mission_mismatch_closes_4403(self):
        session = self.open_session()
        with self._connect(session["id"], "other-mission") as ws:
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_text()
        self.assertEqual(ctx.exception.code, 4403)

    def test_ended_session_closes_4409(self):
        session = self.open_session()
        self.client.post(f"/api/voice/sessions/{session['id']}/end")
        with self._connect(session["id"], self.mission_id) as ws:
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_text()
        self.assertEqual(ctx.exception.code, 4409)

    def test_relay_forwards_audio_and_maps_events(self):
        session = self.open_session()
        fake = FakeUpstream()

        @asynccontextmanager
        async def fake_open(_language_code):
            yield fake

        with patch.object(voice_router, "open_stt_upstream", fake_open):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")
                self.assertEqual(first["language"], "hi-IN")

                ws.send_bytes(b"\x01\x02\x03")
                ws.send_text(json.dumps({"type": "ping"}))
                pong = json.loads(ws.receive_text())
                self.assertEqual(pong["type"], "pong")

                ws.send_text(json.dumps({"type": "stop"}))
                session_end = json.loads(ws.receive_text())
                self.assertEqual(session_end["type"], "session_end")

                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_text()
                self.assertEqual(ctx.exception.code, 1000)

        events = fake.sent_events()
        by_type = {}
        for event in events:
            by_type.setdefault(event["event"], event)

        self.assertEqual(
            by_type["audio_input"]["audio"],
            base64.b64encode(b"\x01\x02").decode("ascii"),
        )
        self.assertIn("ping", by_type)
        self.assertIn("end", by_type)

    def test_oversized_frame_is_rejected_not_forwarded(self):
        session = self.open_session()
        fake = FakeUpstream()

        @asynccontextmanager
        async def fake_open(_language_code):
            yield fake

        with patch.object(voice_router, "open_stt_upstream", fake_open):
            with self._connect(session["id"], self.mission_id) as ws:
                first = json.loads(ws.receive_text())
                self.assertEqual(first["type"], "session_begin")

                ws.send_bytes(b"x" * (voice_service.MAX_AUDIO_FRAME_BYTES + 1))
                error_event = json.loads(ws.receive_text())
                self.assertEqual(error_event["type"], "error")
                self.assertEqual(error_event["code"], "frame_too_large")

                ws.send_text(json.dumps({"type": "stop"}))
                session_end = json.loads(ws.receive_text())
                self.assertEqual(session_end["type"], "session_end")

        events = fake.sent_events()
        self.assertEqual([e["event"] for e in events], ["end"])


class VoiceSafetyUnitTests(VoiceTestBase):
    def test_scan_sensitive_flags_secrets(self):
        self.assertIn("otp", voice_service.scan_sensitive("my OTP is 112233"))
        self.assertIn("password", voice_service.scan_sensitive("password abc"))
        self.assertIn("upi", voice_service.scan_sensitive("mera upi handle"))
        self.assertEqual(voice_service.scan_sensitive("normal recovery question"), [])

    def test_redact_text_masks_aadhaar_and_card_numbers(self):
        redacted, flags = voice_service.redact_text(
            "aadhaar 123456789012 and card 4111111111111111"
        )
        self.assertNotIn("123456789012", redacted)
        self.assertNotIn("4111111111111111", redacted)
        self.assertIn("aadhaar_like_number", flags)
        self.assertIn("card_like_number", flags)

    def test_sanitize_reply_replaces_forbidden_claims(self):
        reply, flags = voice_service.sanitize_reply(
            "The document is authentic and the application was submitted."
        )
        self.assertEqual(reply, voice_service.SAFE_FALLBACK_REPLY)
        self.assertIn("claimed_authenticity", flags)
        self.assertIn("claimed_submission", flags)

        clean, flags = voice_service.sanitize_reply("Aap approval center se madad le sakte hain.")
        self.assertEqual(flags, [])
        self.assertIn("approval center", clean.lower())


if __name__ == "__main__":
    unittest.main()
