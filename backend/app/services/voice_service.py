import asyncio
import base64
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import websockets
from pydantic import BaseModel, Field, ValidationError

from backend.app.core.database import get_connection
from backend.app.services import conversation_memory as memory
from backend.app.services import recovery_orchestrator as orchestrator
from backend.app.services.sarvam_client import (
    API_KEY,
    BASE_URL,
    MODEL,
    SarvamConfigurationError,
    SarvamServiceError,
)

logger = logging.getLogger("restore.voice")

STT_MODEL = "saaras:v4"
TTS_MODEL = "bulbul:v4-flash"
TTS_SPEAKER = os.getenv("SARVAM_VOICE_SPEAKER", "").strip() or "shubh_enhi_ads"
VOICE_LLM_MODEL = os.getenv("SARVAM_VOICE_MODEL", "").strip() or MODEL

DEFAULT_LANGUAGE = "hi-IN"
ALLOWED_LANGUAGES = {"hi-IN", "en-IN", "auto"}
TTS_LANGUAGE_FOR_AUTO = "hi-IN"

MAX_TRANSCRIPT_CHARS = 2000
MAX_HOUSEHOLD_CONTEXT_BYTES = 8192
MAX_AUDIO_FRAME_BYTES = 16000
MAX_TURNS_PER_SESSION = 100
SESSION_MAX_AGE_SECONDS = 1800
STT_MAX_DURATION_SECONDS = 300
STT_OPEN_TIMEOUT_SECONDS = 10
LLM_TIMEOUT_SECONDS = 30.0
TTS_TIMEOUT_SECONDS = 60.0
TTS_MAX_CHARS = 3500
HISTORY_LIMIT = 10
TOOL_RESULT_MAX_CHARS = 3000

EXECUTION_NOT_EXECUTED = "NOT_EXECUTED"

TOOL_FAILURE_REPLY = (
    "माफ़ कीजिए, वह जानकारी अभी उपलब्ध नहीं हो सकी। "
    "हम अपनी बातचीत जारी रख सकते हैं।"
)
SENSITIVE_DATA_REPLY = (
    "कृपया कभी भी अपना OTP, पासवर्ड, PIN या बैंक विवरण किसी के साथ साझा न करें। "
    "मैंने यह जानकारी संग्रहीत नहीं की है। "
    "हम आपकी रिकवरी यात्रा जारी रख सकते हैं।"
)
SAFE_FALLBACK_REPLY = (
    "यह AI सुझाव मात्र है, पुष्टि नहीं। "
    "कोई भी आवेदन या बाहरी कार्रवाई स्वतः नहीं की गई है। "
    "आगे की कार्रवाई के लिए Approval Center से मानवीय अनुमोदन आवश्यक है।"
)
# Spoken when the model produced nothing usable: honest about the failure
# instead of pretending an empty reply was a success.
REPLY_UNAVAILABLE_REPLY = (
    "माफ़ कीजिए, इस सवाल का जवाब तैयार नहीं हो पाया। "
    "कृपया अपना सवाल दोबारा पूछें।"
)
DUPLICATE_FALLBACK_EN = (
    "Okay, I have noted that. Let us move on to the next step."
)

# Fixed safety copy: never rewritten by the language-retry pass.
CANNED_REPLIES = frozenset(
    {TOOL_FAILURE_REPLY, SENSITIVE_DATA_REPLY, SAFE_FALLBACK_REPLY, REPLY_UNAVAILABLE_REPLY}
)

VOICE_SYSTEM_PROMPT = """You are RE:STORE, an empathetic household disaster recovery assistant operating as a voice operator.

Speak naturally in Hindi by default. Understand Hinglish and respond in the user's preferred language: if the user writes or speaks in English, answer in English; if they mix Hindi and English, follow their mix. Keep one language per reply unless the user switches.

Your responsibilities:
- Understand the household's disaster situation.
- Ask one clear question at a time.
- Collect household information.
- Identify missing essential documents.
- Explain possible recovery steps.
- Help organize evidence.
- Create structured recovery tasks.
- Explain approval requirements.

Conversation memory rules:
- A labelled memory block appears below the rules. It lists facts with provenance and topics already answered.
- NEVER re-ask a topic marked as already answered, and never ask the same question twice in one conversation.
- Ask only about the missing topics that matter next, one at a time.
- Treat USER_STATED as what the household said (still not independently verified).
- Treat AI_INFERRED as your own guess: never present it as confirmed, and ask the household to confirm it before relying on it.
- Treat EVIDENCE_SUPPORTED as matching an uploaded evidence record; it is still not authenticated.
- If speech recognition for the latest utterance was flagged as uncertain, first confirm in one short sentence what you understood, then continue.

Rules:
- Keep replies short and conversational: 1 to 3 sentences, meant to be spoken aloud.
- Do not overwhelm users with long questionnaires.
- Never fabricate documents, evidence, eligibility, government benefit approvals, application submissions, or recovery outcomes.
- Never invent official procedures, fees, forms, office addresses or timelines. Say the procedure must be verified with the issuing authority.
- Clearly distinguish AI suggestions from confirmed facts.
- Never ask for passwords, OTPs, banking PINs, or card numbers.
- Never claim that any document is authentic, verified, or genuine.
- Never claim that anything was submitted, applied for, or approved. Approval is authorization, not execution; sensitive actions require explicit human approval in the Approval Center.
- If the user asks you to submit, apply, or contact authorities, explain that a human approval step is required first.
- When the user asks about the current recovery stage, why a task is recommended, what tasks are pending, what evidence is missing, or which outcomes are confirmed, call the matching read-only tool and explain its result briefly in the user's language. Only report outcomes the tool lists as confirmed; never claim anything was submitted, approved or verified on your own.

You may request at most one tool call per turn, and only when it clearly helps.

Available tools (use null when not needed):
- read_active_mission: args {} — read the active recovery mission.
- read_household_profile: args {} — read known household profile facts.
- list_evidence_records: args {} — list evidence record metadata (no file contents).
- read_recovery_plan: args {} — read the current recovery plan (rule-based, AI and autonomous).
- collect_household_information: args {"facts": [{"key": "...", "value": "..."}]} — stage household facts. They are stored only after the user explicitly confirms in the interface. Never treat spoken words alone as consent to store anything.
- create_recovery_task: args {"title": "...", "detail": "...", "approval_required": false, "depends_on": []} — create a structured recovery task for the mission.
- prepare_approval_request: args {"action": "...", "details": "...", "task_id": null} — prepare an approval request for human review. This never executes anything externally. An identical pending request is reused instead of duplicated.
- record_conversation_memory: args {"facts": [{"key": "...", "value": "...", "provenance": "AI_INFERRED"}], "answered_topics": ["disaster_type"]} — remember facts and topics from this conversation. Provenance you claim is verified by the backend: you may not mark anything EVIDENCE_SUPPORTED yourself, and USER_STATED only counts when the value really appears in what the household said.
- read_recovery_status: args {} — read this mission's recovery lifecycle stage, progress, pending approvals, blocked tasks, missing evidence and human-confirmed outcomes.
- recommend_next_action: args {} — ask the recovery orchestrator for the single next recommended action, its reason, confidence, missing information and whether human approval is required.
- list_pending_tasks: args {} — list pending recovery tasks in priority order.
- explain_missing_evidence: args {} — list required evidence documents that are still missing for this mission.

Respond with ONLY one JSON object, no Markdown:
{"reply": "<short spoken reply in the user's language>", "tool": null}
or
{"reply": "<short spoken acknowledgement>", "tool": {"name": "<tool name>", "args": {}}}
"""

