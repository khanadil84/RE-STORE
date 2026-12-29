import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { VoiceTurnEvent } from '../../types/restore'
import type { VoiceEngineLike, VoiceSessionDeps, VoiceSocketLike } from '../useVoiceSession'
import { useVoiceSession } from '../useVoiceSession'

class FakeSocket implements VoiceSocketLike {
  readyState = 0
  sent: Array<string | ArrayBuffer> = []
  closedWith: { code?: number } | null = null
  onopen: ((ev?: unknown) => void) | null = null
  onmessage: ((ev: { data: string | ArrayBuffer }) => void) | null = null
  onclose: ((ev: { code: number }) => void) | null = null
  onerror: ((ev?: unknown) => void) | null = null

  send(data: string | ArrayBuffer) {
    this.sent.push(data)
  }

  close(code?: number) {
    this.closedWith = { code }
    this.readyState = 3
    this.onclose?.({ code: code ?? 1000 })
  }

  open() {
    this.readyState = 1
    this.onopen?.()
  }

  message(event: unknown) {
    this.onmessage?.({ data: JSON.stringify(event) })
  }

  drop(code: number) {
    this.readyState = 3
    this.onclose?.({ code })
  }
}

class FakeEngine implements VoiceEngineLike {
  disposed = false
  captureEnabled = true
  captureStarts = 0
  pending = false
  playing = false
  private emitter: ((frame: ArrayBuffer) => void) | null = null
  onPlaybackStart: (() => void) | null = null
  onPlaybackEnd: (() => void) | null = null
  onPlaybackError: ((message: string) => void) | null = null
  onCaptureError: ((message: string) => void) | null = null

  async startCapture(onFrame: (frame: ArrayBuffer) => void) {
    this.captureStarts += 1
    this.emitter = onFrame
  }

  setCaptureEnabled(enabled: boolean) {
    this.captureEnabled = enabled
  }

  beginAudioStream() {
    this.pending = true
  }

  enqueueAudio(_base64: string) {
    // no-op: playback is not exercised in these tests
  }

  finishAudio() {
    this.pending = false
    this.onPlaybackEnd?.()
  }

  interruptPlayback() {
    this.pending = false
    this.playing = false
    this.onPlaybackEnd?.()
  }

  get isPlaying() {
    return this.playing
  }

  get hasPendingAudio() {
    return this.pending
  }

  async dispose() {
    this.disposed = true
    this.emitter = null
  }

  emitFrame(frame: ArrayBuffer) {
    this.emitter?.(frame)
  }
}

interface StreamHandlers {
  onEvent: (event: VoiceTurnEvent) => void
  signal?: AbortSignal
}

interface Harness {
  socket: FakeSocket
  sockets: FakeSocket[]
  engine: FakeEngine
  createSession: ReturnType<typeof vi.fn>
  endSession: ReturnType<typeof vi.fn>
  streamTurn: ReturnType<typeof vi.fn>
  confirmTurn: ReturnType<typeof vi.fn>
  openSocket: ReturnType<typeof vi.fn>
  deps: Partial<VoiceSessionDeps>
}

const NORMAL_META: Extract<VoiceTurnEvent, { type: 'meta' }> = {
  type: 'meta',
  duplicate: false,
  turn_id: 'turn-1',
  turn_index: 1,
  client_turn_id: '',
  user_transcript: '',
  assistant_text: 'Theek hai, main aapki madad karta hoon.',
  tool: null,
  staged_facts: null,
  risk_flags: [],
  execution: 'NOT_EXECUTED',
}

