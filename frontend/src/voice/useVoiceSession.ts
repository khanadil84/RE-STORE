import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api, buildVoiceSttWsUrl } from '../lib/api'
import type { VoiceStagedFact, VoiceSttEvent, VoiceTurnEvent } from '../types/restore'
import { VoiceAudioEngine } from './VoiceAudioEngine'

export type VoiceStatus =
  | 'IDLE'
  | 'CONNECTING'
  | 'LISTENING'
  | 'TRANSCRIBING'
  | 'PROCESSING'
  | 'SPEAKING'
  | 'RECONNECTING'
  | 'ERROR'
  | 'ENDED'

export type MicPermission = 'unknown' | 'granted' | 'denied' | 'unavailable'

export interface VoiceEntry {
  id: string
  role: 'user' | 'assistant' | 'system'
  text: string
  at: string
  turnId?: string
  tool?: { name: string; status: string } | null
  riskFlags?: string[]
  execution?: string
}

export interface VoiceEngineLike {
  startCapture(onFrame: (frame: ArrayBuffer) => void): Promise<void>
  setCaptureEnabled(enabled: boolean): void
  beginAudioStream(): void
  enqueueAudio(base64: string): void
  finishAudio(): void
  interruptPlayback(): void
  readonly isPlaying: boolean
  readonly hasPendingAudio: boolean
  onPlaybackStart?: (() => void) | null
  onPlaybackEnd?: (() => void) | null
  onPlaybackError?: ((message: string) => void) | null
  onCaptureError?: ((message: string) => void) | null
  dispose(): Promise<void>
}

export interface VoiceSocketLike {
  readyState: number
  send(data: string | ArrayBuffer): void
  close(code?: number, reason?: string): void
  onopen: ((ev?: unknown) => void) | null
  onmessage: ((ev: { data: string | ArrayBuffer }) => void) | null
  onclose: ((ev: { code: number }) => void) | null
  onerror: ((ev?: unknown) => void) | null
}

export interface VoiceSessionDeps {
  createSession: typeof api.createVoiceSession
  endSession: typeof api.endVoiceSession
  streamTurn: typeof api.streamVoiceTurn
  confirmTurn: typeof api.confirmVoiceTurn
  openSocket: (url: string) => VoiceSocketLike
  createEngine: () => VoiceEngineLike
  newTurnId: () => string
}

export interface UseVoiceSessionOptions {
  missionId: string | null
  languageCode?: string
  householdContext?: Record<string, unknown> | null
  reconnectAttempts?: number
  deps?: Partial<VoiceSessionDeps>
}

export interface StagedFactsPrompt {
  turnId: string
  facts: VoiceStagedFact[]
}

const DEFAULT_RECONNECT_ATTEMPTS = 3
const PING_INTERVAL_MS = 25000
const FINAL_DEDUPE_WINDOW_MS = 2500
const SOCKET_OPEN = 1