SECRET_PATTERNS = [
    (re.compile(r"\botp\b", re.I), "otp"),
    (re.compile(r"ओटीपी"), "otp"),
    (re.compile(r"\bpassword\b", re.I), "password"),
    (re.compile(r"पासवर्ड"), "password"),
    (re.compile(r"\bpin\b", re.I), "pin"),
    (re.compile(r"\bcvv\b", re.I), "cvv"),
    (re.compile(r"\bcvc\b", re.I), "cvv"),
    (re.compile(r"यूपीआई"), "upi"),
    (re.compile(r"\bupi\b", re.I), "upi"),
    (re.compile(r"\b\d{13,19}\b"), "card_like_number"),
]

PII_PATTERNS = [
    (re.compile(r"\b\d{12}\b"), "aadhaar_like_number"),
]

FORBIDDEN_REPLY_PATTERNS = [
    (re.compile(r"\bi\s+(?:have\s+|'ve\s+)?submitted\b", re.I), "claimed_submission"),
    (re.compile(r"\b(?:application|form|request)\s+(?:has\s+been|was)\s+submitted\b", re.I), "claimed_submission"),
    (re.compile(r"\bsubmitted\s+(?:your|the)\s+(?:application|form)\b", re.I), "claimed_submission"),
    (re.compile(r"आवेदन\s+(?!नहीं)(?:भेज|जमा)"), "claimed_submission"),
    (re.compile(r"\bwe\s+guarantee\b|\bguaranteed\b|100\s*%", re.I), "guarantee_claim"),
    (re.compile(r"\b(?:is|has been|was)\s+approved\b", re.I), "claimed_approval"),
    (re.compile(r"मंजूर(?:ी)?\s+(?:हो गया|प्राप्त|दी गई)"), "claimed_approval"),
    (
        re.compile(
            r"\b(?:document|certificate)\s+(?:is\s+)?(?:authentic|verified|genuine)\b|"
            r"प्रमाणित\s+(?:दस्तावेज|प्रमाणपत्र)|दस्तावेज\s+प्रमाणित",
            re.I,
        ),
        "claimed_authenticity",
    ),
]

ALLOWED_TOOL_NAMES = {
    "read_active_mission",
    "read_household_profile",
    "list_evidence_records",
    "read_recovery_plan",
    "collect_household_information",
    "create_recovery_task",
    "prepare_approval_request",
    "record_conversation_memory",
    "read_recovery_status",
    "recommend_next_action",
    "list_pending_tasks",
    "explain_missing_evidence",
}

UNCERTAIN_TRANSCRIPT_NOTE = (
    "NOTE: speech recognition for the latest utterance may be unreliable: "
    "\"{transcript}\". Do not guess and never invent words. First confirm in "
    "one short sentence what you understood; if you cannot understand it, ask "
    "the user to repeat rather than answering from assumption. Then continue "
    "in the user's language."
)

LANGUAGE_FOLLOW_NOTE = (
    "Current detected conversation language: {language}. "
    "Match it unless the user switches."
)

LANGUAGE_RETRY_NOTE = (
    "Your previous reply was written in the wrong language. "
    "Rewrite it in {language}, keeping the same meaning and the same short "
    "spoken style. Respond with ONLY one JSON object: "
    '{{"reply": "<short spoken reply entirely in {language}>", "tool": null}}'
)

FORMAT_CORRECTION_NOTE = (
    "Your previous response was not usable. Reply with ONLY one JSON object, "
    "no markdown and no extra text, in exactly this shape: "
    '{{"reply": "<short spoken reply>", "tool": null}} '
    'or {{"reply": "<short spoken reply>", '
    '"tool": {{"name": "<allowed tool name>", "args": {{}}}}}}'
)


class VoiceServiceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class VoiceNotFoundError(VoiceServiceError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message, status_code=404)


class VoiceForbiddenError(VoiceServiceError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message, status_code=403)


class VoiceConflictError(VoiceServiceError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message, status_code=409)


class VoiceValidationError(VoiceServiceError):
    def __init__(self, code: str, message: str):
        super().__init__(code, message, status_code=422)


class VoiceRateLimitError(VoiceServiceError):
    def __init__(self, code: str, message: str, status_code: int = 429):
        super().__init__(code, message, status_code=status_code)


class VoiceTurnError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class VoiceLLMMalformedError(SarvamServiceError):
    """The model answered, but its JSON payload could not be normalized.

    Recoverable: run_voice_llm retries once with a corrective instruction
    before giving up. Subclasses SarvamServiceError so every existing
    ``except SarvamServiceError`` handler keeps working. ``raw_content``
    carries the unusable body so the corrective call can echo it back.
    """

    def __init__(self, message: str, raw_content: str | None = None):
        super().__init__(message)
        self.raw_content = raw_content


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def scan_sensitive(text: str) -> list[str]:
    flags = []
    for pattern, flag_id in SECRET_PATTERNS:
        if pattern.search(text) and flag_id not in flags:
            flags.append(flag_id)
    return flags


def redact_text(text: str) -> tuple[str, list[str]]:
    flags = []
    redacted = text
    for pattern, flag_id in SECRET_PATTERNS + PII_PATTERNS:
        if pattern.search(redacted):
            if flag_id not in flags:
                flags.append(flag_id)
            redacted = pattern.sub("[REDACTED]", redacted)
    secret_ids = {flag_id for _, flag_id in SECRET_PATTERNS}
    if secret_ids.intersection(flags):
        redacted = re.sub(r"\d{4,}", "[REDACTED]", redacted)
    return redacted, flags


def sanitize_reply(reply: str) -> tuple[str, list[str]]:
    flags = []
    for pattern, flag_id in FORBIDDEN_REPLY_PATTERNS:
        if pattern.search(reply):
            if flag_id not in flags:
                flags.append(flag_id)
    if flags:
        return SAFE_FALLBACK_REPLY, flags
    return reply, flags


class CollectFact(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=500)


class CollectHouseholdArgs(BaseModel):
    facts: list[CollectFact] = Field(min_length=1, max_length=20)