function setupHarness(
  options: {
    openMode?: 'open' | 'fail'
    failOpenCalls?: number[]
    reconnectAttempts?: number
    captureError?: DOMException
    streamScript?: (
      payload: { transcript: string; client_turn_id: string },
      handlers: StreamHandlers,
      call: number,
    ) => void | Promise<void>
  } = {},
): Harness {
  const sockets: FakeSocket[] = []
  const engine = new FakeEngine()
  const openMode = options.openMode ?? 'open'

  if (options.captureError) {
    const error = options.captureError
    engine.startCapture = () => Promise.reject(error)
  }

  const openSocket = vi.fn(() => {
    const socket = new FakeSocket()
    const call = sockets.length
    sockets.push(socket)
    window.setTimeout(() => {
      const shouldFail =
        openMode === 'fail' || Boolean(options.failOpenCalls?.includes(call))
      if (shouldFail) socket.drop(1006)
      else socket.open()
    }, 0)
    return socket
  })

  const createSession = vi.fn(
    async (payload: { mission_id: string; language_code: string; household_context?: unknown }) => ({
      success: true,
      session: {
        id: 'sess-1',
        mission_id: payload.mission_id,
        status: 'open',
        language_code: payload.language_code,
        consent_at: '2026-12-26T10:00:00Z',
        created_at: '2026-12-26T10:00:00Z',
        ended_at: null,
        last_activity_at: '2026-12-26T10:00:00Z',
        turn_count: 0,
        has_household_context: Boolean(payload.household_context),
      },
      consent: {
        granted: true,
        recorded_at: '2026-12-26T10:00:00Z',
        notice: 'Voice session consent recorded.',
      },
    }),
  )

  const endSession = vi.fn(async () => ({
    success: true,
    session: { id: 'sess-1', status: 'ended' },
    message: 'Session ended.',
  }))

  let streamCall = 0
  const streamTurn = vi.fn(
    async (
      _sessionId: string,
      payload: { transcript: string; client_turn_id: string },
      handlers: StreamHandlers,
    ) => {
      streamCall += 1
      if (options.streamScript) {
        return options.streamScript(payload, handlers, streamCall)
      }
      handlers.onEvent({
        ...NORMAL_META,
        turn_id: `turn-${streamCall}`,
        turn_index: streamCall,
        client_turn_id: payload.client_turn_id,
        user_transcript: payload.transcript,
      })
      handlers.onEvent({ type: 'audio', data: 'AAAA' })
      handlers.onEvent({ type: 'done', status: 'completed', turn_id: `turn-${streamCall}` })
    },
  )

  const confirmTurn = vi.fn(async () => ({
    success: true,
    turn: { id: 'turn-1', status: 'awaiting_approval' },
    execution: 'PENDING_APPROVAL',
    message: 'Household facts staged as local draft until human approval.',
  }))

  const newTurnId = (() => {
    let counter = 0
    return () => {
      counter += 1
      return `ct-${counter}`
    }
  })()

  const deps: Partial<VoiceSessionDeps> = {
    createSession: createSession as VoiceSessionDeps['createSession'],
    endSession: endSession as unknown as VoiceSessionDeps['endSession'],
    streamTurn: streamTurn as VoiceSessionDeps['streamTurn'],
    confirmTurn: confirmTurn as unknown as VoiceSessionDeps['confirmTurn'],
    openSocket,
    createEngine: () => engine,
    newTurnId,
  }

  return {
    get socket() {
      return sockets[0]
    },
    sockets,
    engine,
    createSession,
    endSession,
    streamTurn,
    confirmTurn,
    openSocket,
    deps,
  }
}

function renderVoice(
  harness: Harness,
  overrides: {
    householdContext?: Record<string, unknown> | null
    reconnectAttempts?: number
  } = {},
) {
  return renderHook(() =>
    useVoiceSession({
      missionId: 'mission-1',
      householdContext: overrides.householdContext ?? null,
      reconnectAttempts: overrides.reconnectAttempts ?? 0,
      deps: harness.deps,
    }),
  )
}

async function startSession(
  harness: Harness,
  overrides: {
    householdContext?: Record<string, unknown> | null
    reconnectAttempts?: number
  } = {},
) {
  const view = renderVoice(harness, overrides)
  await act(async () => {
    await view.result.current.start()
  })
  return view
}

beforeEach(() => {
  localStorage.clear()
})

