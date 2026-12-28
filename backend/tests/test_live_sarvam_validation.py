"""Live Sarvam API validation: real speech in, real transcripts, real replies.

Skipped automatically when SARVAM_API_KEY is not configured. Raw audio is
kept in memory only — nothing is written to disk or to the database.

Coverage:
- Phase 1: Hindi/English/Hinglish reply languages, mid-conversation
  switching, TTS language selection (via the real turn pipeline).
- Phase 2: real speech -> Sarvam STT (short/long/noisy/quiet/silent
  audio, and an auth-failure path).
- Phase 3: FastAPI -> STT -> LLM -> TTS pipeline over the real API with
  session lifecycle and storage invariance checks.
"""

import asyncio
import base64
import io
import json
import math
import random
import struct
import time
import unittest
import wave
from pathlib import Path

import httpx
import websockets
from starlette.websockets import WebSocketDisconnect

from backend.app.services import conversation_memory as memory
from backend.app.services import voice_service as voice_service

try:
    from test_voice_operator import VoiceTestBase
except ImportError:  # pragma: no cover - package-style import
    from backend.tests.test_voice_operator import VoiceTestBase

HAS_KEY = bool(voice_service.API_KEY)
STORAGE_DIR = Path(__file__).resolve().parents[2] / "storage"

# --- speech helpers (in-memory only) ---------------------------------------