class CreateTaskArgs(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    detail: str = Field(default="", max_length=1000)
    approval_required: bool = False
    depends_on: list[str] = Field(default_factory=list, max_length=10)


class PrepareApprovalArgs(BaseModel):
    action: str = Field(min_length=3, max_length=200)
    details: str = Field(min_length=5, max_length=3000)
    task_id: str | None = Field(default=None, max_length=64)


class RecordMemoryFact(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=500)
    provenance: str = Field(default=memory.PROVENANCE_AI_INFERRED, max_length=40)


class RecordMemoryArgs(BaseModel):
    facts: list[RecordMemoryFact] = Field(default_factory=list, max_length=20)
    answered_topics: list[str] = Field(default_factory=list, max_length=20)


def build_stt_url(language_code: str) -> str:
    ws_base = BASE_URL.replace("https://", "wss://").replace("http://", "ws://").rstrip("/")
    params = {
        "model": STT_MODEL,
        "language_code": language_code or DEFAULT_LANGUAGE,
        "stream_type": "fast",
        "endpointing": "vad",
        "encoding": "linear16",
        "sample_rate": "16000",
        "silence_duration_ms": "1000",
        "min_speech_duration_ms": "250",
    }
    return f"{ws_base}/speech-to-text-realtime/ws?{urlencode(params)}"


def stt_headers() -> dict:
    return {"API-SUBSCRIPTION-KEY": API_KEY}


@asynccontextmanager
async def open_stt_upstream(language_code: str) -> AsyncIterator:
    if not API_KEY:
        raise SarvamConfigurationError("SARVAM_API_KEY is missing from backend/.env")
    connection = await websockets.connect(
        build_stt_url(language_code),
        additional_headers=stt_headers(),
        open_timeout=STT_OPEN_TIMEOUT_SECONDS,
        close_timeout=5,
        max_size=2**20,
    )
    try:
        yield connection
    finally:
        try:
            await connection.close()
        except Exception:
            pass


def map_upstream_event(event: dict) -> dict | None:
    event_type = event.get("event")
    if event_type == "session.begin":
        return {"type": "session_begin", "language": event.get("language")}
    if event_type == "transcript.partial":
        return {"type": "partial", "text": event.get("text", "")}
    if event_type == "transcript.final":
        return {
            "type": "final",
            "text": event.get("text", ""),
            "language": event.get("language"),
        }
    if event_type == "vad.speech_start":
        return {"type": "vad", "state": "speech_start"}
    if event_type == "vad.speech_end":
        return {"type": "vad", "state": "speech_end"}
    if event_type == "error":
        return {
            "type": "error",
            "code": event.get("code"),
            "message": event.get("message"),
            "fatal": bool(event.get("is_fatal")),
        }
    if event_type == "session.end":
        return {
            "type": "session_end",
            "audio_duration_s": event.get("audio_duration_s"),
        }
    return None


def _empty_reply_fallback(detected_language: str | None) -> str:
    """Honest spoken fallback when the model produced no usable reply."""
    if detected_language == memory.LANGUAGE_EN:
        return "Sorry, I could not prepare an answer for that. Please ask again."
    return REPLY_UNAVAILABLE_REPLY


def pick_tts_language(reply: str, session_language: str | None) -> str:
    """Pick the TTS language from the reply's script, not just the session.

    Lets mid-conversation switches get the right Bulbul voice: Devanagari
    replies are synthesized as Hindi, Latin-only replies as English, and
    mixed replies follow whichever script dominates (falling back to the
    session language when the reply carries no letters at all).
    """
    text = reply or ""
    devanagari = len(memory.DEVANAGARI_RE.findall(text))
    latin = len(memory.LATIN_RE.findall(text))
    if devanagari == 0 and latin > 0:
        return memory.LANGUAGE_EN
    if devanagari > 0 and latin == 0:
        return memory.LANGUAGE_HI
    if devanagari > 0 and latin > 0:
        return memory.LANGUAGE_HI if devanagari >= latin else memory.LANGUAGE_EN
    if session_language in ALLOWED_LANGUAGES and session_language != "auto":
        return session_language
    return DEFAULT_LANGUAGE


def _strip_code_fences(text: str) -> str:
    """Remove markdown code fences around an otherwise-valid JSON body."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _normalize_voice_payload(parsed: dict) -> dict:
    """Coerce the model's JSON into ``{"reply": str, "tool": dict | None}``.

    Accepts the shapes seen in production:
    - ``{"reply": "...", "tool": {"name": ..., "args": {...}} | null}``
    - ``{"tool": "tool_name", "args": {...}}`` with the reply omitted: the
      grounding call composes the spoken reply, so an empty reply is fine
      as long as a usable tool request is present.
    """
    reply = parsed.get("reply")
    tool = parsed.get("tool")
    args = parsed.get("args")

    if isinstance(tool, str):
        tool = {"name": tool, "args": args if isinstance(args, dict) else {}}

    if tool is not None:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool.get("name"):
            raise VoiceLLMMalformedError("Voice LLM returned a malformed tool request")
        tool_args = tool.get("args")
        if tool_args is None:
            tool = {"name": tool["name"], "args": {}}
        elif not isinstance(tool_args, dict):
            raise VoiceLLMMalformedError("Voice LLM returned malformed tool args")
        else:
            tool = {"name": tool["name"], "args": tool_args}

    if isinstance(reply, str) and reply.strip():
        return {"reply": reply.strip()[:4000], "tool": tool}
    if tool is not None:
        return {"reply": "", "tool": tool}
    raise VoiceLLMMalformedError("Voice LLM reply is missing or empty")


async def _post_chat_completion(messages: list[dict], *, timeout: float) -> dict:
    """POST to the Sarvam chat completions endpoint and parse its JSON body.

    Transport, HTTP and envelope problems raise SarvamServiceError and are
    not retried. A payload that parses but is unusable raises
    VoiceLLMMalformedError, which run_voice_llm retries once.
    """
    if not API_KEY:
        raise SarvamConfigurationError("SARVAM_API_KEY is missing from backend/.env")

    payload = {
        "model": VOICE_LLM_MODEL,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 800,
        "response_format": {"type": "json_object"},
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{BASE_URL}/v2/chat/completions",
                headers={
                    "api-subscription-key": API_KEY,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
            content = result["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as exc:
        raise SarvamServiceError(f"Voice LLM returned HTTP {exc.response.status_code}") from exc
    except httpx.HTTPError as exc:
        # Timeouts and connection failures: never a payload problem.
        raise SarvamServiceError(
            f"Voice LLM request failed: {type(exc).__name__}"
        ) from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise SarvamServiceError(
            f"Voice LLM response parsing failed: {type(exc).__name__}"
        ) from exc

    if not isinstance(content, str) or not content.strip():
        raise VoiceLLMMalformedError(
            "Voice LLM returned an empty response body",
            raw_content=content if isinstance(content, str) else None,
        )
    try:
        parsed = json.loads(content)
    except ValueError as exc:
        try:
            parsed = json.loads(_strip_code_fences(content))
        except ValueError:
            raise VoiceLLMMalformedError(
                "Voice LLM did not return valid JSON", raw_content=content
            ) from exc
    if not isinstance(parsed, dict):
        raise VoiceLLMMalformedError(
            "Voice LLM did not return a JSON object", raw_content=content
        )
    return parsed


async def run_voice_llm(messages: list[dict], *, timeout: float = LLM_TIMEOUT_SECONDS) -> dict:
    """Ask the voice LLM for a reply/tool, tolerating its known variants.

    One corrective retry is made for recoverable payload problems (missing
    reply, bare-string tool, fenced or invalid JSON). Timeouts, HTTP errors
    and configuration problems raise immediately without a retry.
    """
    last_seen: str | None = None
    try:
        parsed = await _post_chat_completion(messages, timeout=timeout)
        last_seen = json.dumps(parsed, ensure_ascii=False)[:2000]
        return _normalize_voice_payload(parsed)
    except VoiceLLMMalformedError as exc:
        logger.warning("voice_llm_malformed_retry model=%s", VOICE_LLM_MODEL)
        if last_seen is None:
            last_seen = exc.raw_content

    corrective_messages = list(messages)
    if last_seen:
        corrective_messages.append({"role": "assistant", "content": last_seen})
    corrective_messages.append({"role": "user", "content": FORMAT_CORRECTION_NOTE})
    parsed = await _post_chat_completion(corrective_messages, timeout=timeout)
    return _normalize_voice_payload(parsed)


async def synthesize_stream(text: str, language_code: str) -> AsyncIterator[bytes]:
    if not API_KEY:
        raise SarvamConfigurationError("SARVAM_API_KEY is missing from backend/.env")

    tts_language = language_code if language_code in ALLOWED_LANGUAGES else DEFAULT_LANGUAGE
    if tts_language == "auto":
        tts_language = TTS_LANGUAGE_FOR_AUTO

    payload = {
        "text": text[:TTS_MAX_CHARS],
        "language_code": tts_language,
        "model": TTS_MODEL,
        "speaker": TTS_SPEAKER,
        "output_audio_codec": "mp3",
    }

    timeout = httpx.Timeout(TTS_TIMEOUT_SECONDS, connect=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream(
            "POST",
            f"{BASE_URL}/text-to-speech/stream",
            headers={
                "api-subscription-key": API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
        ) as response:
            if response.status_code != 200:
                body = await response.aread()
                raise SarvamServiceError(
                    f"TTS streaming returned HTTP {response.status_code}: {body[:200]!r}"
                )
            async for chunk in response.aiter_bytes():
                if chunk:
                    yield chunk


def get_session_row(connection, session_id: str):
    return connection.execute(
        "SELECT * FROM voice_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()


def validate_session_row(session_row, mission_id: str | None = None) -> None:
    if session_row is None:
        raise VoiceNotFoundError("session_not_found", "Voice session not found.")
    if mission_id and mission_id != session_row["mission_id"]:
        raise VoiceForbiddenError(
            "mission_mismatch",
            "Session does not belong to the provided mission.",
        )
    if not session_row["consent_at"]:
        raise VoiceForbiddenError(
            "consent_required",
            "Recording and transcription consent is required.",
        )


def assert_session_active(session_row) -> None:
    validate_session_row(session_row)
    if session_row["status"] != "open":
        raise VoiceConflictError("session_ended", "Voice session has ended.")


def assert_turn_allowed(session_row) -> None:
    assert_session_active(session_row)
    if session_row["turn_count"] >= MAX_TURNS_PER_SESSION:
        raise VoiceRateLimitError(
            "turn_limit_reached",
            "This voice session has reached its turn limit.",
        )

    created_at = datetime.fromisoformat(session_row["created_at"])
    age_seconds = (datetime.now(timezone.utc) - created_at).total_seconds()
    if age_seconds > SESSION_MAX_AGE_SECONDS:
        raise VoiceRateLimitError(
            "session_expired",
            "This voice session has expired. Start a new session.",
            status_code=410,
        )


def create_voice_session(
    *,
    mission_id: str,
    language_code: str,
    consent: bool,
    household_context: dict | None,
) -> dict:
    if not consent:
        raise VoiceForbiddenError(
            "consent_required",
            "Explicit recording and transcription consent is required before starting a voice session.",
        )
    if language_code not in ALLOWED_LANGUAGES:
        raise VoiceValidationError(
            "invalid_language",
            "language_code must be one of: hi-IN, en-IN, auto.",
        )

    context_json = None
    if household_context is not None:
        context_json = json.dumps(household_context, ensure_ascii=False)
        if len(context_json.encode("utf-8")) > MAX_HOUSEHOLD_CONTEXT_BYTES:
            raise VoiceValidationError(
                "context_too_large",
                "household_context exceeds the size limit.",
            )

    now = utc_now_iso()
    session_id = str(uuid4())

    with get_connection() as connection:
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()
        if mission is None:
            raise VoiceNotFoundError("mission_not_found", "Mission not found.")

        connection.execute(
            """
            INSERT INTO voice_sessions (
                id, mission_id, status, consent_at, language_code,
                household_context, created_at, ended_at, last_activity_at, turn_count
            )
            VALUES (?, ?, 'open', ?, ?, ?, ?, NULL, ?, 0)
            """,
            (
                session_id,
                mission_id,
                now,
                language_code,
                context_json,
                now,
                now,
            ),
        )
        connection.commit()
        row = get_session_row(connection, session_id)

    logger.info("voice_session_created session=%s mission=%s", session_id, mission_id)
    return session_to_dict(row)


def session_to_dict(session_row) -> dict:
    return {
        "id": session_row["id"],
        "mission_id": session_row["mission_id"],
        "status": session_row["status"],
        "language_code": session_row["language_code"],
        "consent_at": session_row["consent_at"],
        "created_at": session_row["created_at"],
        "ended_at": session_row["ended_at"],
        "last_activity_at": session_row["last_activity_at"],
        "turn_count": session_row["turn_count"],
        "has_household_context": bool(session_row["household_context"]),
    }


def turn_to_dict(turn_row) -> dict:
    tool_name = turn_row["tool_name"]
    tool_args = json.loads(turn_row["tool_args"]) if turn_row["tool_args"] else None
    tool_result = json.loads(turn_row["tool_result"]) if turn_row["tool_result"] else None
    risk_flags = json.loads(turn_row["risk_flags"]) if turn_row["risk_flags"] else []
    return {
        "id": turn_row["id"],
        "session_id": turn_row["session_id"],
        "mission_id": turn_row["mission_id"],
        "client_turn_id": turn_row["client_turn_id"],
        "turn_index": turn_row["turn_index"],
        "user_transcript": turn_row["user_transcript"],
        "assistant_reply": turn_row["assistant_reply"],
        "tool": (
            {
                "name": tool_name,
                "args": tool_args,
                "result": tool_result,
                "status": turn_row["tool_status"],
            }
            if tool_name
            else None
        ),
        "tool_status": turn_row["tool_status"],
        "risk_flags": risk_flags,
        "execution": turn_row["execution"],
        "status": turn_row["status"],
        "error": turn_row["error"],
        "detected_language": turn_row["detected_language"],
        "created_at": turn_row["created_at"],
    }


def get_voice_session(session_id: str, mission_id: str | None = None) -> dict:
    with get_connection() as connection:
        session_row = get_session_row(connection, session_id)
        validate_session_row(session_row, mission_id)

        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (session_row["mission_id"],),
        ).fetchone()
        if mission is None:
            raise VoiceConflictError("mission_missing", "Mission for this session no longer exists.")

        turns = connection.execute(
            """
            SELECT * FROM voice_turns
            WHERE session_id = ?
            ORDER BY turn_index ASC
            """,
            (session_id,),
        ).fetchall()

    return {
        "session": session_to_dict(session_row),
        "turns": [turn_to_dict(row) for row in turns],
    }


def list_voice_turns(session_id: str, mission_id: str | None = None) -> dict:
    with get_connection() as connection:
        session_row = get_session_row(connection, session_id)
        validate_session_row(session_row, mission_id)
        turns = connection.execute(
            """
            SELECT * FROM voice_turns
            WHERE session_id = ?
            ORDER BY turn_index ASC
            """,
            (session_id,),
        ).fetchall()
    return {
        "session_id": session_id,
        "count": len(turns),
        "turns": [turn_to_dict(row) for row in turns],
    }


def end_voice_session(session_id: str, mission_id: str | None = None) -> dict:
    now = utc_now_iso()
    with get_connection() as connection:
        session_row = get_session_row(connection, session_id)
        validate_session_row(session_row, mission_id)
        if session_row["status"] == "open":
            connection.execute(
                """
                UPDATE voice_sessions
                SET status = 'ended', ended_at = ?, last_activity_at = ?
                WHERE id = ? AND status = 'open'
                """,
                (now, now, session_id),
            )
            connection.commit()
            session_row = get_session_row(connection, session_id)
    logger.info("voice_session_ended session=%s", session_id)
    return session_to_dict(session_row)


def _load_history(connection, session_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT user_transcript, assistant_reply
        FROM voice_turns
        WHERE session_id = ? AND status = 'completed'
        ORDER BY turn_index DESC
        LIMIT ?
        """,
        (session_id, HISTORY_LIMIT),
    ).fetchall()
    return [dict(row) for row in reversed(rows)]


