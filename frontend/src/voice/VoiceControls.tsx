import type { ComponentType } from 'react'
import { Mic, MicOff, PhoneOff, Play, Square } from 'lucide-react'
import type { VoiceStatus } from './useVoiceSession'

function ControlButton({
  label,
  onClick,
  disabled = false,
  variant = 'secondary',
  icon: Icon,
  testId,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  variant?: 'primary' | 'secondary' | 'danger' | 'warning'
  icon: ComponentType<{ className?: string }>
  testId?: string
}) {
  const styles =
    variant === 'primary'
      ? 'bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] border-transparent'
      : variant === 'danger'
        ? 'bg-[#EF6461]/15 hover:bg-[#EF6461]/25 text-[#EF6461] border-[#EF6461]/50'
        : variant === 'warning'
          ? 'bg-[#F5B942]/15 hover:bg-[#F5B942]/25 text-[#F5B942] border-[#F5B942]/50'
          : 'bg-[#303236] hover:bg-[#383A3F] text-[#F5F2ED] border-[#45474B]'

  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      data-testid={testId}
      className={`inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-[4px] border text-xs font-semibold uppercase tracking-[0.06em] font-mono-tech transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${styles}`}
    >
      <Icon className="w-4 h-4 shrink-0" />
      {label}
    </button>
  )
}

export function VoiceControls({
  status,
  muted,
  hasMission,
  hasSession,
  onStart,
  onStop,
  onToggleMute,
  onInterrupt,
  onResume,
}: {
  status: VoiceStatus
  muted: boolean
  hasMission: boolean
  hasSession: boolean
  onStart: () => void
  onStop: () => void
  onToggleMute: () => void
  onInterrupt: () => void
  onResume: () => void
}) {
  const active =
    status === 'CONNECTING' ||
    status === 'LISTENING' ||
    status === 'TRANSCRIBING' ||
    status === 'PROCESSING' ||
    status === 'SPEAKING' ||
    status === 'RECONNECTING'
  const speaking = status === 'SPEAKING' || status === 'PROCESSING'
  const canInterrupt = hasSession && (speaking || status === 'TRANSCRIBING')
  const canResume = status === 'ERROR' && hasSession

  return (
    <div className="flex flex-wrap items-center gap-2.5" data-testid="voice-controls">
      {active ? (
        <ControlButton
          label="End Conversation"
          onClick={onStop}
          variant="danger"
          icon={Square}
          testId="voice-end"
        />
      ) : (
        <ControlButton
          label={canResume ? 'Resume Session' : 'Start Conversation'}
          onClick={canResume ? onResume : onStart}
          variant="primary"
          icon={canResume ? Play : Mic}
          disabled={!hasMission && !canResume}
          testId="voice-start"
        />
      )}

      <ControlButton
        label={muted ? 'Unmute' : 'Mute'}
        onClick={onToggleMute}
        disabled={!active}
        icon={muted ? MicOff : Mic}
        testId="voice-mute"
      />

      <ControlButton
        label="Interrupt"
        onClick={onInterrupt}
        disabled={!canInterrupt}
        variant="warning"
        icon={PhoneOff}
        testId="voice-interrupt"
      />
    </div>
  )
}