async def tts_wav(text: str, language_code: str = "hi-IN") -> bytes:
    """Render speech with Bulbul and return WAV bytes (never written)."""
    payload = {
        "text": text,
        "language_code": language_code,
        "model": voice_service.TTS_MODEL,
        "speaker": voice_service.TTS_SPEAKER,
        "output_audio_codec": "wav",
    }
    timeout = httpx.Timeout(60.0, connect=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{voice_service.BASE_URL}/text-to-speech/stream",
            headers={
                "api-subscription-key": voice_service.API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
        )
        response.raise_for_status()
        return response.content


def _resample_linear(samples: list[int], src_rate: int, dst_rate: int) -> list[int]:
    if not samples or src_rate == dst_rate:
        return samples
    out_len = max(1, int(len(samples) * dst_rate / src_rate))
    out = []
    last = len(samples) - 1
    for i in range(out_len):
        pos = i * last / max(out_len - 1, 1)
        j = int(pos)
        frac = pos - j
        a = samples[j]
        b = samples[min(j + 1, last)]
        out.append(int(a + (b - a) * frac))
    return out


def wav_to_pcm16(wav_bytes: bytes, target_rate: int = 16000) -> bytes:
    """Decode a WAV to 16 kHz mono linear16 PCM (STT's expected format)."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        rate = wf.getframerate()
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())

    if width == 2:
        samples = list(struct.unpack("<%dh" % (len(raw) // 2), raw))
    elif width == 1:
        samples = [(b - 128) << 8 for b in raw]
    elif width == 4:
        ints = struct.unpack("<%di" % (len(raw) // 4), raw)
        samples = [v >> 16 for v in ints]
    else:
        raise AssertionError(f"unsupported WAV sample width: {width}")

    if channels > 1:
        samples = [
            sum(samples[i : i + channels]) // channels
            for i in range(0, len(samples), channels)
        ]

    samples = _resample_linear(samples, rate, target_rate)
    return struct.pack("<%dh" % len(samples), *samples)


def scale_pcm(pcm: bytes, factor: float) -> bytes:
    samples = list(struct.unpack("<%dh" % (len(pcm) // 2), pcm))
    scaled = [int(s * factor) for s in samples]
    return struct.pack("<%dh" % len(scaled), *scaled)


def add_noise(pcm: bytes, snr_db: float = 15.0, seed: int = 7) -> bytes:
    """Mix white noise into PCM at the given signal-to-noise ratio."""
    rnd = random.Random(seed)
    samples = list(struct.unpack("<%dh" % (len(pcm) // 2), pcm))
    if not samples:
        return pcm
    signal_power = sum(s * s for s in samples) / len(samples) or 1.0
    noise_power = signal_power / (10 ** (snr_db / 10.0))
    amplitude = max(1, int(math.sqrt(noise_power)))
    noisy = [
        max(-32768, min(32767, s + rnd.randint(-amplitude, amplitude)))
        for s in samples
    ]
    return struct.pack("<%dh" % len(noisy), *noisy)


def silence_pcm(seconds: float = 1.5, rate: int = 16000) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


async def stt_transcribe(
    pcm: bytes, language_code: str = "hi-IN", pacing: float = 0.04, timeout: float = 25.0
) -> dict:
    """Stream PCM into a live Sarvam STT session; collect real events."""
    events = []
    finals = []
    partials = []
    async with voice_service.open_stt_upstream(language_code) as upstream:
        first = await asyncio.wait_for(upstream.recv(), timeout=15)
        events.append(json.loads(first))
        step = 3200  # 100 ms of 16 kHz linear16
        for i in range(0, len(pcm), step):
            await upstream.send(
                json.dumps(
                    {
                        "event": "audio_input",
                        "audio": base64.b64encode(pcm[i : i + step]).decode("ascii"),
                    }
                )
            )
            await asyncio.sleep(pacing)
        await upstream.send(json.dumps({"event": "end"}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                raw = await asyncio.wait_for(
                    upstream.recv(), timeout=max(0.5, deadline - time.monotonic())
                )
            except asyncio.TimeoutError:
                break
            event = json.loads(raw)
            events.append(event)
            if event.get("event") == "transcript.partial":
                partials.append(event.get("text", ""))
            elif event.get("event") == "transcript.final":
                finals.append(event.get("text", ""))
            elif event.get("event") == "session.end":
                break
    return {"events": events, "finals": finals, "partials": partials}


def tts_pcm(text: str, language_code: str = "hi-IN") -> bytes:
    return wav_to_pcm16(asyncio.run(tts_wav(text, language_code)))


def storage_snapshot() -> list[str]:
    if not STORAGE_DIR.exists():
        return []
    return sorted(
        str(p.relative_to(STORAGE_DIR))
        for p in STORAGE_DIR.rglob("*")
        if p.is_file()
    )


def _combined_text(result: dict) -> str:
    return " ".join(result["finals"] or result["partials"]).strip()


@unittest.skipUnless(HAS_KEY, "SARVAM_API_KEY not configured")
class LiveSpeechRecognitionTests(unittest.TestCase):
    """Phase 2: actual spoken audio through Sarvam STT."""

    @classmethod
    def setUpClass(cls):
        cls.hindi_short = tts_pcm("हाँ, मदद चाहिए।", "hi-IN")
        cls.hindi_long = tts_pcm(
            "नमस्ते, बाढ़ में मेरा घर डूब गया और मेरा आधार कार्ड नष्ट हो गया है।"
            " कृपया मेरी मदद करें।",
            "hi-IN",
        )
        cls.english_short = tts_pcm("Yes, I need help.", "en-IN")
        cls.english_long = tts_pcm(
            "Hello, my house is flooded and my Aadhaar card is destroyed. "
            "Please help me recover my documents.",
            "en-IN",
        )
        cls.hinglish = tts_pcm(
            "mera ghar doob gaya hai aur aadhaar card gayab ho gaya, mujhe madad chahiye",
            "en-IN",
        )

    def test_hindi_speech_returns_hindi_transcript(self):
        result = asyncio.run(stt_transcribe(self.hindi_long, "hi-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"no transcript: {result['events'][:4]}")
        self.assertTrue(
            ("आधार" in text) or ("aadhaar" in text.lower()),
            f"expected Aadhaar mention, got: {text}",
        )
        self.assertIn(
            memory.detect_language(text), (memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH)
        )

    def test_english_speech_returns_english_transcript(self):
        result = asyncio.run(stt_transcribe(self.english_long, "en-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"no transcript: {result['events'][:4]}")
        lowered = text.lower()
        self.assertTrue(
            ("flood" in lowered) or ("help" in lowered),
            f"expected flood/help mention, got: {text}",
        )
        self.assertEqual(memory.detect_language(text), memory.LANGUAGE_EN)

    def test_hinglish_speech_returns_hinglish_transcript(self):
        result = asyncio.run(stt_transcribe(self.hinglish, "en-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"no transcript: {result['events'][:4]}")
        lowered = text.lower()
        self.assertTrue(
            ("doob" in lowered)
            or ("डूब" in text)
            or ("aadhaar" in lowered)
            or ("आधार" in text),
            f"expected doob/aadhaar mention, got: {text}",
        )

    def test_short_sentence_is_recognized(self):
        result = asyncio.run(stt_transcribe(self.hindi_short, "hi-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"no transcript for short sentence: {result['events'][:4]}")

    def test_long_sentence_is_fully_recognized(self):
        result = asyncio.run(stt_transcribe(self.hindi_long, "hi-IN"))
        text = _combined_text(result)
        self.assertTrue(text)
        self.assertGreaterEqual(
            len(text), 20, f"transcript suspiciously short: {text!r}"
        )

    def test_noisy_audio_still_returns_transcript(self):
        noisy = add_noise(self.hindi_long, snr_db=15.0)
        result = asyncio.run(stt_transcribe(noisy, "hi-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"no transcript under noise: {result['events'][:4]}")
        self.assertTrue(
            ("आधार" in text)
            or ("aadhaar" in text.lower())
            or ("घर" in text)
            or ("ghar" in text.lower()),
            f"expected key content under noise, got: {text}",
        )

    def test_silent_audio_never_yields_confirmed_speech(self):
        result = asyncio.run(stt_transcribe(silence_pcm(2.0), "hi-IN"))
        for text in result["finals"]:
            clarity = memory.assess_transcript_clarity(text)
            self.assertNotEqual(
                clarity["clarity"],
                memory.CLARITY_CLEAR,
                f"silence produced a 'clear' transcript: {text!r}",
            )

    def test_reversed_speech_is_flagged_uncertain(self):
        # Unintelligible input: the recognizer may still emit a grammatical
        # hallucination. It must never be treated as confirmed speech.
        samples = list(struct.unpack("<%dh" % (len(self.hindi_long) // 2), self.hindi_long))
        reversed_pcm = struct.pack("<%dh" % len(samples), *reversed(samples))
        result = asyncio.run(stt_transcribe(reversed_pcm, "hi-IN"))
        for text in result["finals"]:
            clarity = memory.assess_transcript_clarity(text)
            self.assertNotEqual(
                clarity["clarity"],
                memory.CLARITY_CLEAR,
                f"gibberish transcript treated as confirmed: {text!r} ({clarity})",
            )

    def test_quiet_speech_is_still_recognized(self):
        # Finding: Sarvam normalizes volume — 5% amplitude speech still comes
        # back correct, so confirming it is right (not a silent-uncertain case).
        quiet = scale_pcm(self.hindi_long, 0.05)
        result = asyncio.run(stt_transcribe(quiet, "hi-IN"))
        text = _combined_text(result)
        self.assertTrue(text, f"quiet speech not recognized: {result['events'][:4]}")
        self.assertIn(
            memory.detect_language(text),
            (memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH),
        )

    def test_stt_auth_failure_reports_fatal_error_not_hang(self):
        async def attempt():
            try:
                async with websockets.connect(
                    voice_service.build_stt_url("hi-IN"),
                    additional_headers={"API-SUBSCRIPTION-KEY": "invalid-key-123"},
                    open_timeout=15,
                    close_timeout=5,
                ) as bad:
                    raw = await asyncio.wait_for(bad.recv(), timeout=10)
                    return json.loads(raw)
            except Exception as exc:  # noqa: BLE001 - rejection is also fine
                return {"exception": type(exc).__name__}

        outcome = asyncio.run(asyncio.wait_for(attempt(), timeout=30))
        if "exception" in outcome:
            return  # connection rejected outright: acceptable failure mode
        self.assertEqual(outcome.get("event"), "error", outcome)
        self.assertTrue(outcome.get("is_fatal"), outcome)
        self.assertIn(
            outcome.get("status_code"), (401, 403), outcome
        )
        self.assertNotEqual(outcome.get("event"), "session.begin")


@unittest.skipUnless(HAS_KEY, "SARVAM_API_KEY not configured")
class LiveLanguageTurnTests(VoiceTestBase):
    """Phase 1: real LLM replies validated for language, not just prompted."""

    def test_hindi_turn_gets_hindi_reply_and_audio(self):
        session = self.open_session()
        res = self.post_turn(
            session["id"],
            "बाढ़ में मेरा आधार कार्ड डूब गया, मदद चाहिए",
            "live-lang-hi-01",
        )
        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        reply = events[0]["assistant_text"]
        self.assertIn(
            memory.detect_language(reply),
            (memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH),
            f"expected Hindi reply, got: {reply}",
        )
        self.assertNotIn("language_mismatch", events[0]["risk_flags"])
        audio = [e for e in events if e["type"] == "audio"]
        self.assertTrue(audio, "no TTS audio events returned")
        self.assertTrue(base64.b64decode(audio[0]["data"]), "empty audio chunk")
        self.assertEqual(events[-1]["status"], "completed")
        self.assertEqual(events[0]["execution"], "NOT_EXECUTED")

    def test_english_turn_gets_english_reply_and_audio(self):
        session = self.open_session(language_code="en-IN")
        res = self.post_turn(
            session["id"],
            "My house is flooded and my documents are destroyed, please help",
            "live-lang-en-01",
        )
        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        reply = events[0]["assistant_text"]
        self.assertEqual(
            memory.detect_language(reply),
            memory.LANGUAGE_EN,
            f"expected English reply, got: {reply}",
        )
        self.assertNotIn("language_mismatch", events[0]["risk_flags"])
        self.assertTrue([e for e in events if e["type"] == "audio"])
        self.assertEqual(events[-1]["status"], "completed")

    def test_hinglish_turn_gets_natural_hinglish_reply(self):
        session = self.open_session()
        res = self.post_turn(
            session["id"],
            "mera aadhaar card doob gaya hai, gmail par photo hai, mujhe madad chahiye",
            "live-lang-hing-01",
        )
        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)
        reply = events[0]["assistant_text"]
        detected = memory.detect_language(reply)
        self.assertIn(
            detected,
            (memory.LANGUAGE_HINGLISH, memory.LANGUAGE_EN),
            f"expected natural Hinglish/English reply, got: {reply}",
        )
        self.assertNotIn("language_mismatch", events[0]["risk_flags"])
        self.assertTrue([e for e in events if e["type"] == "audio"])

    def test_mid_conversation_language_switch(self):
        session = self.open_session()

        hi = self.parse_events(
            self.post_turn(session["id"], "बाढ़ में घर डूब गया", "live-switch-hi")
        )
        self.assertIn(
            memory.detect_language(hi[0]["assistant_text"]),
            (memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH),
            f"turn 1 should stay Hindi: {hi[0]['assistant_text']}",
        )

        en = self.parse_events(
            self.post_turn(
                session["id"],
                "Now please answer in English, what should I do next?",
                "live-switch-en",
            )
        )
        self.assertEqual(
            memory.detect_language(en[0]["assistant_text"]),
            memory.LANGUAGE_EN,
            f"turn 2 should switch to English: {en[0]['assistant_text']}",
        )
        self.assertNotIn("language_mismatch", en[0]["risk_flags"])


@unittest.skipUnless(HAS_KEY, "SARVAM_API_KEY not configured")
class LiveFullPipelineTests(VoiceTestBase):
    """Phase 3: FastAPI -> STT -> LLM -> TTS with real Sarvam calls."""

    def _stt_leg(self, session_id: str, pcm: bytes) -> str:
        finals = []
        with self.client.websocket_connect(
            f"/api/voice/sessions/{session_id}/stt?mission_id={self.mission_id}"
        ) as ws:
            first = json.loads(ws.receive_text())
            self.assertEqual(first["type"], "session_begin")
            step = 3200
            for i in range(0, len(pcm), step):
                ws.send_bytes(pcm[i : i + step])
                time.sleep(0.04)
            ws.send_text(json.dumps({"type": "stop"}))
            try:
                while True:
                    event = json.loads(ws.receive_text())
                    if event["type"] == "final" and event.get("text"):
                        finals.append(event["text"])
                    if event["type"] in ("session_end", "error"):
                        break
            except WebSocketDisconnect:
                pass
        self.assertTrue(finals, "STT leg produced no final transcript")
        return finals[-1]

    def test_hindi_pipeline_session_to_speaker(self):
        before = storage_snapshot()
        session = self.open_session()

        transcript = self._stt_leg(session["id"], self._hindi_pcm())
        res = self.post_turn(session["id"], transcript, "live-pipeline-hi-01")
        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)

        self.assertEqual(events[0]["type"], "meta")
        reply = events[0]["assistant_text"]
        self.assertIn(
            memory.detect_language(reply),
            (memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH),
            f"pipeline reply not Hindi: {reply}",
        )
        audio = [e for e in events if e["type"] == "audio"]
        self.assertGreater(len(audio), 0)
        total_bytes = sum(len(base64.b64decode(a["data"])) for a in audio)
        self.assertGreater(total_bytes, 1000, "TTS returned no audible payload")
        self.assertEqual(events[-1]["status"], "completed")

        ended = self.client.post(
            f"/api/voice/sessions/{session['id']}/end",
            params={"mission_id": self.mission_id},
        )
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(ended.json()["session"]["status"], "ended")
        self.assertEqual(before, storage_snapshot(), "raw audio was written to storage")

    def test_english_pipeline_session_to_speaker(self):
        before = storage_snapshot()
        session = self.open_session(language_code="en-IN")

        transcript = self._stt_leg(session["id"], self._english_pcm())
        res = self.post_turn(session["id"], transcript, "live-pipeline-en-01")
        self.assertEqual(res.status_code, 200, res.text)
        events = self.parse_events(res)

        reply = events[0]["assistant_text"]
        self.assertEqual(
            memory.detect_language(reply),
            memory.LANGUAGE_EN,
            f"pipeline reply not English: {reply}",
        )
        audio = [e for e in events if e["type"] == "audio"]
        self.assertGreater(len(audio), 0)
        self.assertEqual(events[-1]["status"], "completed")

        ended = self.client.post(
            f"/api/voice/sessions/{session['id']}/end",
            params={"mission_id": self.mission_id},
        )
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(before, storage_snapshot(), "raw audio was written to storage")

    @classmethod
    def _hindi_pcm(cls) -> bytes:
        if not hasattr(cls, "_hindi_pcm_cache"):
            cls._hindi_pcm_cache = tts_pcm(
                "नमस्ते, बाढ़ में मेरा घर डूब गया, मदद चाहिए।", "hi-IN"
            )
        return cls._hindi_pcm_cache

    @classmethod
    def _english_pcm(cls) -> bytes:
        if not hasattr(cls, "_english_pcm_cache"):
            cls._english_pcm_cache = tts_pcm(
                "Hello, my house is flooded, I need help.", "en-IN"
            )
        return cls._english_pcm_cache


if __name__ == "__main__":
    unittest.main()
