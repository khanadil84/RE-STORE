import { useEffect, useRef } from 'react'
import { CheckCircle2, Info, Mic, Sparkles, XCircle } from 'lucide-react'
import type { StagedFactsPrompt, VoiceEntry } from './useVoiceSession'

function EntryRow({ entry }: { entry: VoiceEntry }) {
  if (entry.role === 'system') {
    return (
      <div
        className="flex items-start gap-2.5 px-3.5 py-2.5 bg-[#26282B] border border-[#45474B] rounded-[4px]"
        data-testid="voice-entry-system"
      >
        <Info className="w-3.5 h-3.5 text-[#F5B942] shrink-0 mt-0.5" />
        <div className="min-w-0">
          <p className="text-[12px] text-[#B8B8B8] leading-relaxed break-words">{entry.text}</p>
          <span className="mt-1 inline-block text-[9px] font-mono-tech uppercase tracking-[0.1em] text-[#5A5C61]">
            system · execution {entry.execution || 'NOT_EXECUTED'}
          </span>
        </div>
      </div>
    )
  }

  const isUser = entry.role === 'user'

  return (
    <div
      className={`flex items-start gap-2.5 px-3.5 py-3 rounded-[4px] border ${
        isUser
          ? 'bg-[#FF8A32]/8 border-[#FF8A32]/30'
          : 'bg-[#303236] border-[#45474B]'
      }`}
      data-testid={isUser ? 'voice-entry-user' : 'voice-entry-assistant'}
    >
      <span
        className={`w-6 h-6 rounded-[3px] flex items-center justify-center shrink-0 ${
          isUser ? 'bg-[#FF8A32]/20 text-[#FF8A32]' : 'bg-[#F5B942]/15 text-[#F5B942]'
        }`}
      >
        {isUser ? <Mic className="w-3.5 h-3.5" /> : <Sparkles className="w-3.5 h-3.5" />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 mb-1">
          <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.1em] text-[#8D8E92]">
            {isUser ? 'You' : 'RE:STORE Voice'}
          </span>
          {entry.tool && (
            <span
              className={`px-1.5 py-0.5 text-[9px] font-mono-tech uppercase tracking-[0.06em] border rounded-[2px] ${
                entry.tool.status === 'executed'
                  ? 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40'
                  : entry.tool.status === 'requires_confirmation'
                    ? 'bg-[#F5B942]/15 text-[#F5B942] border-[#F5B942]/40'
                    : 'bg-[#EF6461]/15 text-[#EF6461] border-[#EF6461]/40'
              }`}
            >
              {entry.tool.name} · {entry.tool.status}
            </span>
          )}
          {entry.riskFlags && entry.riskFlags.length > 0 && (
            <span className="px-1.5 py-0.5 text-[9px] font-mono-tech uppercase tracking-[0.06em] bg-[#EF6461]/15 text-[#EF6461] border border-[#EF6461]/40 rounded-[2px]">
              {entry.riskFlags.join(', ')}
            </span>
          )}
        </div>
        <p className="text-sm text-[#F5F2ED] leading-relaxed break-words whitespace-pre-wrap">
          {entry.text || '—'}
        </p>
        {entry.execution && entry.execution !== 'NOT_EXECUTED' && (
          <p className="mt-1 text-[10px] font-mono-tech uppercase text-[#F5B942]">
            execution: {entry.execution}
          </p>
        )}
      </div>
    </div>
  )
}

export function VoiceTranscript({
  entries,
  partial,
  busy,
  stagedPrompt,
  onConfirmFacts,
}: {
  entries: VoiceEntry[]
  partial: string
  busy: boolean
  stagedPrompt: StagedFactsPrompt | null
  onConfirmFacts: (confirm: boolean) => void
}) {
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const node = scrollRef.current
    if (node) node.scrollTop = node.scrollHeight
  }, [entries, partial])

  return (
    <div className="flex flex-col h-full min-h-0" data-testid="voice-transcript">
      <div className="flex items-center justify-between px-4 py-3 border-b border-[#45474B] bg-[#26282B] shrink-0">
        <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.14em] text-[#8D8E92]">
          Live Transcript
        </span>
        <span className="text-[10px] font-mono-tech text-[#5A5C61]">
          {entries.length} message{entries.length === 1 ? '' : 's'}
        </span>
      </div>

      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto px-4 py-4 space-y-3 min-h-0"
        aria-live="polite"
      >
        {entries.length === 0 && !partial && (
          <div className="text-center py-8">
            <p className="text-sm text-[#8D8E92]">No conversation yet.</p>
            <p className="mt-1.5 text-xs text-[#5A5C61] leading-relaxed max-w-sm mx-auto">
              Start a conversation and speak in Hindi or Hinglish. Your words appear here as the
              operator listens.
            </p>
          </div>
        )}

        {entries.map((entry) => (
          <EntryRow key={entry.id} entry={entry} />
        ))}

        {partial && (
          <div
            className="flex items-start gap-2.5 px-3.5 py-3 rounded-[4px] border border-dashed border-[#FF8A32]/50 bg-[#FF8A32]/5"
            data-testid="voice-partial"
          >
            <span className="w-6 h-6 rounded-[3px] flex items-center justify-center shrink-0 bg-[#FF8A32]/20 text-[#FF8A32]">
              <Mic className="w-3.5 h-3.5 animate-pulse" />
            </span>
            <div className="min-w-0 flex-1">
              <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.1em] text-[#FF8A32]">
                Hearing you…
              </span>
              <p className="mt-1 text-sm text-[#F5F2ED]/90 leading-relaxed break-words">
                {partial}
              </p>
            </div>
          </div>
        )}

        {busy && !partial && (
          <div className="flex items-center gap-2 px-1 text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#F5B942]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#F5B942] animate-pulse" />
            Operator is processing…
          </div>
        )}
      </div>

      {stagedPrompt && (
        <div
          className="border-t border-[#F5B942]/40 bg-[#F5B942]/10 px-4 py-3.5 shrink-0"
          data-testid="voice-staged-prompt"
        >
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="w-4 h-4 text-[#F5B942] shrink-0 mt-0.5" />
            <div className="min-w-0 flex-1">
              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] font-mono-tech text-[#F5B942]">
                Confirm local household facts
              </div>
              <p className="mt-1 text-[11px] text-[#B8B8B8] leading-snug">
                Nothing is stored until you confirm. Spoken words alone never save data.
              </p>
              <ul className="mt-2 space-y-1">
                {stagedPrompt.facts.map((fact) => (
                  <li key={fact.key} className="text-xs text-[#F5F2ED] break-words">
                    <span className="text-[#8D8E92]">{fact.key}:</span> {fact.value}
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onConfirmFacts(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.05em] bg-[#55B987] hover:bg-[#63C996] text-[#202124] rounded-[3px] cursor-pointer"
                  data-testid="voice-confirm-facts"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Confirm & Store
                </button>
                <button
                  type="button"
                  onClick={() => onConfirmFacts(false)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.05em] bg-[#303236] hover:bg-[#383A3F] text-[#B8B8B8] border border-[#45474B] rounded-[3px] cursor-pointer"
                  data-testid="voice-discard-facts"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Discard
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