def _load_household_facts(connection, mission_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT fact_key, fact_value, consent_at
        FROM household_facts
        WHERE mission_id = ?
        ORDER BY created_at DESC
        LIMIT 20
        """,
        (mission_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def build_messages(
    history: list[dict],
    household_context: str | None,
    household_facts: list[dict],
    transcript: str,
    *,
    memory_block: str | None = None,
    clarity_note: str | None = None,
    detected_language: str | None = None,
) -> list[dict]:
    system = VOICE_SYSTEM_PROMPT
    context_parts = []
    if household_context:
        try:
            parsed = json.loads(household_context)
            context_parts.append(
                "Household profile snapshot (user-provided, unconfirmed):\n"
                + json.dumps(parsed, ensure_ascii=False)[:2000]
            )
        except (TypeError, ValueError):
            pass
    if household_facts:
        lines = [
            f"- {fact['fact_key']}: {fact['fact_value']}" for fact in household_facts
        ]
        context_parts.append(
            "Household facts previously confirmed by the user:\n" + "\n".join(lines)
        )
    if memory_block:
        context_parts.append(memory_block)
    if detected_language:
        context_parts.append(
            LANGUAGE_FOLLOW_NOTE.format(language=detected_language)
        )
    if clarity_note:
        context_parts.append(clarity_note)
    if context_parts:
        system += "\n\n" + "\n\n".join(context_parts)

    messages: list[dict] = [{"role": "system", "content": system}]
    for item in history:
        if item.get("user_transcript"):
            messages.append({"role": "user", "content": item["user_transcript"]})
        if item.get("assistant_reply"):
            messages.append({"role": "assistant", "content": item["assistant_reply"]})
    messages.append({"role": "user", "content": transcript})
    return messages


def build_grounding_messages(
    base_messages: list[dict],
    llm_first: dict,
    tool_name: str,
    tool_result: dict,
) -> list[dict]:
    result_json = json.dumps(tool_result, ensure_ascii=False)[:TOOL_RESULT_MAX_CHARS]
    messages = list(base_messages)
    messages.append({"role": "assistant", "content": json.dumps(llm_first, ensure_ascii=False)})
    messages.append(
        {
            "role": "user",
            "content": (
                f"Tool {tool_name} returned this result JSON:\n{result_json}\n\n"
                "Compose the final short spoken reply grounded only in this result and the "
                "conversation. Respond in the user's language with ONLY one JSON object: "
                '{"reply": "...", "tool": null}'
            ),
        }
    )
    return messages


def _execute_tool(
    connection,
    session_row,
    tool_name: str,
    args: dict,
    *,
    transcript: str | None = None,
    turn_id: str | None = None,
) -> dict:
    mission_id = session_row["mission_id"]

    if tool_name == "read_active_mission":
        row = connection.execute(
            "SELECT id, title, description, status, created_at, updated_at FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()
        if row is None:
            raise VoiceServiceError("tool_failed", "Mission not found.")
        return {"mission": dict(row)}

    if tool_name == "read_household_profile":
        snapshot = None
        if session_row["household_context"]:
            try:
                snapshot = json.loads(session_row["household_context"])
            except (TypeError, ValueError):
                snapshot = None
        facts = _load_household_facts(connection, mission_id)
        return {"snapshot": snapshot, "facts": facts}

    if tool_name == "list_evidence_records":
        rows = connection.execute(
            """
            SELECT id, original_filename, content_type, file_size, sha256,
                   verification_status, created_at
            FROM evidence_files
            WHERE mission_id = ?
            ORDER BY created_at DESC
            LIMIT 50
            """,
            (mission_id,),
        ).fetchall()
        return {"evidence": [dict(row) for row in rows], "count": len(rows)}

    if tool_name == "read_recovery_plan":
        rule_row = connection.execute(
            "SELECT plan_json FROM recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()
        ai_row = connection.execute(
            "SELECT plan_json FROM ai_recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()
        autonomous_row = connection.execute(
            "SELECT plan_json FROM autonomous_recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()
        result = {"rule_plan": None, "ai_plan": None, "autonomous_plan": None}
        if rule_row:
            try:
                result["rule_plan"] = json.loads(rule_row["plan_json"])
            except (TypeError, ValueError):
                result["rule_plan"] = None
        if ai_row:
            try:
                result["ai_plan"] = json.loads(ai_row["plan_json"])
            except (TypeError, ValueError):
                result["ai_plan"] = None
        if autonomous_row:
            try:
                result["autonomous_plan"] = json.loads(autonomous_row["plan_json"])
            except (TypeError, ValueError):
                result["autonomous_plan"] = None
        if (
            result["rule_plan"] is None
            and result["ai_plan"] is None
            and result["autonomous_plan"] is None
        ):
            raise VoiceServiceError("tool_failed", "No recovery plan exists for this mission.")
        return result

    if tool_name == "record_conversation_memory":
        parsed = RecordMemoryArgs.model_validate(args)
        outcome = memory.record_llm_memory(
            connection,
            mission_id,
            parsed.model_dump(),
            transcript or "",
            turn_id,
        )
        if outcome["recorded_facts"] or outcome["answered_topics"]:
            orchestrator.note_event(
                connection,
                mission_id,
                "household_information_updated",
                "voice_operator",
                {
                    "turn_id": turn_id,
                    "fact_keys": [
                        fact.get("key") for fact in parsed.model_dump()["facts"]
                    ],
                    "recorded_count": len(outcome["recorded_facts"]),
                    "answered_topics": outcome["answered_topics"],
                },
                dedupe_key=turn_id or None,
            )
        return {
            "recorded_facts": outcome["recorded_facts"],
            "answered_topics": outcome["answered_topics"],
            "note": "Facts stored with provenance labels; none are verified evidence.",
        }

    if tool_name == "create_recovery_task":
        parsed = CreateTaskArgs.model_validate(args)
        normalized_title = " ".join(parsed.title.strip().lower().split())

        # Duplicate prevention: an identical open task is reused, not re-created.
        existing_rows = connection.execute(
            """
            SELECT id, title, status, approval_required, depends_on, source
            FROM recovery_tasks
            WHERE mission_id = ?
            """,
            (mission_id,),
        ).fetchall()
        for row in existing_rows:
            row_title = " ".join((row["title"] or "").strip().lower().split())
            if row_title == normalized_title and row["status"] in ("pending", "in_progress"):
                return {
                    "task_id": row["id"],
                    "title": row["title"],
                    "status": row["status"],
                    "source": row["source"],
                    "approval_required": bool(row["approval_required"]),
                    "depends_on": json.loads(row["depends_on"] or "[]")
                    if row["depends_on"]
                    else [],
                    "duplicate": True,
                    "execution": EXECUTION_NOT_EXECUTED,
                    "message": "An identical open recovery task already exists.",
                }

        task_id = str(uuid4())
        now = utc_now_iso()
        existing_count = connection.execute(
            "SELECT COUNT(*) FROM recovery_tasks WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()[0]
        connection.execute(
            """
            INSERT INTO recovery_tasks (
                id, mission_id, title, detail, source, status, created_at,
                approval_required, depends_on, order_index, updated_at
            )
            VALUES (?, ?, ?, ?, 'voice_operator', 'pending', ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                mission_id,
                parsed.title,
                parsed.detail,
                now,
                1 if parsed.approval_required else 0,
                json.dumps(parsed.depends_on, ensure_ascii=False),
                existing_count + 1,
                now,
            ),
        )
        orchestrator.note_event(
            connection,
            mission_id,
            "task_created",
            "voice_operator",
            {
                "task_id": task_id,
                "title": parsed.title,
                "approval_required": parsed.approval_required,
            },
            dedupe_key=task_id,
        )
        return {
            "task_id": task_id,
            "title": parsed.title,
            "status": "pending",
            "source": "voice_operator",
            "approval_required": parsed.approval_required,
            "depends_on": parsed.depends_on,
            "duplicate": False,
            "execution": EXECUTION_NOT_EXECUTED,
        }

    if tool_name == "prepare_approval_request":
        parsed = PrepareApprovalArgs.model_validate(args)
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()
        if mission is None:
            raise VoiceServiceError("tool_failed", "Mission not found.")
        ai_plan = connection.execute(
            "SELECT id FROM ai_recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()
        if ai_plan is None:
            raise VoiceServiceError(
                "tool_failed",
                "Generate an AI recovery plan before requesting approval.",
            )

        task_id = None
        if parsed.task_id:
            task = connection.execute(
                "SELECT id FROM recovery_tasks WHERE id = ? AND mission_id = ?",
                (parsed.task_id, mission_id),
            ).fetchone()
            if task is None:
                raise VoiceServiceError(
                    "tool_failed",
                    "Linked recovery task does not exist for this mission.",
                )
            task_id = task["id"]

        normalized_action = parsed.action.strip().lower()
        pending = connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE mission_id = ? AND status = 'pending'
            ORDER BY requested_at DESC
            """,
            (mission_id,),
        ).fetchall()
        for row in pending:
            if (row["action"] or "").strip().lower() == normalized_action:
                orchestrator.note_event(
                    connection,
                    mission_id,
                    "approval_requested",
                    "voice_operator",
                    {
                        "approval_id": row["id"],
                        "action": row["action"],
                        "task_id": row["task_id"],
                        "duplicate": True,
                    },
                    dedupe_key=row["id"],
                )
                return {
                    "approval_id": row["id"],
                    "status": "pending",
                    "duplicate": True,
                    "task_id": row["task_id"],
                    "execution": EXECUTION_NOT_EXECUTED,
                    "message": (
                        "An identical approval request is already pending. "
                        "No new request was created and nothing was executed."
                    ),
                }

        approval_id = str(uuid4())
        now = utc_now_iso()
        connection.execute(
            """
            INSERT INTO approval_requests
            (id, mission_id, action, details, status, requested_at, task_id, source)
            VALUES (?, ?, ?, ?, 'pending', ?, ?, 'voice')
            """,
            (approval_id, mission_id, parsed.action, parsed.details, now, task_id),
        )
        connection.execute(
            """
            UPDATE missions SET status = 'awaiting_approval', updated_at = ?
            WHERE id = ?
            """,
            (now, mission_id),
        )
        orchestrator.note_event(
            connection,
            mission_id,
            "approval_requested",
            "voice_operator",
            {"approval_id": approval_id, "action": parsed.action, "task_id": task_id},
            dedupe_key=approval_id,
        )
        return {
            "approval_id": approval_id,
            "status": "pending",
            "duplicate": False,
            "task_id": task_id,
            "execution": EXECUTION_NOT_EXECUTED,
            "message": "Approval requested. No external action has been executed.",
        }

    if tool_name == "read_recovery_status":
        return orchestrator.recovery_status(connection, mission_id)

    if tool_name == "recommend_next_action":
        decision = orchestrator.decide_next_action(connection, mission_id)
        return {
            "current_stage": decision["current_stage"],
            "emergency_mode": decision["emergency_mode"],
            "recommended_action": decision["recommended_action"],
            "reason": decision["reason"],
            "confidence": decision["confidence"],
            "requires_human_approval": decision["requires_human_approval"],
            "missing_information": decision["missing_information"][:6],
            "supporting_facts": decision["supporting_facts"][:5],
            "evidence_references": decision["evidence_references"][:5],
            "blocked_task_count": len(decision["blocked_tasks"]),
            "pending_approval_count": len(decision["pending_approvals"]),
            "notice": decision["notice"],
        }

    if tool_name == "list_pending_tasks":
        ctx = orchestrator.load_mission_context(connection, mission_id)
        emergency, _safety = orchestrator.detect_emergency(ctx["facts"])
        ranked = orchestrator.prioritize_tasks(
            ctx["tasks"], emergency_mode=emergency
        )
        pending = [item for item in ranked if item["task"]["status"] == "pending"]
        return {
            "emergency_mode": emergency,
            "count": len(pending),
            "tasks": [
                {
                    "id": item["task"]["id"],
                    "title": item["task"]["title"],
                    "status": item["task"]["status"],
                    "category": item["category"],
                    "score": item["score"],
                    "blocked": item["blocked"],
                    "approval_required": item["task"]["approval_required"],
                }
                for item in pending[:10]
            ],
            "notice": "Tasks are suggestions until acted on; approvals still apply.",
        }

    if tool_name == "explain_missing_evidence":
        ctx = orchestrator.load_mission_context(connection, mission_id)
        gaps = orchestrator.derive_evidence_gaps(
            connection, mission_id, ctx["facts"]
        )
        return {
            "required_count": len(gaps["required"]),
            "available_count": len(gaps["available"]),
            "missing_count": len(gaps["missing"]),
            "missing": [
                {
                    "name": item.get("name"),
                    "status": item.get("status"),
                    "evidence_status": item.get("evidence_status"),
                }
                for item in gaps["missing"][:15]
            ],
            "note": "Missing means not present in this mission's Evidence Vault.",
        }

    raise VoiceServiceError("unknown_tool", f"Tool not allowed: {tool_name}")


async def process_turn(session_row, transcript: str, client_turn_id: str) -> dict:
    session_id = session_row["id"]
    mission_id = session_row["mission_id"]

    assert_turn_allowed(session_row)

    clean_transcript = transcript.strip()
    if not clean_transcript:
        raise VoiceValidationError("empty_transcript", "Transcript is empty.")
    if len(clean_transcript) > MAX_TRANSCRIPT_CHARS:
        raise VoiceValidationError(
            "transcript_too_long",
            f"Transcript exceeds {MAX_TRANSCRIPT_CHARS} characters.",
        )

    secret_flags = scan_sensitive(clean_transcript)
    stored_transcript, redact_flags = redact_text(clean_transcript)

    detected_language = memory.detect_language(stored_transcript)
    clarity = memory.assess_transcript_clarity(stored_transcript)
    transcript_uncertain = clarity["clarity"] == memory.CLARITY_UNCERTAIN

    now = utc_now_iso()
    turn_id = str(uuid4())

    with get_connection() as connection:
        existing = connection.execute(
            "SELECT * FROM voice_turns WHERE session_id = ? AND client_turn_id = ?",
            (session_id, client_turn_id),
        ).fetchone()
        if existing is not None:
            if existing["status"] != "failed":
                return {"duplicate": True, "turn": turn_to_dict(existing)}
            connection.execute(
                "DELETE FROM voice_turns WHERE id = ?",
                (existing["id"],),
            )
            connection.execute(
                """
                UPDATE voice_sessions
                SET turn_count = MAX(turn_count - 1, 0)
                WHERE id = ?
                """,
                (session_id,),
            )
            connection.commit()

        current = get_session_row(connection, session_id)
        if current is None or current["status"] != "open":
            raise VoiceConflictError("session_ended", "Voice session has ended.")
        if current["turn_count"] >= MAX_TURNS_PER_SESSION:
            raise VoiceRateLimitError(
                "turn_limit_reached",
                "This voice session has reached its turn limit.",
            )

        turn_index = current["turn_count"] + 1
        connection.execute(
            """
            INSERT INTO voice_turns (
                id, session_id, mission_id, client_turn_id, turn_index,
                user_transcript, assistant_reply, tool_name, tool_args, tool_result,
                tool_status, risk_flags, execution, status, error, created_at,
                detected_language
            )
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, 'none', NULL, ?, 'pending', NULL, ?, ?)
            """,
            (
                turn_id,
                session_id,
                mission_id,
                client_turn_id,
                turn_index,
                stored_transcript,
                EXECUTION_NOT_EXECUTED,
                now,
                detected_language,
            ),
        )
        connection.execute(
            """
            UPDATE voice_sessions
            SET turn_count = turn_count + 1, last_activity_at = ?
            WHERE id = ?
            """,
            (now, session_id),
        )
        connection.commit()

        history = _load_history(connection, session_id)
        household_context = current["household_context"]
        household_facts = _load_household_facts(connection, mission_id)
        memory_block = memory.build_memory_block(connection, mission_id)

    flags: list[str] = list(dict.fromkeys(redact_flags))
    if transcript_uncertain:
        flags.append("stt_uncertain")

    clarity_note = (
        UNCERTAIN_TRANSCRIPT_NOTE.format(transcript=stored_transcript[:200])
        if transcript_uncertain
        else None
    )

    if secret_flags:
        flags.append("sensitive_data_shared")
        final_reply = SENSITIVE_DATA_REPLY
        tool_name = None
        tool_args = None
        tool_result = None
        tool_status = "none"
        staged_facts = None
    else:
        messages = build_messages(
            history,
            household_context,
            household_facts,
            stored_transcript,
            memory_block=memory_block,
            clarity_note=clarity_note,
            detected_language=detected_language,
        )
        try:
            llm_first = await run_voice_llm(messages)
        except (SarvamConfigurationError, SarvamServiceError) as exc:
            _mark_turn_failed(turn_id, "llm_error")
            logger.warning(
                "voice_turn_llm_failed turn=%s code=llm_error type=%s",
                turn_id,
                type(exc).__name__,
            )
            raise VoiceTurnError("llm_error", str(exc)[:300])

        final_reply = llm_first["reply"]
        tool_request = llm_first.get("tool")
        tool_name = None
        tool_args = None
        tool_result = None
        tool_status = "none"
        staged_facts = None

        if tool_request is not None:
            candidate_name = tool_request.get("name")
            candidate_args = tool_request.get("args") or {}

            if candidate_name not in ALLOWED_TOOL_NAMES:
                tool_name = candidate_name if isinstance(candidate_name, str) else "unknown"
                tool_status = "failed"
                tool_result = {"error": "unknown_tool", "name": tool_name}
                flags.append("unknown_tool")
                final_reply = TOOL_FAILURE_REPLY
            elif candidate_name == "collect_household_information":
                tool_name = candidate_name
                tool_args = candidate_args
                try:
                    parsed = CollectHouseholdArgs.model_validate(candidate_args)
                    staged_facts = [fact.model_dump() for fact in parsed.facts]
                    tool_status = "requires_confirmation"
                    tool_result = {
                        "staged_facts": staged_facts,
                        "requires_confirmation": True,
                        "note": "Stored only after explicit user confirmation.",
                    }
                    messages2 = build_grounding_messages(
                        messages, llm_first, candidate_name, tool_result
                    )
                    try:
                        llm_second = await run_voice_llm(messages2)
                        final_reply = llm_second["reply"]
                    except (SarvamConfigurationError, SarvamServiceError):
                        flags.append("llm_fallback")
                except ValidationError:
                    tool_status = "failed"
                    tool_result = {"error": "invalid_tool_args"}
                    flags.append("invalid_tool_args")
                    final_reply = TOOL_FAILURE_REPLY
            else:
                tool_name = candidate_name
                tool_args = candidate_args
                try:
                    with get_connection() as connection:
                        tool_result = _execute_tool(
                            connection,
                            {"mission_id": mission_id, "household_context": household_context},
                            candidate_name,
                            candidate_args,
                            transcript=stored_transcript,
                            turn_id=turn_id,
                        )
                        connection.commit()
                    tool_status = "executed"
                    messages2 = build_grounding_messages(
                        messages, llm_first, candidate_name, tool_result
                    )
                    try:
                        llm_second = await run_voice_llm(messages2)
                        final_reply = llm_second["reply"]
                    except (SarvamConfigurationError, SarvamServiceError):
                        flags.append("llm_fallback")
                except ValidationError:
                    tool_status = "failed"
                    tool_result = {"error": "invalid_tool_args"}
                    flags.append("invalid_tool_args")
                    final_reply = TOOL_FAILURE_REPLY
                except VoiceServiceError as exc:
                    tool_status = "failed"
                    tool_result = {"error": exc.code, "message": exc.message}
                    flags.append("tool_failed")
                    final_reply = TOOL_FAILURE_REPLY

        # End-of-turn guard: after the tool flow and before any language
        # work, a still-empty reply must become something honest the user
        # can hear instead of a silent turn or a fabricated answer.
        if not (final_reply or "").strip():
            flags.append("empty_reply_fallback")
            if tool_name is not None:
                final_reply = TOOL_FAILURE_REPLY
            else:
                final_reply = _empty_reply_fallback(detected_language)

        # Validate the reply's language against the turn's detected language
        # (not just the system prompt) and retry once in the right language.
        # Fixed safety replies are exempt: they are never rewritten.
        expected_language = detected_language
        if (
            final_reply not in CANNED_REPLIES
            and expected_language
            in (
                memory.LANGUAGE_HI,
                memory.LANGUAGE_EN,
                memory.LANGUAGE_HINGLISH,
            )
            and not memory.language_matches(
                memory.detect_language(final_reply), expected_language
            )
        ):
            retry_messages = messages + [
                {"role": "assistant", "content": final_reply},
                {
                    "role": "user",
                    "content": LANGUAGE_RETRY_NOTE.format(
                        language=memory.language_label(expected_language)
                    ),
                },
            ]
            try:
                llm_retry = await run_voice_llm(retry_messages)
                retry_reply = str(llm_retry.get("reply") or "").strip()
            except (SarvamConfigurationError, SarvamServiceError):
                retry_reply = ""
                flags.append("language_retry_failed")
            if retry_reply:
                final_reply = retry_reply
                flags.append("language_retry")
            if not memory.language_matches(
                memory.detect_language(final_reply), expected_language
            ):
                flags.append("language_mismatch")

        final_reply, reply_flags = sanitize_reply(final_reply)
        flags.extend(reply_flags)
        flags = list(dict.fromkeys(flags))

    memory_notes: dict = {"answered_topics": [], "recorded_facts": [], "questions_asked": []}
    if not secret_flags:
        # Conversation memory is recorded after the reply is final so the
        # duplicate-question guard sees the complete answered-topic set.
        with get_connection() as connection:
            answered = memory.mark_topics_answered(
                connection,
                mission_id,
                stored_transcript,
                turn_id,
            )
            for fact in memory.extract_user_facts(stored_transcript):
                recorded = memory.record_fact(
                    connection,
                    mission_id,
                    fact["key"],
                    fact["value"],
                    provenance=memory.PROVENANCE_USER_STATED,
                    source="user",
                    source_ref=turn_id,
                )
                memory_notes["recorded_facts"].append(
                    {
                        "key": recorded.get("fact_key", fact["key"]),
                        "value": recorded.get("fact_value", fact["value"]),
                        "provenance": recorded.get(
                            "provenance", memory.PROVENANCE_USER_STATED
                        ),
                    }
                )

            answered_set = memory.answered_topics(connection, mission_id)
            reply_language = memory.detect_language(final_reply)
            duplicate_fallback = (
                DUPLICATE_FALLBACK_EN
                if reply_language == memory.LANGUAGE_EN
                else None
            )
            filtered_reply, prevented, removed = memory.filter_duplicate_questions(
                final_reply,
                answered_set,
                fallback=duplicate_fallback,
                answer_summaries=memory.answered_summaries(connection, mission_id),
            )
            if prevented:
                final_reply = filtered_reply
                flags.append("duplicate_question_prevented")
                logger.info(
                    "voice_duplicate_question_blocked turn=%s removed=%s",
                    turn_id,
                    len(removed),
                )

            questions_asked = memory.record_questions_asked(
                connection, mission_id, final_reply, turn_id
            )

            if memory_notes["recorded_facts"] or answered:
                orchestrator.note_event(
                    connection,
                    mission_id,
                    "household_information_updated",
                    "voice_operator",
                    {
                        "turn_id": turn_id,
                        "recorded_count": len(memory_notes["recorded_facts"]),
                        "fact_keys": [
                            fact["key"] for fact in memory_notes["recorded_facts"]
                        ],
                        "answered_topics": answered,
                    },
                    dedupe_key=turn_id or None,
                )
            connection.commit()

        memory_notes["answered_topics"] = answered
        memory_notes["questions_asked"] = questions_asked
        flags = list(dict.fromkeys(flags))

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE voice_turns
            SET assistant_reply = ?, tool_name = ?, tool_args = ?, tool_result = ?,
                tool_status = ?, risk_flags = ?, status = 'completed'
            WHERE id = ?
            """,
            (
                final_reply,
                tool_name,
                json.dumps(tool_args, ensure_ascii=False) if tool_args is not None else None,
                json.dumps(tool_result, ensure_ascii=False) if tool_result is not None else None,
                tool_status,
                json.dumps(flags, ensure_ascii=False),
                turn_id,
            ),
        )
        connection.execute(
            "UPDATE voice_sessions SET last_activity_at = ? WHERE id = ?",
            (utc_now_iso(), session_id),
        )
        connection.commit()
        turn_row = connection.execute(
            "SELECT * FROM voice_turns WHERE id = ?",
            (turn_id,),
        ).fetchone()

    logger.info(
        "voice_turn_completed turn=%s session=%s tool=%s flags=%s",
        turn_id,
        session_id,
        tool_name or "none",
        ",".join(flags) or "none",
    )

    return {
        "duplicate": False,
        "turn": turn_to_dict(turn_row),
        "staged_facts": staged_facts,
        "memory": memory_notes,
    }


