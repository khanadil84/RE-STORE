import { useEffect, useMemo, useRef, useState } from 'react'
import { Eraser, Languages, Mic, Network, ShieldAlert } from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { Panel, SafetyCallout, SectionHeader, StatusBadge } from '../components/ui/Primitives'
import {
  buildVoiceHouseholdContext,
  clearHouseholdInfo,
  loadHouseholdInfo,
} from '../voice/householdDraft'
import { ConversationIntelligencePanel } from '../voice/ConversationIntelligencePanel'
import { VoiceControls } from '../voice/VoiceControls'
import { VoiceOrb } from '../voice/VoiceOrb'
import { VoiceStatusPanel } from '../voice/VoiceStatus'
import { VoiceTranscript } from '../voice/VoiceTranscript'
import { useVoiceSession } from '../voice/useVoiceSession'
import { HOUSEHOLD_INFO_FIELDS } from '../components/modals/HouseholdInfoModal'

const LANGUAGE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'hi-IN', label: 'हिन्दी · Hindi (default)' },
  { value: 'en-IN', label: 'English · en-IN' },
  { value: 'auto', label: 'Auto-detect · Hinglish' },
]

export function VoiceRecoveryView() {
  const { missions, activeMissionId, activeMission, setActiveMissionId } = useRestore()

  const [languageCode, setLanguageCode] = useState('hi-IN')
  const [draftVersion, setDraftVersion] = useState(0)

  const householdDraft = useMemo(() => {
    if (!activeMissionId) return null
    void draftVersion
    return loadHouseholdInfo(activeMissionId)
  }, [activeMissionId, draftVersion])

  const householdContext = useMemo(
    () => (householdDraft ? buildVoiceHouseholdContext(householdDraft) : null),
    [householdDraft],
  )

  const {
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
    start,
    stop,
    toggleMute,
    interrupt,
    resume,
    confirmStagedFacts,
  } = useVoiceSession({
    missionId: activeMissionId,
    languageCode,
    householdContext,
  })

  const [intelRefresh, setIntelRefresh] = useState(0)
  const lastTurnRef = useRef(0)
  useEffect(() => {
    if (turnIndex !== lastTurnRef.current) {
      lastTurnRef.current = turnIndex
      setIntelRefresh((prev) => prev + 1)
    }
  }, [turnIndex])
  useEffect(() => {
    if (status === 'ENDED') setIntelRefresh((prev) => prev + 1)
  }, [status])

  const draftFields = HOUSEHOLD_INFO_FIELDS.map((field) => ({
    label: field.label,
    value: (householdDraft?.[field.key] || '').trim(),
  })).filter((field) => field.value)
  const draftHasContent = draftFields.length > 0

  const handleClearDraft = () => {
    if (!activeMissionId) return
    clearHouseholdInfo(activeMissionId)
    setDraftVersion((prev) => prev + 1)
  }

  const busy =
    status === 'CONNECTING' ||
    status === 'LISTENING' ||
    status === 'TRANSCRIBING' ||
    status === 'PROCESSING' ||
    status === 'SPEAKING' ||
    status === 'RECONNECTING'

  return (
    <div className="space-y-6" data-testid="voice-recovery-view">
      <SectionHeader
        eyebrow="Voice Operator"
        title="VOICE RECOVERY"
        description="Real-time Hindi and Hinglish voice conversation with the RE:STORE recovery operator. Audio is processed live and never stored — only session transcripts are kept, and sensitive data is refused automatically."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-2 px-3 py-2 bg-[#303236] border border-[#45474B] rounded-[4px]">
              <Languages className="w-3.5 h-3.5 text-[#F5B942]" />
              <label htmlFor="voice-language" className="sr-only">
                Conversation language
              </label>
              <select
                id="voice-language"
                value={languageCode}
                onChange={(event) => setLanguageCode(event.target.value)}
                disabled={busy}
                className="bg-transparent text-xs text-[#F5F2ED] outline-none cursor-pointer disabled:cursor-not-allowed"
                data-testid="voice-language-select"
              >
                {LANGUAGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value} className="bg-[#26282B]">
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2 px-3 py-2 bg-[#303236] border border-[#45474B] rounded-[4px] max-w-[320px]">
              <Mic className="w-3.5 h-3.5 text-[#FF8A32] shrink-0" />
              <label htmlFor="voice-mission" className="sr-only">
                Mission for voice session
              </label>
              <select
                id="voice-mission"
                value={activeMissionId ?? ''}
                onChange={(event) => setActiveMissionId(event.target.value)}
                disabled={busy || missions.length === 0}
                className="bg-transparent text-xs text-[#F5F2ED] outline-none cursor-pointer truncate disabled:cursor-not-allowed"
                data-testid="voice-mission-select"
              >
                {missions.length === 0 && <option value="">No missions yet</option>}
                {missions.map((mission) => (
                  <option key={mission.id} value={mission.id} className="bg-[#26282B]">
                    {mission.title}
                  </option>
                ))}
              </select>
            </div>
          </div>
        }
      />

      <SafetyCallout title="Voice safety gates remain active" tone="accent">
        Voice commands can prepare recovery tasks or approval requests, but nothing is submitted,
        applied for, or approved by voice alone. Sensitive data (OTP, passwords, PINs, card
        numbers) is refused automatically, and document processing still requires explicit consent
        in the Evidence Vault.
      </SafetyCallout>

      <div className="grid grid-cols-1 xl:grid-cols-[380px_minmax(0,1fr)] gap-5 items-stretch">
        <Panel className="p-5 flex flex-col" elevated>
          <div className="flex flex-col items-center text-center gap-4 flex-1">
            <VoiceOrb status={status} muted={muted} />

            <VoiceStatusPanel
              status={status}
              wsConnected={wsConnected}
              micPermission={micPermission}
              languageCode={languageCode}
              missionTitle={activeMission?.title ?? null}
              sessionId={sessionId}
              turnIndex={turnIndex}
              detectedLanguage={detectedLanguage}
              sttNotice={sttNotice}
            />

            <VoiceControls
              status={status}
              muted={muted}
              hasMission={Boolean(activeMissionId)}
              hasSession={Boolean(sessionId)}
              onStart={() => void start()}
              onStop={() => void stop()}
              onToggleMute={toggleMute}
              onInterrupt={interrupt}
              onResume={resume}
            />

            {error && (
              <div
                className="w-full px-3.5 py-3 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-left"
                role="alert"
                data-testid="voice-error"
              >
                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] font-mono-tech text-[#EF6461] mb-1">
                  Voice operator error
                </div>
                <p className="text-xs text-[#F5F2ED]/90 leading-relaxed break-words">{error}</p>
                {sessionId && status === 'ERROR' && (
                  <button
                    type="button"
                    onClick={resume}
                    className="mt-2 px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.06em] bg-[#303236] hover:bg-[#383A3F] text-[#F5F2ED] border border-[#45474B] rounded-[3px] cursor-pointer"
                    data-testid="voice-resume"
                  >
                    Resume listening
                  </button>
                )}
              </div>
            )}

            <div className="w-full text-[11px] text-[#8D8E92] leading-relaxed border-t border-[#45474B] pt-3.5">
              {status === 'IDLE' && 'Select a mission, then start the conversation to grant microphone access.'}
              {status === 'CONNECTING' && 'Requesting microphone and opening the realtime session…'}
              {status === 'LISTENING' && 'Listening — speak in Hindi or Hinglish. Say “stop” in conversation to end anytime.'}
              {status === 'TRANSCRIBING' && 'Transcribing your words…'}
              {status === 'PROCESSING' && 'The operator is preparing a response. No external action runs without approval.'}
              {status === 'SPEAKING' && 'Assistant is speaking — press Interrupt to talk over it.'}
              {status === 'RECONNECTING' && 'Reconnecting to realtime transcription…'}
              {status === 'ERROR' && 'Resolve the error above, or start a fresh conversation.'}
              {status === 'ENDED' && 'Session ended. Microphone capture has been released.'}
            </div>
          </div>
        </Panel>

        <Panel className="flex flex-col min-h-[520px] max-h-[70vh]" elevated>
          <VoiceTranscript
            entries={entries}
            partial={partial}
            busy={status === 'PROCESSING' || status === 'CONNECTING'}
            stagedPrompt={stagedPrompt}
            onConfirmFacts={(confirm) => void confirmStagedFacts(confirm)}
          />
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Panel className="p-5">
          <div className="flex items-start justify-between gap-3 mb-3.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="w-8 h-8 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center shrink-0">
                <Network className="w-4 h-4 text-[#F5B942]" />
              </span>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                    Household Profile Draft
                  </h3>
                  <StatusBadge label="Local Draft" tone="warning" dot />
                </div>
                <p className="text-[11px] text-[#8D8E92] mt-0.5">
                  Browser localStorage only · never backend-confirmed · never verified
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={handleClearDraft}
              disabled={!draftHasContent}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.06em] bg-[#303236] hover:bg-[#383A3F] text-[#B8B8B8] border border-[#45474B] rounded-[3px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shrink-0"
              data-testid="voice-clear-draft"
            >
              <Eraser className="w-3.5 h-3.5" />
              Clear draft
            </button>
          </div>

          {!draftHasContent ? (
            <p className="text-xs text-[#8D8E92] leading-relaxed">
              No local draft saved for this mission. Add household details in Household Twin — they
              stay in this browser and are only shared with the voice operator as unconfirmed
              context.
            </p>
          ) : (
            <dl className="space-y-2">
              {draftFields.map((field) => (
                <div key={field.label} className="flex gap-3 text-xs">
                  <dt className="text-[#8D8E92] w-40 shrink-0">{field.label}</dt>
                  <dd className="text-[#F5F2ED] break-words min-w-0">{field.value}</dd>
                </div>
              ))}
            </dl>
          )}

          <p className="mt-3.5 pt-3 border-t border-[#45474B] text-[11px] text-[#5A5C61] leading-relaxed">
            No audio recordings, transcripts, API keys, or credentials are written to localStorage
            by this module.
          </p>
        </Panel>

        <Panel className="p-5">
          <div className="flex items-center gap-2.5 mb-3.5">
            <span className="w-8 h-8 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center shrink-0">
              <ShieldAlert className="w-4 h-4 text-[#FF8A32]" />
            </span>
            <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
              How voice turns work
            </h3>
          </div>
          <ol className="space-y-2.5 text-xs text-[#B8B8B8] leading-relaxed list-decimal pl-4.5 marker:text-[#FF8A32] marker:font-mono-tech">
            <li>
              Your microphone streams live audio to the Saaras realtime transcriber through the
              backend relay — raw audio is never stored.
            </li>
            <li>
              Each finalized transcript becomes one conversation turn answered by the Sarvam LLM
              under the recovery safety prompt.
            </li>
            <li>
              The reply is spoken back with Bulbul TTS audio streamed straight to your speakers —
              interrupt anytime to take the floor back.
            </li>
            <li>
              Tasks and approval requests are prepared as{' '}
              <span className="text-[#F5B942] font-mono-tech">NOT_EXECUTED</span> records until a
              human approves them in the Approval Center.
            </li>
          </ol>
        </Panel>
      </div>

      <ConversationIntelligencePanel
        missionId={activeMissionId}
        refreshToken={intelRefresh}
      />
    </div>
  )
}
