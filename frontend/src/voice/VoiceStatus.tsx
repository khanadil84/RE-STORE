import type { MicPermission, VoiceStatus } from './useVoiceSession'

const STATUS_TONE: Record<VoiceStatus, 'accent' | 'warning' | 'success' | 'error' | 'neutral'> = {
  IDLE: 'neutral',
  CONNECTING: 'warning',
  LISTENING: 'accent',
  TRANSCRIBING: 'accent',
  PROCESSING: 'warning',
  SPEAKING: 'warning',
  RECONNECTING: 'warning',
  ERROR: 'error',
  ENDED: 'neutral',
}

const STATUS_LABEL: Record<VoiceStatus, string> = {
  IDLE: 'Idle',
  CONNECTING: 'Connecting',
  LISTENING: 'Listening',
  TRANSCRIBING: 'Transcribing',
  PROCESSING: 'Processing',
  SPEAKING: 'Speaking',
  RECONNECTING: 'Reconnecting',
  ERROR: 'Error',
  ENDED: 'Ended',
}

function Badge({
  label,
  className,
  dot,
}: {
  label: string
  className: string
  dot?: string
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[10px] font-semibold tracking-[0.08em] uppercase border rounded-[3px] font-mono-tech whitespace-nowrap ${className}`}
    >
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />}
      {label}
    </span>
  )
}

const PERMISSION_META: Record<MicPermission, { label: string; className: string }> = {
  unknown: { label: 'Mic: Not requested', className: 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]' },
  granted: { label: 'Mic: Granted', className: 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40' },
  denied: { label: 'Mic: Denied', className: 'bg-[#EF6461]/15 text-[#EF6461] border-[#EF6461]/40' },
  unavailable: {
    label: 'Mic: Unavailable',
    className: 'bg-[#EF6461]/15 text-[#EF6461] border-[#EF6461]/40',
  },
}

export function VoiceStatusPanel({
  status,
  wsConnected,
  micPermission,
  languageCode,
  missionTitle,
  sessionId,
  turnIndex,
  detectedLanguage = null,
  sttNotice = null,
}: {
  status: VoiceStatus
  wsConnected: boolean
  micPermission: MicPermission
  languageCode: string
  missionTitle: string | null
  sessionId: string | null
  turnIndex: number
  detectedLanguage?: string | null
  sttNotice?: string | null
}) {
  const tone = STATUS_TONE[status]
  const permission = PERMISSION_META[micPermission]
  const hasSession = Boolean(sessionId)

  return (
    <div
      className="flex flex-wrap items-center gap-2"
      data-testid="voice-status"
      data-status={status}
      data-ws={wsConnected ? 'connected' : 'disconnected'}
    >
      <Badge
        label={STATUS_LABEL[status]}
        className={
          tone === 'accent'
            ? 'bg-[#FF8A32]/15 text-[#FF8A32] border-[#FF8A32]/40'
            : tone === 'warning'
              ? 'bg-[#F5B942]/15 text-[#F5B942] border-[#F5B942]/40'
              : tone === 'success'
                ? 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40'
                : tone === 'error'
                  ? 'bg-[#EF6461]/15 text-[#EF6461] border-[#EF6461]/40'
                  : 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]'
        }
        dot={
          status === 'LISTENING' || status === 'TRANSCRIBING'
            ? 'bg-[#FF8A32]'
            : status === 'SPEAKING' || status === 'PROCESSING'
              ? 'bg-[#F5B942]'
              : status === 'ERROR'
                ? 'bg-[#EF6461]'
                : undefined
        }
      />
      <Badge
        label={hasSession && wsConnected ? 'STT Live' : hasSession ? 'STT Down' : 'STT Idle'}
        className={
          hasSession && wsConnected
            ? 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40'
            : 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]'
        }
        dot={hasSession && wsConnected ? 'bg-[#55B987]' : undefined}
      />
      <Badge
        label={permission.label}
        className={permission.className}
      />
      <Badge
        label={`Lang: ${languageCode}`}
        className="bg-[#303236] text-[#F5B942] border-[#F5B942]/40"
      />
      <Badge
        label={
          detectedLanguage
            ? `Heard: ${detectedLanguage}`
            : 'Heard: —'
        }
        className={
          detectedLanguage
            ? 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40'
            : 'bg-[#303236] text-[#8D8E92] border-[#45474B]'
        }
      />
      <Badge
        label={missionTitle ? `Mission: ${missionTitle}` : 'No mission'}
        className="bg-[#303236] text-[#B8B8B8] border-[#45474B]"
      />
      {hasSession && (
        <Badge
          label={`Turn ${turnIndex}`}
          className="bg-[#303236] text-[#FF8A32] border-[#FF8A32]/40"
        />
      )}
      {sttNotice && (
        <p
          className="w-full text-[11px] text-[#F5B942] leading-relaxed bg-[#F5B942]/10 border border-[#F5B942]/30 rounded-[3px] px-2.5 py-1.5"
          role="status"
          data-testid="voice-stt-notice"
        >
          {sttNotice}
        </p>
      )}
    </div>
  )
}