describe('useVoiceSession', () => {
  it('creates a session with consent and reaches LISTENING', async () => {
    const harness = setupHarness()
    const view = await startSession(harness, { householdContext: { disasterEvent: 'Flood' } })

    expect(harness.createSession).toHaveBeenCalledTimes(1)
    expect(harness.createSession.mock.calls[0][0]).toMatchObject({
      mission_id: 'mission-1',
      language_code: 'hi-IN',
      consent: true,
      household_context: { disasterEvent: 'Flood' },
    })
    expect(harness.openSocket.mock.calls[0][0]).toContain('/api/voice/sessions/sess-1/stt')
    expect(harness.openSocket.mock.calls[0][0]).toContain('mission_id=mission-1')

    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))
    expect(view.result.current.sessionId).toBe('sess-1')
    expect(view.result.current.micPermission).toBe('granted')
    expect(view.result.current.wsConnected).toBe(true)
    expect(harness.engine.captureEnabled).toBe(true)
  })

  it('reports denied microphone permission without creating a session', async () => {
    const harness = setupHarness({
      captureError: new DOMException('Permission denied', 'NotAllowedError'),
    })
    const view = await startSession(harness)

    expect(view.result.current.status).toBe('ERROR')
    expect(view.result.current.micPermission).toBe('denied')
    expect(view.result.current.error).toContain('permission denied')
    expect(harness.createSession).not.toHaveBeenCalled()
    expect(harness.engine.disposed).toBe(true)
  })

  it('fails cleanly when the realtime WebSocket cannot connect', async () => {
    const harness = setupHarness({ openMode: 'fail' })
    const view = await startSession(harness)

    expect(view.result.current.status).toBe('ERROR')
    expect(view.result.current.error).toBe('Could not connect to realtime transcription.')
    expect(view.result.current.wsConnected).toBe(false)
    expect(harness.endSession).toHaveBeenCalledWith('sess-1', 'mission-1')
    expect(harness.engine.disposed).toBe(true)
  })

  it('renders live transcript, assistant reply, and returns to LISTENING', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)

    act(() => {
      harness.socket.message({ type: 'partial', text: 'mera ghar' })
    })
    expect(view.result.current.partial).toBe('mera ghar')
    expect(view.result.current.status).toBe('TRANSCRIBING')

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'mera ghar kaise hai', language: 'hi-IN' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))

    expect(view.result.current.partial).toBe('')
    expect(harness.streamTurn).toHaveBeenCalledTimes(1)
    expect(harness.streamTurn.mock.calls[0][1]).toMatchObject({
      transcript: 'mera ghar kaise hai',
      client_turn_id: 'ct-1',
    })

    expect(view.result.current.entries.map((entry) => entry.role)).toEqual(['user', 'assistant'])
    expect(view.result.current.entries[0].text).toBe('mera ghar kaise hai')
    expect(view.result.current.entries[1].text).toContain('Theek hai')
    expect(view.result.current.turnIndex).toBe(1)
    expect(view.result.current.error).toBeNull()
  })

  it('surfaces audio playback errors and allows resume', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)

    act(() => {
      harness.engine.onPlaybackError?.('Unable to decode voice audio.')
    })
    expect(view.result.current.status).toBe('ERROR')
    expect(view.result.current.error).toContain('Unable to decode voice audio.')

    act(() => {
      view.result.current.resume()
    })
    expect(view.result.current.status).toBe('LISTENING')
    expect(view.result.current.error).toBeNull()
  })

  it('ends the session, releases the microphone, and closes the socket', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)

    await act(async () => {
      await view.result.current.stop()
    })

    expect(view.result.current.status).toBe('ENDED')
    expect(view.result.current.sessionId).toBeNull()
    expect(harness.endSession).toHaveBeenCalledWith('sess-1', 'mission-1')
    expect(harness.engine.disposed).toBe(true)
    expect(harness.socket.sent).toContain('{"type":"stop"}')
    await waitFor(() => expect(harness.socket.closedWith?.code).toBe(1000))
  })

  it('mute blocks microphone frames and unmute restores them', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)
    const frame = new ArrayBuffer(8)

    act(() => {
      view.result.current.toggleMute()
    })
    expect(view.result.current.muted).toBe(true)
    expect(harness.engine.captureEnabled).toBe(false)

    act(() => {
      harness.engine.emitFrame(frame)
    })
    expect(harness.socket.sent).not.toContain(frame)

    act(() => {
      view.result.current.toggleMute()
    })
    expect(view.result.current.muted).toBe(false)
    expect(harness.engine.captureEnabled).toBe(true)

    act(() => {
      harness.engine.emitFrame(frame)
    })
    expect(harness.socket.sent).toContain(frame)
  })

  it('ignores duplicate finals within the dedupe window and duplicate turn metas', async () => {
    const harness = setupHarness({
      streamScript: (_payload, handlers, call) => {
        if (call === 2) {
          handlers.onEvent({ ...NORMAL_META, duplicate: true, turn_id: 'turn-2' })
          handlers.onEvent({ type: 'audio', data: 'BBBB' })
          handlers.onEvent({ type: 'done', status: 'completed', turn_id: 'turn-2' })
          return
        }
        handlers.onEvent({
          ...NORMAL_META,
          turn_id: 'turn-1',
          client_turn_id: 'ct-1',
          user_transcript: 'ek hi baar bolo',
        })
        handlers.onEvent({ type: 'audio', data: 'AAAA' })
        handlers.onEvent({ type: 'done', status: 'completed', turn_id: 'turn-1' })
      },
    })
    const view = await startSession(harness)

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'ek hi baar bolo' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'ek hi baar bolo' })
    })
    await act(async () => {
      harness.socket.message({ type: 'final', text: 'doosri baar bolo' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))

    expect(harness.streamTurn).toHaveBeenCalledTimes(2)
    const roles = view.result.current.entries.map((entry) => entry.role)
    expect(roles).toEqual(['user', 'assistant', 'user'])
    expect(view.result.current.entries[0].text).toBe('ek hi baar bolo')
    expect(view.result.current.entries[2].text).toBe('doosri baar bolo')
  })

  it('stages household facts for confirmation and records the decision', async () => {
    const harness = setupHarness({
      streamScript: (_payload, handlers) => {
        handlers.onEvent({
          ...NORMAL_META,
          turn_id: 'turn-staged',
          assistant_text: 'Kya aap ye details confirm karna chahenge?',
          tool: { name: 'prepare_household_fact', status: 'requires_confirmation', result: null },
          staged_facts: [{ key: 'damagedRecords', value: 'Aadhaar card, ration card' }],
        })
        handlers.onEvent({ type: 'audio', data: 'AAAA' })
        handlers.onEvent({ type: 'done', status: 'completed', turn_id: 'turn-staged' })
      },
    })
    const view = await startSession(harness)

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'mere documents gayab ho gaye' })
    })
    await waitFor(() => expect(view.result.current.stagedPrompt).not.toBeNull())
    expect(view.result.current.stagedPrompt?.facts).toEqual([
      { key: 'damagedRecords', value: 'Aadhaar card, ration card' },
    ])

    await act(async () => {
      await view.result.current.confirmStagedFacts(true)
    })
    expect(harness.confirmTurn).toHaveBeenCalledWith('sess-1', 'turn-staged', true)
    expect(view.result.current.sttNotice).toBeNull()
    expect(view.result.current.stagedPrompt).toBeNull()
    const systemEntry = view.result.current.entries.find((entry) => entry.role === 'system')
    expect(systemEntry?.text).toContain('local draft until human approval')
    expect(systemEntry?.execution).toBe('PENDING_APPROVAL')
  })

  it('clears stale partials on STT window rollover and keeps listening', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)

    act(() => {
      harness.socket.message({ type: 'partial', text: 'mera ghar' })
    })
    expect(view.result.current.partial).toBe('mera ghar')
    expect(view.result.current.status).toBe('TRANSCRIBING')

    act(() => {
      harness.socket.message({
        type: 'stt_window_reset',
        reason: 'duration_limit',
        window: 1,
        message: 'Transcription window refreshed. Session context is preserved.',
      })
    })

    expect(view.result.current.partial).toBe('')
    expect(view.result.current.sttNotice).toContain('Session context is preserved')
    expect(view.result.current.status).toBe('LISTENING')
    expect(view.result.current.sessionId).toBe('sess-1')
  })

  it('handles upstream reconnect notices and resumes on the new window', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)

    act(() => {
      harness.socket.message({
        type: 'stt_reconnecting',
        attempt: 1,
        message: 'Restoring realtime transcription. Context is preserved.',
      })
    })
    expect(view.result.current.status).toBe('RECONNECTING')
    expect(view.result.current.sttNotice).toContain('Context is preserved')

    act(() => {
      harness.socket.message({ type: 'session_begin', language: 'hinglish' })
    })
    expect(view.result.current.status).toBe('LISTENING')
    expect(view.result.current.sttNotice).toBeNull()
    expect(view.result.current.detectedLanguage).toBe('hinglish')
    expect(view.result.current.sessionId).toBe('sess-1')
  })

  it('reconnects after a socket drop and restores conversation context', async () => {
    const harness = setupHarness()
    const view = await startSession(harness, { reconnectAttempts: 3 })

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'mera ghar baadh mein doob gaya' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))
    const entriesBefore = view.result.current.entries.length
    expect(entriesBefore).toBeGreaterThan(0)

    act(() => {
      harness.socket.drop(1006)
    })
    await waitFor(() => expect(view.result.current.status).toBe('RECONNECTING'), {
      timeout: 4000,
    })
    await waitFor(() => expect(harness.sockets.length).toBe(2), { timeout: 4000 })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'), {
      timeout: 4000,
    })

    expect(view.result.current.sessionId).toBe('sess-1')
    expect(view.result.current.entries.length).toBe(entriesBefore)
    expect(view.result.current.error).toBeNull()

    const frame = new ArrayBuffer(8)
    act(() => {
      harness.engine.emitFrame(frame)
    })
    expect(harness.sockets[1].sent).toContain(frame)
  })

  it('does not duplicate a transcript replayed right after reconnect', async () => {
    const harness = setupHarness()
    const view = await startSession(harness, { reconnectAttempts: 3 })

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'ek hi baar bolo' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))
    expect(harness.streamTurn).toHaveBeenCalledTimes(1)

    act(() => {
      harness.socket.drop(1006)
    })
    await waitFor(() => expect(harness.sockets.length).toBe(2), { timeout: 4000 })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'), {
      timeout: 4000,
    })

    await act(async () => {
      harness.sockets[1].message({ type: 'final', text: 'ek hi baar bolo' })
    })
    expect(harness.streamTurn).toHaveBeenCalledTimes(1)
    expect(view.result.current.entries.filter((e) => e.role === 'user')).toHaveLength(1)
  })

  it('tracks detected language from final transcripts and turn metas', async () => {
    const harness = setupHarness({
      streamScript: (payload, handlers, call) => {
        handlers.onEvent({
          ...NORMAL_META,
          turn_id: `turn-${call}`,
          turn_index: call,
          client_turn_id: payload.client_turn_id,
          user_transcript: payload.transcript,
          detected_language: 'hi-IN',
        })
        handlers.onEvent({ type: 'audio', data: 'AAAA' })
        handlers.onEvent({ type: 'done', status: 'completed', turn_id: `turn-${call}` })
      },
    })
    const view = await startSession(harness)

    act(() => {
      harness.socket.message({
        type: 'final',
        text: 'बाढ़ में घर डूब गया',
        language: 'hi-IN',
      })
    })
    await waitFor(() => expect(view.result.current.detectedLanguage).toBe('hi-IN'))
    await waitFor(() => expect(view.result.current.turnIndex).toBe(1))
    expect(view.result.current.detectedLanguage).toBe('hi-IN')
  })

  it('resume reconnects after the reconnect budget was spent', async () => {
    const harness = setupHarness({ failOpenCalls: [1] })
    const view = await startSession(harness, { reconnectAttempts: 1 })

    act(() => {
      harness.socket.drop(1006)
    })
    await waitFor(() => expect(view.result.current.status).toBe('ERROR'), { timeout: 4000 })
    expect(view.result.current.error).toBe('Realtime transcription connection was lost.')
    expect(harness.sockets.length).toBe(2)

    await act(async () => {
      await view.result.current.resume()
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'), {
      timeout: 4000,
    })
    expect(view.result.current.error).toBeNull()
    expect(harness.sockets.length).toBe(3)

    const frame = new ArrayBuffer(8)
    act(() => {
      harness.engine.emitFrame(frame)
    })
    expect(harness.sockets[2].sent).toContain(frame)
  })

  it('resume restarts capture after the microphone failed', async () => {
    const harness = setupHarness()
    const view = await startSession(harness)
    expect(harness.engine.captureStarts).toBe(1)

    act(() => {
      harness.engine.onCaptureError?.('Microphone device disconnected.')
    })
    expect(view.result.current.status).toBe('ERROR')
    expect(view.result.current.error).toContain('disconnected')

    await act(async () => {
      await view.result.current.resume()
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))
    expect(view.result.current.error).toBeNull()
    expect(harness.engine.captureStarts).toBe(2)

    const frame = new ArrayBuffer(8)
    act(() => {
      harness.engine.emitFrame(frame)
    })
    expect(harness.socket.sent).toContain(frame)
  })

  it('a second start while the first is in flight creates only one session', async () => {
    const harness = setupHarness()
    const view = renderVoice(harness)

    await act(async () => {
      await Promise.all([view.result.current.start(), view.result.current.start()])
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))

    expect(harness.createSession).toHaveBeenCalledTimes(1)
    expect(harness.openSocket).toHaveBeenCalledTimes(1)
    expect(harness.engine.disposed).toBe(false)
    expect(harness.endSession).not.toHaveBeenCalled()
  })

  it('interrupt aborts a pending turn and returns to listening', async () => {
    const harness = setupHarness({
      streamScript: (_payload, handlers) =>
        new Promise<void>((_resolve, reject) => {
          handlers.signal?.addEventListener('abort', () => {
            reject(new DOMException('Aborted', 'AbortError'))
          })
        }),
    })
    const view = await startSession(harness)

    await act(async () => {
      harness.socket.message({ type: 'final', text: 'beech mein roko' })
    })
    await waitFor(() => expect(view.result.current.status).toBe('PROCESSING'))

    await act(async () => {
      view.result.current.interrupt()
    })
    await waitFor(() => expect(view.result.current.status).toBe('LISTENING'))
    expect(view.result.current.error).toBeNull()
    expect(harness.streamTurn).toHaveBeenCalledTimes(1)
  })
})