def _mark_turn_failed(turn_id: str, error_code: str) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE voice_turns
            SET status = 'failed', error = ?
            WHERE id = ?
            """,
            (error_code, turn_id),
        )
        connection.commit()


def mark_turn_tts_error(turn_id: str) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE voice_turns SET error = ? WHERE id = ?",
            ("tts_error", turn_id),
        )
        connection.commit()


def confirm_household_tool(
    session_row,
    turn_id: str,
    confirm: bool,
) -> dict:
    session_id = session_row["id"]
    mission_id = session_row["mission_id"]
    now = utc_now_iso()

    with get_connection() as connection:
        turn_row = connection.execute(
            "SELECT * FROM voice_turns WHERE id = ? AND session_id = ?",
            (turn_id, session_id),
        ).fetchone()
        if turn_row is None:
            raise VoiceNotFoundError("turn_not_found", "Voice turn not found.")
        if turn_row["tool_name"] != "collect_household_information":
            raise VoiceConflictError(
                "no_staged_tool",
                "This turn has no staged household information to confirm.",
            )
        if turn_row["tool_status"] != "requires_confirmation":
            raise VoiceConflictError(
                "already_resolved",
                "This staged household information was already resolved.",
            )

        if not confirm:
            connection.execute(
                """
                UPDATE voice_turns
                SET tool_status = 'rejected', tool_result = ?
                WHERE id = ?
                """,
                (
                    json.dumps(
                        {
                            "staged_facts": json.loads(turn_row["tool_result"] or "{}").get(
                                "staged_facts", []
                            ),
                            "rejected": True,
                        },
                        ensure_ascii=False,
                    ),
                    turn_id,
                ),
            )
            connection.commit()
            updated = connection.execute(
                "SELECT * FROM voice_turns WHERE id = ?",
                (turn_id,),
            ).fetchone()
            logger.info("voice_tool_rejected turn=%s", turn_id)
            return turn_to_dict(updated)

        staged = json.loads(turn_row["tool_result"] or "{}").get("staged_facts", [])
        for fact in staged:
            try:
                parsed = CollectFact.model_validate(fact)
            except ValidationError:
                continue
            connection.execute(
                """
                INSERT INTO household_facts (
                    id, mission_id, session_id, turn_id, fact_key, fact_value,
                    consent_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    mission_id,
                    session_id,
                    turn_id,
                    parsed.key,
                    parsed.value,
                    now,
                    now,
                ),
            )

        connection.execute(
            """
            UPDATE voice_turns
            SET tool_status = 'confirmed', tool_result = ?
            WHERE id = ?
            """,
            (
                json.dumps(
                    {
                        "staged_facts": staged,
                        "confirmed": True,
                        "stored_count": len(staged),
                        "consent_at": now,
                    },
                    ensure_ascii=False,
                ),
                turn_id,
            ),
        )
        connection.execute(
            "UPDATE voice_sessions SET last_activity_at = ? WHERE id = ?",
            (now, session_id),
        )
        connection.commit()
        updated = connection.execute(
            "SELECT * FROM voice_turns WHERE id = ?",
            (turn_id,),
        ).fetchone()

    logger.info("voice_tool_confirmed turn=%s stored=%s", turn_id, len(staged))
    return turn_to_dict(updated)


