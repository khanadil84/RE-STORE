import asyncio
import base64
import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.app.core.database import get_connection
from backend.app.services import voice_service
from backend.app.services.sarvam_client import (
    SarvamConfigurationError,
    SarvamServiceError,
)
from backend.app.services.voice_service import (
    MAX_TRANSCRIPT_CHARS,
    VoiceConflictError,
    VoiceForbiddenError,
    VoiceNotFoundError,
    VoiceServiceError,
    VoiceTurnError,
    assert_session_active,
    assert_turn_allowed,
    confirm_household_tool,
    create_voice_session,
    encode_audio_chunk,
    end_voice_session,
    get_session_row,
    get_voice_session,
    list_voice_turns,
    map_upstream_event,
    open_stt_upstream,
    pick_tts_language,
    process_turn,
    stream_turn_audio,
    validate_session_row,
)

logger = logging.getLogger("restore.voice.api")

router = APIRouter()


def _http_error(exc: VoiceServiceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


class VoiceSessionCreate(BaseModel):
    mission_id: str = Field(min_length=1, max_length=64)
    language_code: str = Field(default="hi-IN", max_length=10)
    consent: bool = False
    household_context: dict | None = None


class VoiceTurnCreate(BaseModel):
    transcript: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)
    client_turn_id: str = Field(min_length=8, max_length=64)


class VoiceTurnConfirm(BaseModel):
    confirm: bool