const defaultDeps: VoiceSessionDeps = {
  createSession: (payload) => api.createVoiceSession(payload),
  endSession: (sessionId, missionId) => api.endVoiceSession(sessionId, missionId),
  streamTurn: (sessionId, payload, handlers) => api.streamVoiceTurn(sessionId, payload, handlers),
  confirmTurn: (sessionId, turnId, confirm) => api.confirmVoiceTurn(sessionId, turnId, confirm),
  openSocket: (url) => {
    const ws = new WebSocket(url)
    const wrapper: VoiceSocketLike = {
      get readyState() {
        return ws.readyState
      },
      send: (data) => ws.send(data),
      close: (code, reason) => ws.close(code, reason),
      onopen: null,
      onmessage: null,
      onclose: null,
      onerror: null,
    }
    ws.addEventListener('open', (ev) => wrapper.onopen?.(ev))
    ws.addEventListener('message', (ev) => wrapper.onmessage?.(ev))
    ws.addEventListener('close', (ev) => wrapper.onclose?.(ev))
    ws.addEventListener('error', (ev) => wrapper.onerror?.(ev))
    return wrapper
  },
  createEngine: () => new VoiceAudioEngine(),
  newTurnId: () =>
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `turn-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms)
  })
}

function describeError(err: unknown): string {
  if (err instanceof ApiError) return err.message
  if (err instanceof Error) return err.message
  return 'Unexpected voice session error.'
}

export function useVoiceSession(options: UseVoiceSessionOptions) {
  const {
    missionId,
    languageCode = 'hi-IN',
    householdContext = null,
    reconnectAttempts = DEFAULT_RECONNECT_ATTEMPTS,
    deps: depOverrides,
  } = options

  const depsRef = useRef<VoiceSessionDeps | null>(null)
  if (!depsRef.current) {
    depsRef.current = { ...defaultDeps, ...depOverrides }
  }
  const deps = depsRef.current

  const [status, setStatusState] = useState<VoiceStatus>('IDLE')
  const [error, setError] = useState<string | null>(null)
  const [entries, setEntries] = useState<VoiceEntry[]>([])
  const [partial, setPartial] = useState('')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [micPermission, setMicPermission] = useState<MicPermission>('unknown')
  const [muted, setMutedState] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [stagedPrompt, setStagedPrompt] = useState<StagedFactsPrompt | null>(null)
  const [turnIndex, setTurnIndex] = useState(0)
  const [sttNotice, setSttNotice] = useState<string | null>(null)
  const [detectedLanguage, setDetectedLanguage] = useState<string | null>(null)

  const statusRef = useRef<VoiceStatus>('IDLE')
  const setStatus = useCallback((next: VoiceStatus) => {
    statusRef.current = next
    setStatusState(next)
  }, [])

  const engineRef = useRef<VoiceEngineLike | null>(null)
  const socketRef = useRef<VoiceSocketLike | null>(null)
  const sessionIdRef = useRef<string | null>(null)
  const captureActiveRef = useRef(false)
  const captureFailedRef = useRef(false)
  const startingRef = useRef(false)
  const mutedRef = useRef(false)
  const intentionalCloseRef = useRef(false)
  const disposedRef = useRef(false)
  const reconnectAttemptRef = useRef(0)
  const connectingRef = useRef(false)
  const pingIntervalRef = useRef<number | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const streamFinishedRef = useRef(false)
  const audioReceivedRef = useRef(false)
  const awaitingTurnRef = useRef(false)
  const ignoreAudioRef = useRef(false)
  const lastFinalRef = useRef<{ text: string; at: number } | null>(null)
  const entrySeqRef = useRef(0)
  // recoverListening / resumeReconnect are defined after the reconnect
  // machinery; earlier callbacks reach them through these refs at call time.
  const recoverListeningRef = useRef<() => void>(() => {})
  const resumeReconnectRef = useRef<() => Promise<void>>(async () => {})
  const optionsRef = useRef({ missionId, languageCode, householdContext, reconnectAttempts })
  optionsRef.current = { missionId, languageCode, householdContext, reconnectAttempts }

  const addEntry = useCallback((entry: Omit<VoiceEntry, 'id' | 'at'>) => {
    entrySeqRef.current += 1
    const id = `entry-${entrySeqRef.current}`
    setEntries((prev) => [...prev, { ...entry, id, at: new Date().toISOString() }])
  }, [])

  const clearPing = useCallback(() => {
    if (pingIntervalRef.current !== null) {
      window.clearInterval(pingIntervalRef.current)
      pingIntervalRef.current = null
    }
  }, [])

  const startPing = useCallback(() => {
    clearPing()
    pingIntervalRef.current = window.setInterval(() => {
      const socket = socketRef.current
      if (socket && socket.readyState === SOCKET_OPEN) {
        try {
          socket.send(JSON.stringify({ type: 'ping' }))
        } catch {
          // socket is closing; close handler will take over
        }
      }
    }, PING_INTERVAL_MS)
  }, [clearPing])

  const sendFrame = useCallback((frame: ArrayBuffer) => {
    if (disposedRef.current || !captureActiveRef.current || mutedRef.current) return
    const socket = socketRef.current
    if (!socket || socket.readyState !== SOCKET_OPEN) return
    try {
      socket.send(frame)
    } catch {
      // close handler will reconnect
    }
  }, [])

  const resumeListening = useCallback(() => {
    if (disposedRef.current || !sessionIdRef.current) return
    const socket = socketRef.current
    if (!socket || socket.readyState !== SOCKET_OPEN) {
      captureActiveRef.current = false
      setStatus('ERROR')
      setError('Realtime transcription connection was lost.')
      return
    }
    captureActiveRef.current = true
    if (
      statusRef.current !== 'ENDED' &&
      statusRef.current !== 'IDLE' &&
      statusRef.current !== 'CONNECTING'
    ) {
      setStatus('LISTENING')
    }
  }, [setStatus])

  const settleTurn = useCallback(() => {
    if (!awaitingTurnRef.current) return
    if (!streamFinishedRef.current) return
    const engine = engineRef.current
    if (engine && (engine.isPlaying || engine.hasPendingAudio)) {
      setStatus('SPEAKING')
      return
    }
    awaitingTurnRef.current = false
    ignoreAudioRef.current = false
    recoverListeningRef.current()
  }, [setStatus])

  const handlePlaybackEnd = useCallback(() => {
    if (awaitingTurnRef.current) {
      settleTurn()
    }
  }, [settleTurn])

  const attachEngineCallbacks = useCallback(
    (engine: VoiceEngineLike) => {
      engine.onPlaybackStart = () => {
        if (!disposedRef.current) setStatus('SPEAKING')
      }
      engine.onPlaybackEnd = handlePlaybackEnd
      engine.onPlaybackError = (message) => {
        if (disposedRef.current) return
        setError(message)
        setStatus('ERROR')
      }
      engine.onCaptureError = (message) => {
        if (disposedRef.current) return
        // Remember the failure so the next resume() restarts capture
        // instead of leaving a dead microphone behind.
        captureFailedRef.current = true
        setError(message)
        captureActiveRef.current = false
        setStatus('ERROR')
      }
    },
    [handlePlaybackEnd, setStatus],
  )

  const handleTurnEvent = useCallback(
    (event: VoiceTurnEvent) => {
      if (disposedRef.current) return

      if (event.type === 'meta') {
        if (event.duplicate) {
          ignoreAudioRef.current = true
          return
        }
        audioReceivedRef.current = false
        ignoreAudioRef.current = false
        engineRef.current?.beginAudioStream()
        setTurnIndex(event.turn_index)
        if (event.detected_language) setDetectedLanguage(event.detected_language)
        addEntry({
          role: 'assistant',
          text: event.assistant_text || '',
          turnId: event.turn_id,
          tool: event.tool ? { name: event.tool.name, status: event.tool.status } : null,
          riskFlags: event.risk_flags,
          execution: event.execution,
        })
        if (
          event.tool &&
          event.tool.status === 'requires_confirmation' &&
          event.staged_facts &&
          event.staged_facts.length > 0
        ) {
          setStagedPrompt({ turnId: event.turn_id, facts: event.staged_facts })
        }
        return
      }

      if (event.type === 'audio') {
        if (ignoreAudioRef.current) return
        audioReceivedRef.current = true
        engineRef.current?.enqueueAudio(event.data)
        return
      }

      if (event.type === 'error') {
        setError(`${event.code}: ${event.message}`)
        return
      }

      if (event.type === 'done') {
        streamFinishedRef.current = true
        if (event.status === 'error') {
          engineRef.current?.interruptPlayback()
          awaitingTurnRef.current = false
          ignoreAudioRef.current = false
          setStatus('ERROR')
          return
        }
        engineRef.current?.finishAudio()
        settleTurn()
      }
    },
    [addEntry, settleTurn, setStatus],
  )

  const handleSttMessage = useCallback(
    (raw: string) => {
      let event: VoiceSttEvent
      try {
        event = JSON.parse(raw) as VoiceSttEvent
      } catch {
        return
      }

      if (event.type === 'session_begin') {
        // A fresh upstream window (rollover or reconnect) means transcription
        // is live again: clear the notice and resume the microphone pipeline.
        setSttNotice(null)
        if (statusRef.current === 'RECONNECTING') {
          resumeListening()
        }
        if (event.language) setDetectedLanguage(event.language)
        return
      }

      if (event.type === 'partial') {
        setPartial(event.text)
        if (statusRef.current === 'LISTENING' || statusRef.current === 'TRANSCRIBING') {
          setStatus('TRANSCRIBING')
        }
        return
      }

      if (event.type === 'final') {
        const text = (event.text || '').trim()
        setPartial('')
        if (!text) return
        if (event.language) setDetectedLanguage(event.language)

        const now = Date.now()
        const lastFinal = lastFinalRef.current
        if (lastFinal && lastFinal.text === text && now - lastFinal.at < FINAL_DEDUPE_WINDOW_MS) {
          return
        }
        lastFinalRef.current = { text, at: now }

        if (statusRef.current !== 'LISTENING' && statusRef.current !== 'TRANSCRIBING') return

        addEntry({ role: 'user', text })
        void handleUserTurnRef.current(text)
        return
      }

      if (event.type === 'stt_window_reset') {
        // Realtime duration window rolled over: partials from the old window
        // are stale, conversation context lives server-side and survives.
        setPartial('')
        setSttNotice(
          event.message ||
            'Transcription window refreshed. Session context is preserved.',
        )
        if (statusRef.current === 'TRANSCRIBING') {
          setStatus('LISTENING')
        }
        return
      }

      if (event.type === 'stt_reconnecting') {
        setPartial('')
        setSttNotice(
          event.message || 'Restoring realtime transcription. Context is preserved.',
        )
        if (
          statusRef.current === 'LISTENING' ||
          statusRef.current === 'TRANSCRIBING'
        ) {
          setStatus('RECONNECTING')
        }
        return
      }

      if (event.type === 'error') {
        setError(`${event.code}: ${event.message}`)
      }
    },
    [addEntry, resumeListening, setStatus],
  )

  const handleUserTurn = useCallback(
    async (transcript: string) => {
      const currentSession = sessionIdRef.current
      if (!currentSession || disposedRef.current) return

      awaitingTurnRef.current = true
      streamFinishedRef.current = false
      audioReceivedRef.current = false
      ignoreAudioRef.current = false
      captureActiveRef.current = false
      setStatus('PROCESSING')

      const controller = new AbortController()
      abortRef.current = controller
      const clientTurnId = deps.newTurnId()

      try {
        await deps.streamTurn(
          currentSession,
          { transcript, client_turn_id: clientTurnId },
          {
            onEvent: handleTurnEvent,
            signal: controller.signal,
          },
        )
      } catch (err) {
        if (disposedRef.current) return
        if (err instanceof DOMException && err.name === 'AbortError') {
          streamFinishedRef.current = true
          awaitingTurnRef.current = false
          ignoreAudioRef.current = false
          recoverListeningRef.current()
          return
        }
        engineRef.current?.interruptPlayback()
        awaitingTurnRef.current = false
        ignoreAudioRef.current = false
        setError(describeError(err))
        setStatus('ERROR')
        return
      }

      if (disposedRef.current) return
      streamFinishedRef.current = true
      settleTurn()
    },
    [deps, handleTurnEvent, settleTurn, setStatus],
  )

  const handleUserTurnRef = useRef(handleUserTurn)
  handleUserTurnRef.current = handleUserTurn

  const connectOnce = useCallback(
    () =>
      new Promise<boolean>((resolve) => {
        const currentSession = sessionIdRef.current
        const currentMission = optionsRef.current.missionId
        if (!currentSession) {
          resolve(false)
          return
        }

        let settled = false
        const url = buildVoiceSttWsUrl(currentSession, currentMission ?? undefined)
        let socket: VoiceSocketLike
        try {
          socket = deps.openSocket(url)
        } catch {
          resolve(false)
          return
        }
        socketRef.current = socket

        const finish = (ok: boolean) => {
          if (settled) return
          settled = true
          window.clearTimeout(timer)
          resolve(ok)
        }

        const timer = window.setTimeout(() => {
          try {
            socket.close()
          } catch {
            // ignore
          }
          finish(false)
        }, 10000)

        socket.onopen = () => {
          reconnectAttemptRef.current = 0
          setWsConnected(true)
          startPing()
          finish(true)
        }
        socket.onmessage = (ev) => {
          if (typeof ev.data === 'string') handleSttMessage(ev.data)
        }
        socket.onerror = () => {
          finish(false)
        }
        socket.onclose = (ev) => {
          finish(false)
          handleSocketCloseRef.current(ev?.code ?? 1006)
        }
      }),
    [deps, handleSttMessage, startPing],
  )

  const handleSocketClose = useCallback(
    (code: number) => {
      setWsConnected(false)
      clearPing()
      if (disposedRef.current || intentionalCloseRef.current) return
      if (statusRef.current === 'IDLE' || statusRef.current === 'ENDED') return
      if (!sessionIdRef.current) return

      if (code === 4409) {
        setStatus('ENDED')
        setError('The voice session ended on the server. Start a new conversation.')
        captureActiveRef.current = false
        return
      }
      if (code === 4404 || code === 4403) {
        setStatus('ERROR')
        setError('Voice session is no longer authorized for this mission.')
        captureActiveRef.current = false
        return
      }

      const attempts = optionsRef.current.reconnectAttempts
      if (reconnectAttemptRef.current >= attempts) {
        setStatus('ERROR')
        setError('Realtime transcription connection was lost.')
        captureActiveRef.current = false
        return
      }

      void retryConnectRef.current()
    },
    [clearPing, setStatus],
  )

  const handleSocketCloseRef = useRef(handleSocketClose)
  handleSocketCloseRef.current = handleSocketClose

  const retryConnect = useCallback(async () => {
    if (connectingRef.current || disposedRef.current || !sessionIdRef.current) return
    connectingRef.current = true
    const attempts = optionsRef.current.reconnectAttempts

    try {
      while (!disposedRef.current && sessionIdRef.current) {
        if (reconnectAttemptRef.current >= attempts) {
          setStatus('ERROR')
          setError('Realtime transcription connection was lost.')
          captureActiveRef.current = false
          return
        }
        reconnectAttemptRef.current += 1
        if (statusRef.current !== 'PROCESSING' && statusRef.current !== 'SPEAKING') {
          setStatus('RECONNECTING')
        }
        await delay(400 * reconnectAttemptRef.current)
        if (disposedRef.current) return
        const ok = await connectOnce()
        if (ok) {
          if (awaitingTurnRef.current) {
            if (statusRef.current === 'RECONNECTING') setStatus('PROCESSING')
          } else {
            resumeListening()
          }
          return
        }
      }
    } finally {
      connectingRef.current = false
    }
  }, [connectOnce, resumeListening, setStatus])

  const retryConnectRef = useRef(retryConnect)
  retryConnectRef.current = retryConnect

  // Resume listening when possible; when the socket is gone, reconnect
  // instead of surfacing a dead-end error (used after playback ends, an
  // interrupt, or an aborted turn).
  const recoverListening = useCallback(() => {
    if (disposedRef.current || !sessionIdRef.current) return
    const socket = socketRef.current
    if (!socket || socket.readyState !== SOCKET_OPEN) {
      void resumeReconnectRef.current()
      return
    }
    resumeListening()
  }, [resumeListening])
  recoverListeningRef.current = recoverListening

  // User-driven reconnect from resume(): the previous reconnect budget may
  // already be spent, so start a fresh one instead of failing immediately.
  const resumeReconnect = useCallback(async () => {
    if (disposedRef.current || !sessionIdRef.current) return
    if (connectingRef.current) return
    reconnectAttemptRef.current = 0
    await retryConnectRef.current()
  }, [])
  resumeReconnectRef.current = resumeReconnect

  const teardown = useCallback(
    async (finalStatus: VoiceStatus, callServerEnd: boolean) => {
      intentionalCloseRef.current = true
      disposedRef.current = true
      clearPing()
      captureActiveRef.current = false
      captureFailedRef.current = false

      abortRef.current?.abort()
      abortRef.current = null

      const socket = socketRef.current
      socketRef.current = null
      if (socket) {
        try {
          if (socket.readyState === SOCKET_OPEN) {
            socket.send(JSON.stringify({ type: 'stop' }))
          }
        } catch {
          // ignore
        }
        window.setTimeout(() => {
          try {
            socket.close(1000)
          } catch {
            // ignore
          }
        }, 200)
      }

      const currentSession = sessionIdRef.current
      const currentMission = optionsRef.current.missionId
      if (callServerEnd && currentSession) {
        try {
          await deps.endSession(currentSession, currentMission ?? undefined)
        } catch {
          // local teardown must continue even if the server call fails
        }
      }

      const engine = engineRef.current
      engineRef.current = null
      if (engine) {
        try {
          await engine.dispose()
        } catch {
          // ignore
        }
      }

      setWsConnected(false)
      sessionIdRef.current = null
      setSessionId(null)
      awaitingTurnRef.current = false
      streamFinishedRef.current = false
      ignoreAudioRef.current = false
      setPartial('')
      setStagedPrompt(null)
      setStatus(finalStatus)
    },
    [clearPing, deps, setStatus],
  )

  const start = useCallback(async () => {
    if (startingRef.current) return
    const currentMission = optionsRef.current.missionId
    if (!currentMission) {
      setError('Select a recovery mission before starting a voice conversation.')
      setStatus('ERROR')
      return
    }
    if (
      statusRef.current === 'CONNECTING' ||
      statusRef.current === 'LISTENING' ||
      statusRef.current === 'TRANSCRIBING' ||
      statusRef.current === 'PROCESSING' ||
      statusRef.current === 'SPEAKING' ||
      statusRef.current === 'RECONNECTING'
    ) {
      return
    }
    // One start at a time: a second click while the first start is still
    // awaiting teardown/session creation must not open a second session.
    startingRef.current = true
    try {
      if (sessionIdRef.current || engineRef.current || socketRef.current) {
        await teardown('IDLE', Boolean(sessionIdRef.current))
      }

      disposedRef.current = false
      intentionalCloseRef.current = false
      reconnectAttemptRef.current = 0
      captureFailedRef.current = false
      setError(null)
      setEntries([])
      setStagedPrompt(null)
      setTurnIndex(0)
      setSttNotice(null)
      setDetectedLanguage(null)
      lastFinalRef.current = null
      setStatus('CONNECTING')

      const engine = deps.createEngine()
      engineRef.current = engine
      attachEngineCallbacks(engine)

      try {
        await engine.startCapture(sendFrame)
      } catch (err) {
        const name = err instanceof DOMException ? err.name : ''
        if (name === 'NotAllowedError') {
          setMicPermission('denied')
          setError('Microphone permission denied. Allow microphone access to use voice recovery.')
        } else if (name === 'NotFoundError') {
          setMicPermission('unavailable')
          setError('No microphone was found on this device.')
        } else {
          setMicPermission('unavailable')
          setError(describeError(err))
        }
        try {
          await engine.dispose()
        } catch {
          // ignore
        }
        engineRef.current = null
        setStatus('ERROR')
        return
      }
      setMicPermission('granted')

      let sessionCreated = false
      try {
        const contextPayload = optionsRef.current.householdContext ?? undefined
        const response = await deps.createSession({
          mission_id: currentMission,
          language_code: optionsRef.current.languageCode,
          consent: true,
          household_context: contextPayload,
        })
        sessionIdRef.current = response.session.id
        setSessionId(response.session.id)
        sessionCreated = true
      } catch (err) {
        if (
          err instanceof ApiError &&
          err.status === 422 &&
          optionsRef.current.householdContext &&
          String(err.message).includes('context_too_large')
        ) {
          try {
            const response = await deps.createSession({
              mission_id: currentMission,
              language_code: optionsRef.current.languageCode,
              consent: true,
            })
            sessionIdRef.current = response.session.id
            setSessionId(response.session.id)
            sessionCreated = true
          } catch (retryErr) {
            setError(describeError(retryErr))
          }
        } else {
          setError(describeError(err))
        }
      }

      if (!sessionCreated) {
        try {
          await engine.dispose()
        } catch {
          // ignore
        }
        engineRef.current = null
        setStatus('ERROR')
        return
      }

      const connected = await connectOnce()
      if (disposedRef.current) return
      if (!connected) {
        setError('Could not connect to realtime transcription.')
        await teardown('ERROR', true)
        return
      }

      setStatus('LISTENING')
      captureActiveRef.current = true
    } finally {
      startingRef.current = false
    }
  }, [
    attachEngineCallbacks,
    connectOnce,
    deps,
    sendFrame,
    setStatus,
    teardown,
  ])

  const stop = useCallback(async () => {
    if (statusRef.current === 'IDLE' || statusRef.current === 'ENDED') {
      if (engineRef.current) {
        try {
          await engineRef.current.dispose()
        } catch {
          // ignore
        }
        engineRef.current = null
      }
      setStatus('ENDED')
      return
    }
    intentionalCloseRef.current = true
    await teardown('ENDED', Boolean(sessionIdRef.current))
  }, [setStatus, teardown])

  const toggleMute = useCallback(() => {
    const next = !mutedRef.current
    mutedRef.current = next
    setMutedState(next)
    engineRef.current?.setCaptureEnabled(!next)
  }, [])

  const interrupt = useCallback(() => {
    if (disposedRef.current) return
    ignoreAudioRef.current = true
    abortRef.current?.abort()
    abortRef.current = null
    engineRef.current?.interruptPlayback()
    if (awaitingTurnRef.current && streamFinishedRef.current) {
      awaitingTurnRef.current = false
      recoverListeningRef.current()
    }
  }, [])

  const resume = useCallback(async () => {
    if (!sessionIdRef.current || disposedRef.current) return
    setError(null)
    if (awaitingTurnRef.current) {
      streamFinishedRef.current = true
      engineRef.current?.interruptPlayback()
      awaitingTurnRef.current = false
    }
    // A dead microphone (device unplugged, track ended) must be restarted
    // before listening can actually resume.
    if (captureFailedRef.current) {
      const engine = engineRef.current
      if (!engine) {
        captureFailedRef.current = false
      } else {
        try {
          await engine.startCapture(sendFrame)
          captureFailedRef.current = false
          engine.setCaptureEnabled(!mutedRef.current)
        } catch {
          captureFailedRef.current = true
          setError('Microphone capture could not be restarted.')
          setStatus('ERROR')
          return
        }
      }
    }
    recoverListeningRef.current()
  }, [sendFrame, setStatus])

  const confirmStagedFacts = useCallback(
    async (confirm: boolean) => {
      const currentSession = sessionIdRef.current
      const prompt = stagedPrompt
      if (!currentSession || !prompt) return
      try {
        const response = await deps.confirmTurn(currentSession, prompt.turnId, confirm)
        setStagedPrompt(null)
        addEntry({
          role: 'system',
          text: response.message,
          turnId: prompt.turnId,
          execution: response.execution,
        })
      } catch (err) {
        setError(describeError(err))
      }
    },
    [addEntry, deps, stagedPrompt],
  )

  useEffect(() => {
    return () => {
      disposedRef.current = true
      intentionalCloseRef.current = true
      clearPing()
      abortRef.current?.abort()
      const socket = socketRef.current
      socketRef.current = null
      if (socket) {
        try {
          socket.close(1000)
        } catch {
          // ignore
        }
      }
      const engine = engineRef.current
      engineRef.current = null
      if (engine) {
        void engine.dispose()
      }
    }
  }, [clearPing])

  return {
    status,
    error,
    entries,
    partial,
    sessionId,
    micPermission,
    muted,
    wsConnected,
    stagedPrompt,
    turnIndex,
    sttNotice,
    detectedLanguage,
    languageCode,
    start,
    stop,
    toggleMute,
    interrupt,
    resume,
    confirmStagedFacts,
    clearError: () => setError(null),
    clearSttNotice: () => setSttNotice(null),
  }
}
