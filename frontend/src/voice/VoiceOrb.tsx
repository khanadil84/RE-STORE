import type { VoiceStatus } from './useVoiceSession'

const STATUS_META: Record<
  VoiceStatus,
  { label: string; ring: string; core: string; text: string }
> = {
  IDLE: {
    label: 'Standby',
    ring: 'border-[#45474B]',
    core: 'bg-[#383A3F]',
    text: 'text-[#B8B8B8]',
  },
  CONNECTING: {
    label: 'Connecting',
    ring: 'border-[#F5B942]/60',
    core: 'bg-[#F5B942]/25',
    text: 'text-[#F5B942]',
  },
  LISTENING: {
    label: 'Listening',
    ring: 'border-[#FF8A32]/70',
    core: 'bg-[#FF8A32]/30',
    text: 'text-[#FF8A32]',
  },
  TRANSCRIBING: {
    label: 'Transcribing',
    ring: 'border-[#FF8A32]/70',
    core: 'bg-[#FF8A32]/40',
    text: 'text-[#FF8A32]',
  },
  PROCESSING: {
    label: 'Processing',
    ring: 'border-[#F5B942]/70',
    core: 'bg-[#F5B942]/30',
    text: 'text-[#F5B942]',
  },
  SPEAKING: {
    label: 'Speaking',
    ring: 'border-[#F5B942]/80',
    core: 'bg-[#F5B942]/40',
    text: 'text-[#F5B942]',
  },
  RECONNECTING: {
    label: 'Reconnecting',
    ring: 'border-[#F5B942]/60',
    core: 'bg-[#F5B942]/25',
    text: 'text-[#F5B942]',
  },
  ERROR: {
    label: 'Error',
    ring: 'border-[#EF6461]/70',
    core: 'bg-[#EF6461]/30',
    text: 'text-[#EF6461]',
  },
  ENDED: {
    label: 'Ended',
    ring: 'border-[#45474B]',
    core: 'bg-[#303236]',
    text: 'text-[#8D8E92]',
  },
}

export function VoiceOrb({
  status,
  muted = false,
  size = 176,
}: {
  status: VoiceStatus
  muted?: boolean
  size?: number
}) {
  const meta = STATUS_META[status]
  const showListenMotion = status === 'LISTENING' || status === 'TRANSCRIBING'
  const showSpeakMotion = status === 'SPEAKING'

  return (
    <div
      className="relative flex items-center justify-center"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`Voice status: ${meta.label}${muted ? ' (muted)' : ''}`}
      data-testid="voice-orb"
      data-status={status}
    >
      {showSpeakMotion && (
        <>
          <span
            className="absolute inset-0 rounded-full border-2 border-[#F5B942]/60 voice-orb-ripple"
            aria-hidden="true"
          />
          <span
            className="absolute inset-0 rounded-full border border-[#F5B942]/40 voice-orb-ripple-delayed"
            aria-hidden="true"
          />
        </>
      )}

      <span
        className={`absolute inset-3 rounded-full border-2 ${meta.ring} ${
          showListenMotion ? 'voice-orb-listen' : ''
        }`}
        aria-hidden="true"
      />

      <span
        className={`absolute inset-7 rounded-full ${meta.core} border border-[#45474B]/60 ${
          showSpeakMotion ? 'voice-orb-speak' : ''
        } flex items-center justify-center`}
        aria-hidden="true"
      >
        <span className={`font-mono-tech text-[11px] font-semibold uppercase tracking-[0.18em] ${meta.text}`}>
          {muted && status !== 'IDLE' && status !== 'ENDED' ? 'Muted' : meta.label}
        </span>
      </span>

      <span
        className={`absolute inset-0 rounded-full border ${
          status === 'ERROR' ? 'border-[#EF6461]/40' : 'border-[#45474B]/40'
        }`}
        aria-hidden="true"
      />
    </div>
  )
}