def encode_audio_chunk(chunk: bytes) -> str:
    return base64.b64encode(chunk).decode("ascii")


async def stream_turn_audio(text: str, language_code: str) -> AsyncIterator[bytes]:
    generator = synthesize_stream(text, language_code)
    try:
        async for chunk in generator:
            yield chunk
    finally:
        await generator.aclose()


__all__ = [
    "ALLOWED_LANGUAGES",
    "ALLOWED_TOOL_NAMES",
    "EXECUTION_NOT_EXECUTED",
    "MAX_TRANSCRIPT_CHARS",
    "SAFE_FALLBACK_REPLY",
    "SENSITIVE_DATA_REPLY",
    "TOOL_FAILURE_REPLY",
    "VoiceConflictError",
    "VoiceForbiddenError",
    "VoiceLLMMalformedError",
    "VoiceNotFoundError",
    "VoiceRateLimitError",
    "VoiceServiceError",
    "VoiceTurnError",
    "VoiceValidationError",
    "assert_session_active",
    "assert_turn_allowed",
    "confirm_household_tool",
    "create_voice_session",
    "end_voice_session",
    "encode_audio_chunk",
    "get_session_row",
    "get_voice_session",
    "list_voice_turns",
    "map_upstream_event",
    "open_stt_upstream",
    "process_turn",
    "run_voice_llm",
    "sanitize_reply",
    "scan_sensitive",
    "session_to_dict",
    "stream_turn_audio",
    "synthesize_stream",
    "turn_to_dict",
    "utc_now_iso",
    "validate_session_row",
]