def _ndjson(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


@router.post("/api/voice/sessions", status_code=201)
def create_session(payload: VoiceSessionCreate):
    try:
        session = create_voice_session(
            mission_id=payload.mission_id,
            language_code=payload.language_code,
            consent=payload.consent,
            household_context=payload.household_context,
        )
    except VoiceServiceError as exc:
        raise _http_error(exc)
    return {
        "success": True,
        "session": session,
        "consent": {
            "granted": True,
            "recorded_at": session["consent_at"],
            "notice": (
                "Microphone audio is processed in real time and is not stored. "
                "Transcripts are stored for this session only."
            ),
        },
    }


@router.get("/api/voice/sessions/{session_id}")
def read_session(session_id: str, mission_id: str | None = None):
    try:
        return {"success": True, **get_voice_session(session_id, mission_id)}
    except VoiceServiceError as exc:
        raise _http_error(exc)


@router.get("/api/voice/sessions/{session_id}/turns")
def read_session_turns(session_id: str, mission_id: str | None = None):
    try:
        return {"success": True, **list_voice_turns(session_id, mission_id)}
    except VoiceServiceError as exc:
        raise _http_error(exc)


@router.post("/api/voice/sessions/{session_id}/end")
def end_session(session_id: str, mission_id: str | None = None):
    try:
        session = end_voice_session(session_id, mission_id)
    except VoiceServiceError as exc:
        raise _http_error(exc)
    return {
        "success": True,
        "session": session,
        "message": "Voice session ended. Microphone capture must stop on the client.",
    }


@router.post("/api/voice/sessions/{session_id}/turns/{turn_id}/confirm")
def confirm_turn_tool(session_id: str, turn_id: str, payload: VoiceTurnConfirm):
    try:
        with get_connection() as connection:
            session_row = get_session_row(connection, session_id)
        validate_session_row(session_row)
        turn = confirm_household_tool(session_row, turn_id, payload.confirm)
    except VoiceServiceError as exc:
        raise _http_error(exc)
    return {
        "success": True,
        "turn": turn,
        "execution": voice_service.EXECUTION_NOT_EXECUTED,
        "message": (
            "Household facts stored with recorded consent."
            if payload.confirm
            else "Staged household information discarded."
        ),
    }


async def _turn_event_stream(
    session_row,
    transcript: str,
    client_turn_id: str,
) -> AsyncIterator[str]:
    try:
        outcome = await process_turn(session_row, transcript, client_turn_id)
    except VoiceTurnError as exc:
        yield _ndjson({"type": "error", "code": exc.code, "message": exc.message})
        yield _ndjson({"type": "done", "status": "error"})
        return
    except VoiceServiceError as exc:
        yield _ndjson({"type": "error", "code": exc.code, "message": exc.message})
        yield _ndjson({"type": "done", "status": "error"})
        return

    turn = outcome["turn"]
    tool = turn.get("tool")
    yield _ndjson(
        {
            "type": "meta",
            "duplicate": outcome["duplicate"],
            "turn_id": turn["id"],
            "turn_index": turn["turn_index"],
            "client_turn_id": turn["client_turn_id"],
            "user_transcript": turn["user_transcript"],
            "assistant_text": turn["assistant_reply"],
            "tool": (
                {
                    "name": tool["name"],
                    "status": tool["status"],
                    "result": tool["result"],
                }
                if tool
                else None
            ),
            "staged_facts": outcome.get("staged_facts"),
            "risk_flags": turn["risk_flags"],
            "execution": turn["execution"],
            "detected_language": turn.get("detected_language"),
            "memory": outcome.get("memory"),
        }
    )

    if not turn.get("assistant_reply"):
        yield _ndjson({"type": "done", "status": "completed", "turn_id": turn["id"]})
        return

    try:
        async for chunk in stream_turn_audio(
            turn["assistant_reply"],
            pick_tts_language(
                turn["assistant_reply"], session_row["language_code"]
            ),
        ):
            yield _ndjson({"type": "audio", "data": encode_audio_chunk(chunk)})
    except (SarvamConfigurationError, SarvamServiceError) as exc:
        voice_service.mark_turn_tts_error(turn["id"])
        logger.warning("voice_tts_failed turn=%s", turn["id"])
        yield _ndjson(
            {
                "type": "error",
                "code": "tts_error",
                "message": str(exc)[:300],
            }
        )
        yield _ndjson({"type": "done", "status": "error", "turn_id": turn["id"]})
        return
    except Exception:
        voice_service.mark_turn_tts_error(turn["id"])
        logger.exception("voice_tts_unexpected_failure turn=%s", turn["id"])
        yield _ndjson(
            {
                "type": "error",
                "code": "tts_error",
                "message": "Speech synthesis stream failed unexpectedly.",
            }
        )
        yield _ndjson({"type": "done", "status": "error", "turn_id": turn["id"]})
        return

    yield _ndjson({"type": "done", "status": "completed", "turn_id": turn["id"]})


@router.post("/api/voice/sessions/{session_id}/turns")
async def create_turn(session_id: str, payload: VoiceTurnCreate):
    try:
        with get_connection() as connection:
            session_row = get_session_row(connection, session_id)
        assert_turn_allowed(session_row)
    except VoiceServiceError as exc:
        raise _http_error(exc)

    return StreamingResponse(
        _turn_event_stream(session_row, payload.transcript, payload.client_turn_id),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )


STT_CLOSE_CODES = {
    "session_not_found": 4404,
    "mission_mismatch": 4403,
    "consent_required": 4403,
    "session_ended": 4409,
}


async def _safe_ws_close(websocket: WebSocket, code: int) -> None:
    try:
        await websocket.close(code=code)
    except RuntimeError:
        pass


# Realtime STT window handling: Saaras sessions have a maximum duration, so a
# long conversation rolls into a fresh upstream window instead of dropping the
# client, and a dropped upstream is retried with backoff.
STT_MAX_WINDOWS = 20
STT_UPSTREAM_RECONNECT_ATTEMPTS = 3
STT_WINDOW_DRAIN_TIMEOUT = 8.0
STT_UPSTREAM_BACKOFF_SECONDS = 0.75
STT_HEALTHY_WINDOW_SECONDS = 5.0


async def _send_client(websocket: WebSocket, payload: dict) -> bool:
    try:
        await websocket.send_text(json.dumps(payload, ensure_ascii=False))
        return True
    except (WebSocketDisconnect, RuntimeError):
        return False


async def _pump_window_downlink(
    websocket: WebSocket,
    upstream,
    session_id: str,
    state: dict,
) -> None:
    try:
        async for raw in upstream:
            if not isinstance(raw, str):
                continue
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            mapped = map_upstream_event(event)
            if mapped is not None:
                state["healthy"] = True
                if not await _send_client(websocket, mapped):
                    return
            if event.get("event") == "session.end":
                return
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning("voice_stt_upstream_closed session=%s", session_id)


async def _relay_stt(websocket: WebSocket, session_id: str, language_code: str) -> None:
    loop = asyncio.get_running_loop()

    holder: dict = {"upstream": None}
    relay_state = {"graceful": False, "client_gone": False, "healthy": False}

    async def uplink() -> None:
        while True:
            try:
                message = await websocket.receive()
            except WebSocketDisconnect:
                relay_state["client_gone"] = True
                return
            except RuntimeError:
                relay_state["client_gone"] = True
                return

            if message.get("bytes") is not None:
                data = message["bytes"]
                if len(data) > voice_service.MAX_AUDIO_FRAME_BYTES:
                    if not await _send_client(
                        websocket,
                        {
                            "type": "error",
                            "code": "frame_too_large",
                            "message": "Audio frame exceeds the size limit.",
                        },
                    ):
                        return
                    continue
                if len(data) % 2 == 1:
                    data = data[:-1]
                if not data:
                    continue
                upstream = holder["upstream"]
                if upstream is None:
                    # Window rollover in progress: drop the frame rather than
                    # block the microphone pipeline.
                    continue
                try:
                    await upstream.send(
                        json.dumps(
                            {
                                "event": "audio_input",
                                "audio": base64.b64encode(data).decode("ascii"),
                            }
                        )
                    )
                except Exception:
                    continue
            elif message.get("text") is not None:
                try:
                    control = json.loads(message["text"])
                except ValueError:
                    continue
                control_type = control.get("type")
                upstream = holder["upstream"]
                try:
                    if control_type == "stop":
                        if upstream is not None:
                            try:
                                await upstream.send(json.dumps({"event": "end"}))
                            except Exception:
                                pass
                        relay_state["graceful"] = True
                        return
                    if control_type == "ping":
                        if upstream is not None:
                            try:
                                await upstream.send(json.dumps({"event": "ping"}))
                            except Exception:
                                pass
                        await _send_client(websocket, {"type": "pong"})
                except (WebSocketDisconnect, RuntimeError):
                    return
                except Exception:
                    return

    uplink_task = asyncio.create_task(uplink())
    window_index = 0
    upstream_attempts = 0

    try:
        while not relay_state["client_gone"]:
            window_started = loop.time()
            relay_state["healthy"] = False
            next_action = "break"

            try:
                async with open_stt_upstream(language_code) as upstream:
                    holder["upstream"] = upstream
                    downlink_task = asyncio.create_task(
                        _pump_window_downlink(websocket, upstream, session_id, relay_state)
                    )
                    deadline = window_started + voice_service.STT_MAX_DURATION_SECONDS

                    try:
                        while True:
                            remaining = max(0.05, deadline - loop.time())
                            done, _pending = await asyncio.wait(
                                {downlink_task, uplink_task},
                                return_when=asyncio.FIRST_COMPLETED,
                                timeout=remaining,
                            )

                            if not done:
                                # Realtime duration limit reached: close the
                                # upstream cleanly and roll into a new window.
                                try:
                                    await upstream.send(json.dumps({"event": "end"}))
                                except Exception:
                                    pass
                                try:
                                    await asyncio.wait_for(
                                        asyncio.shield(downlink_task),
                                        timeout=STT_WINDOW_DRAIN_TIMEOUT,
                                    )
                                except (asyncio.TimeoutError, asyncio.CancelledError):
                                    downlink_task.cancel()
                                    await asyncio.gather(
                                        downlink_task, return_exceptions=True
                                    )

                                window_index += 1
                                if window_index >= STT_MAX_WINDOWS:
                                    await _send_client(
                                        websocket,
                                        {
                                            "type": "error",
                                            "code": "duration_exceeded",
                                            "message": (
                                                "Realtime transcription duration limit reached."
                                            ),
                                        },
                                    )
                                    next_action = "break"
                                else:
                                    await _send_client(
                                        websocket,
                                        {
                                            "type": "stt_window_reset",
                                            "reason": "duration_limit",
                                            "window": window_index,
                                            "message": (
                                                "Transcription window refreshed. "
                                                "Session context is preserved."
                                            ),
                                        },
                                    )
                                    next_action = "window"
                                break

                            if uplink_task in done:
                                if relay_state["graceful"]:
                                    try:
                                        await asyncio.wait_for(
                                            asyncio.shield(downlink_task),
                                            timeout=STT_WINDOW_DRAIN_TIMEOUT,
                                        )
                                    except (asyncio.TimeoutError, asyncio.CancelledError):
                                        downlink_task.cancel()
                                        await asyncio.gather(
                                            downlink_task, return_exceptions=True
                                        )
                                next_action = "break"
                                break

                            # Downlink finished: upstream ended on its own.
                            if relay_state["graceful"]:
                                next_action = "break"
                            elif upstream_attempts < STT_UPSTREAM_RECONNECT_ATTEMPTS:
                                upstream_attempts += 1
                                if relay_state["healthy"] and (
                                    loop.time() - window_started
                                    > STT_HEALTHY_WINDOW_SECONDS
                                ):
                                    upstream_attempts = 1
                                await _send_client(
                                    websocket,
                                    {
                                        "type": "stt_reconnecting",
                                        "attempt": upstream_attempts,
                                        "message": (
                                            "Restoring realtime transcription. "
                                            "Conversation context is preserved."
                                        ),
                                    },
                                )
                                await asyncio.sleep(
                                    STT_UPSTREAM_BACKOFF_SECONDS * upstream_attempts
                                )
                                next_action = "window"
                            else:
                                await _send_client(
                                    websocket,
                                    {
                                        "type": "error",
                                        "code": "stt_upstream_closed",
                                        "message": (
                                            "Realtime transcription upstream closed "
                                            "unexpectedly."
                                        ),
                                    },
                                )
                                next_action = "break"
                            break
                    finally:
                        if not downlink_task.done():
                            downlink_task.cancel()
                            await asyncio.gather(
                                downlink_task, return_exceptions=True
                            )
            except SarvamConfigurationError:
                raise
            except OSError:
                holder["upstream"] = None
                if upstream_attempts >= STT_UPSTREAM_RECONNECT_ATTEMPTS:
                    logger.warning(
                        "voice_stt_upstream_unreachable session=%s", session_id
                    )
                    await _send_client(
                        websocket,
                        {
                            "type": "error",
                            "code": "stt_upstream_unreachable",
                            "message": "Realtime transcription service unreachable.",
                        },
                    )
                    break
                upstream_attempts += 1
                await _send_client(
                    websocket,
                    {
                        "type": "stt_reconnecting",
                        "attempt": upstream_attempts,
                        "message": "Reconnecting to realtime transcription.",
                    },
                )
                await asyncio.sleep(STT_UPSTREAM_BACKOFF_SECONDS * upstream_attempts)
                continue
            finally:
                holder["upstream"] = None

            if next_action == "window":
                continue
            break
    finally:
        if not uplink_task.done():
            uplink_task.cancel()
            await asyncio.gather(uplink_task, return_exceptions=True)
        results = await asyncio.gather(uplink_task, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception) and not isinstance(
                result, (WebSocketDisconnect, asyncio.CancelledError)
            ):
                logger.warning(
                    "voice_stt_task_error session=%s type=%s",
                    session_id,
                    type(result).__name__,
                )


@router.websocket("/api/voice/sessions/{session_id}/stt")
async def voice_stt_websocket(
    websocket: WebSocket,
    session_id: str,
    mission_id: str | None = None,
):
    await websocket.accept()

    try:
        with get_connection() as connection:
            session_row = get_session_row(connection, session_id)
        validate_session_row(session_row, mission_id)
        assert_session_active(session_row)
        language_code = session_row["language_code"]
    except VoiceServiceError as exc:
        close_code = STT_CLOSE_CODES.get(exc.code, 4400)
        logger.info("voice_stt_rejected session=%s reason=%s", session_id, exc.code)
        await _safe_ws_close(websocket, close_code)
        return

    logger.info("voice_stt_open session=%s", session_id)
    try:
        await _relay_stt(websocket, session_id, language_code)
    except SarvamConfigurationError:
        await _safe_ws_close(websocket, 4503)
        return
    except OSError:
        logger.warning("voice_stt_upstream_unreachable session=%s", session_id)
        await _safe_ws_close(websocket, 4502)
        return
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("voice_stt_relay_failed session=%s", session_id)
        await _safe_ws_close(websocket, 4500)
        return
    finally:
        logger.info("voice_stt_closed session=%s", session_id)

    await _safe_ws_close(websocket, 1000)
