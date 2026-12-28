import { useCallback, useEffect, useState, type ReactNode } from 'react'
import {
  Brain,
  CheckCircle2,
  ClipboardList,
  FileSearch,
  Languages,
  RefreshCw,
  ShieldQuestion,
  TriangleAlert,
} from 'lucide-react'
import { api } from '../lib/api'
import { formatShortDate } from '../lib/format'
import type { ConversationIntelligence, ConversationProvenance } from '../types/restore'
import { Panel, SafetyCallout, Spinner, StatusBadge } from '../components/ui/Primitives'

const PROVENANCE_STYLE: Record<string, { label: string; className: string }> = {
  USER_STATED: {
    label: 'User stated',
    className: 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40',
  },
  AI_INFERRED: {
    label: 'AI inferred',
    className: 'bg-[#F5B942]/15 text-[#F5B942] border-[#F5B942]/40',
  },
  EVIDENCE_SUPPORTED: {
    label: 'Evidence',
    className: 'bg-[#6AA7FF]/15 text-[#6AA7FF] border-[#6AA7FF]/40',
  },
  UNKNOWN: {
    label: 'Unknown',
    className: 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]',
  },
}

function provenanceStyle(provenance: ConversationProvenance) {
  return (
    PROVENANCE_STYLE[provenance] ?? {
      label: String(provenance || 'Unknown').replace(/_/g, ' ').toLowerCase(),
      className: 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]',
    }
  )
}

function SubHeading({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center gap-2 mb-2.5">
      <span className="w-6 h-6 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center shrink-0">
        {icon}
      </span>
      <h4 className="font-display text-xs font-semibold uppercase tracking-[0.05em] text-[#F5F2ED]">
        {children}
      </h4>
    </div>
  )
}

export function ConversationIntelligencePanel({
  missionId,
  refreshToken = 0,
}: {
  missionId: string | null
  refreshToken?: number
}) {
  const [data, setData] = useState<ConversationIntelligence | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!missionId) {
      setData(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const response = await api.getConversationIntelligence(missionId)
      setData(response)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load conversation intelligence.')
    } finally {
      setLoading(false)
    }
  }, [missionId])

  useEffect(() => {
    void load()
  }, [load, refreshToken])

  if (!missionId) {
    return (
      <div data-testid="conversation-intelligence-panel">
        <Panel className="p-5">
          <p className="text-xs text-[#8D8E92]">
            Select a mission to view conversation memory, recovery tasks, evidence gaps and
            approval status.
          </p>
        </Panel>
      </div>
    )
  }

  const facts = data?.memory.facts ?? []
  const byStatus = data?.recovery_tasks.by_status ?? {}
  const planTasks = data?.recovery_plan.tasks ?? []
  const pendingApprovals = data?.approvals.pending ?? []
  const missingEvidence = data?.evidence.missing ?? []
  const availableEvidence = data?.evidence.available ?? []
  const legend = data?.memory.provenance_legend ?? {}

  return (
    <Panel className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="flex items-start gap-2.5 min-w-0">
          <span className="w-8 h-8 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center shrink-0">
            <Brain className="w-4 h-4 text-[#FF8A32]" />
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                Conversation Intelligence
              </h3>
              {data && (
                <StatusBadge
                  label={`${data.memory.fact_count} FACTS`}
                  tone={data.memory.fact_count > 0 ? 'accent' : 'neutral'}
                  dot
                />
              )}
              {data && (
                <StatusBadge
                  label={`${data.recovery_tasks.total} TASKS`}
                  tone="neutral"
                  dot
                />
              )}
              {data && (
                <StatusBadge
                  label={`${pendingApprovals.length} PENDING`}
                  tone={pendingApprovals.length > 0 ? 'warning' : 'success'}
                  dot
                />
              )}
            </div>
            <p className="text-[11px] text-[#8D8E92] mt-0.5">
              {data
                ? data.memory.summary
                : 'Memory, tasks, evidence and approvals for this mission.'}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-[0.06em] bg-[#303236] hover:bg-[#383A3F] disabled:opacity-50 text-[#B8B8B8] border border-[#45474B] rounded-[3px] cursor-pointer disabled:cursor-not-allowed shrink-0"
          data-testid="intel-refresh"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {loading && !data && (
        <div className="py-6 flex justify-center">
          <Spinner label="Loading intelligence…" />
        </div>
      )}

      {error && (
        <div
          className="mb-4 px-3.5 py-3 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]"
          role="alert"
          data-testid="intel-error"
        >
          {error}
        </div>
      )}

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-6 gap-y-5">
          {/* Conversation memory + provenance */}
          <section data-testid="intel-memory">
            <SubHeading icon={<Brain className="w-3.5 h-3.5 text-[#FF8A32]" />}>
              Household facts &amp; provenance
            </SubHeading>
            {facts.length === 0 ? (
              <p className="text-xs text-[#8D8E92]">
                No facts recorded yet. Facts appear here as the household speaks.
              </p>
            ) : (
              <ul className="space-y-2">
                {facts.map((fact) => {
                  const style = provenanceStyle(fact.provenance)
                  const legendText = legend[fact.provenance]
                  return (
                    <li
                      key={`${fact.fact_key}-${fact.fact_value}`}
                      className="flex items-start justify-between gap-3 text-xs border-b border-[#45474B]/50 pb-1.5"
                    >
                      <div className="min-w-0">
                        <span className="text-[#8D8E92] font-mono-tech uppercase text-[10px] mr-2">
                          {fact.fact_key.replace(/_/g, ' ')}
                        </span>
                        <span className="text-[#F5F2ED] break-words">{fact.fact_value}</span>
                      </div>
                      <span
                        className={`inline-flex items-center px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] border rounded-[3px] font-mono-tech shrink-0 ${style.className}`}
                        title={legendText}
                      >
                        {style.label}
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}

            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {Object.entries(data.memory.by_provenance)
                .filter(([, count]) => count > 0)
                .map(([provenance, count]) => {
                  const style = provenanceStyle(provenance)
                  return (
                    <span
                      key={provenance}
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] border rounded-[3px] font-mono-tech ${style.className}`}
                    >
                      {style.label}: {count}
                    </span>
                  )
                })}
            </div>

            <div className="mt-3 pt-2.5 border-t border-[#45474B] space-y-1.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-[#8D8E92]">Questions answered</span>
                <span className="text-[#55B987] font-mono-tech">
                  {data.questions.answered.length}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-[#8D8E92]">Questions open</span>
                <span className="text-[#F5B942] font-mono-tech">
                  {data.questions.open.length}
                </span>
              </div>
              {data.questions.missing_topics.length > 0 && (
                <div className="text-[11px] text-[#B8B8B8]">
                  Still missing:{' '}
                  {data.questions.missing_topics.map((topic) => topic.label).join(' · ')}
                </div>
              )}
            </div>
          </section>

          {/* Recovery tasks + plan */}
          <section data-testid="intel-tasks">
            <SubHeading icon={<ClipboardList className="w-3.5 h-3.5 text-[#F5B942]" />}>
              Recovery task progress
            </SubHeading>

            <div className="flex flex-wrap gap-1.5 mb-2.5">
              {Object.entries(byStatus).map(([status, count]) => (
                <StatusBadge key={status} label={`${status}: ${count}`} tone="neutral" dot />
              ))}
              {data.recovery_tasks.approval_required > 0 && (
                <StatusBadge
                  label={`${data.recovery_tasks.approval_required} approval-gated`}
                  tone="warning"
                  dot
                />
              )}
            </div>

            {data.recovery_tasks.tasks.length === 0 && planTasks.length === 0 && (
              <p className="text-xs text-[#8D8E92]">
                No recovery tasks yet. Generate the autonomous plan to get an ordered task list.
              </p>
            )}

            {data.recovery_tasks.tasks.length > 0 && (
              <ul className="space-y-1.5 mb-3">
                {data.recovery_tasks.tasks.map((task) => (
                  <li
                    key={task.id}
                    className="flex items-start justify-between gap-2 text-xs border-b border-[#45474B]/50 pb-1.5"
                  >
                    <span className="text-[#F5F2ED] min-w-0 break-words">{task.title}</span>
                    <span className="flex items-center gap-1.5 shrink-0">
                      {task.approval_required && (
                        <span className="text-[9px] font-mono-tech uppercase text-[#F5B942] border border-[#F5B942]/40 rounded-[3px] px-1 py-px">
                          approval
                        </span>
                      )}
                      <span className="text-[9px] font-mono-tech uppercase text-[#8D8E92]">
                        {task.status}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}

            {planTasks.length > 0 && (
              <div className="pt-2.5 border-t border-[#45474B]">
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-mono-tech uppercase tracking-[0.06em] text-[#8D8E92]">
                    Autonomous plan · {data.recovery_plan.plan_version}
                  </span>
                  <span className="text-[10px] font-mono-tech text-[#5A5C61]">
                    {data.recovery_plan.created_at
                      ? formatShortDate(data.recovery_plan.created_at)
                      : ''}
                  </span>
                </div>
                <ol className="space-y-1.5">
                  {planTasks.map((task) => (
                    <li key={task.id} className="flex items-start gap-2 text-xs">
                      <span className="text-[10px] font-mono-tech text-[#FF8A32] w-4 shrink-0 pt-0.5">
                        {task.order ?? '–'}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="text-[#F5F2ED] break-words">{task.title}</span>
                        <span className="flex flex-wrap items-center gap-1.5 mt-0.5">
                          <span className="text-[9px] font-mono-tech uppercase text-[#8D8E92]">
                            {task.status ?? 'pending'}
                          </span>
                          <span className="text-[9px] font-mono-tech uppercase text-[#5A5C61]">
                            {task.execution ?? 'NOT_EXECUTED'}
                          </span>
                          {task.approval_required && (
                            <span className="text-[9px] font-mono-tech uppercase text-[#F5B942] border border-[#F5B942]/40 rounded-[3px] px-1">
                              human approval
                            </span>
                          )}
                        </span>
                      </span>
                    </li>
                  ))}
                </ol>
                {data.recovery_plan.official_procedures_to_verify &&
                  data.recovery_plan.official_procedures_to_verify.length > 0 && (
                    <p className="mt-2 text-[11px] text-[#F5B942] flex items-start gap-1.5">
                      <TriangleAlert className="w-3.5 h-3.5 shrink-0 mt-px" />
                      {data.recovery_plan.official_procedures_to_verify.length} official
                      procedure(s) marked TO_VERIFY — none submitted, none invented.
                    </p>
                  )}
              </div>
            )}
          </section>

          {/* Evidence */}
          <section data-testid="intel-evidence">
            <SubHeading icon={<FileSearch className="w-3.5 h-3.5 text-[#55B987]" />}>
              Available &amp; missing evidence
            </SubHeading>
            <div className="space-y-2.5">
              <div>
                <div className="flex items-center justify-between text-[11px] mb-1">
                  <span className="text-[#8D8E92]">Available in vault</span>
                  <span className="text-[#55B987] font-mono-tech">
                    {data.evidence.available_count}
                  </span>
                </div>
                {availableEvidence.length === 0 ? (
                  <p className="text-[11px] text-[#5A5C61]">No evidence uploaded yet.</p>
                ) : (
                  <ul className="space-y-1">
                    {availableEvidence.map((ev) => (
                      <li key={String(ev.id)} className="flex items-center justify-between gap-2 text-xs">
                        <span className="text-[#F5F2ED] truncate">
                          {String(ev.original_filename ?? ev.filename ?? 'file')}
                        </span>
                        <span className="text-[9px] font-mono-tech uppercase text-[#8D8E92] shrink-0">
                          {String(ev.verification_status ?? 'unverified')}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="pt-2.5 border-t border-[#45474B]">
                <div className="flex items-center justify-between text-[11px] mb-1">
                  <span className="text-[#8D8E92]">Missing / required</span>
                  <span className="text-[#F5B942] font-mono-tech">
                    {data.evidence.missing_count}
                  </span>
                </div>
                {missingEvidence.length === 0 ? (
                  <p className="text-[11px] text-[#5A5C61]">
                    No known evidence gaps recorded.
                  </p>
                ) : (
                  <ul className="space-y-1">
                    {missingEvidence.map((item, index) => (
                      <li
                        key={`${String(item.name ?? item.document ?? 'doc')}-${index}`}
                        className="flex items-center justify-between gap-2 text-xs"
                      >
                        <span className="text-[#F5F2ED] truncate">
                          {String(item.name ?? item.document ?? 'unknown document')}
                        </span>
                        <span className="text-[9px] font-mono-tech uppercase text-[#F5B942] shrink-0">
                          {String(item.evidence_status ?? item.status ?? 'missing')}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </section>

          {/* Approvals + language */}
          <section data-testid="intel-approvals">
            <SubHeading icon={<ShieldQuestion className="w-3.5 h-3.5 text-[#EF6461]" />}>
              Approval status
            </SubHeading>
            {pendingApprovals.length === 0 ? (
              <p className="text-xs text-[#8D8E92]">No approval requests awaiting review.</p>
            ) : (
              <ul className="space-y-1.5 mb-3">
                {pendingApprovals.map((approval) => (
                  <li
                    key={approval.id}
                    className="text-xs border-b border-[#45474B]/50 pb-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[#F5F2ED] min-w-0 break-words">
                        {approval.action}
                      </span>
                      <StatusBadge label="PENDING" tone="warning" dot />
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mt-1 text-[10px] font-mono-tech text-[#8D8E92]">
                      <span>{formatShortDate(approval.requested_at)}</span>
                      {approval.task_title && (
                        <span className="text-[#F5B942]">task: {approval.task_title}</span>
                      )}
                      <span className="text-[#5A5C61]">NOT_EXECUTED</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-[#8D8E92] flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-[#55B987]" />
                Decided
              </span>
              <span className="text-[#F5F2ED] font-mono-tech">
                {data.approvals.decided_count}
              </span>
            </div>

            <div className="mt-3 pt-2.5 border-t border-[#45474B]">
              <SubHeading icon={<Languages className="w-3.5 h-3.5 text-[#6AA7FF]" />}>
                Conversation language
              </SubHeading>
              <div className="flex flex-wrap gap-1.5">
                <span className="inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono-tech uppercase border border-[#45474B] rounded-[3px] text-[#B8B8B8] bg-[#303236]">
                  session: {data.language.session_language ?? 'none'}
                </span>
                <span className="inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono-tech uppercase border border-[#6AA7FF]/40 rounded-[3px] text-[#6AA7FF] bg-[#6AA7FF]/10">
                  heard: {data.language.detected_language ?? 'unknown'}
                </span>
              </div>
            </div>
          </section>
        </div>
      )}

      <div className="mt-4 pt-3 border-t border-[#45474B]">
        <SafetyCallout title="AI-inferred is not verified" tone="warning">
          {data?.notice ??
            'AI-inferred facts are not verified. Nothing here has been submitted, applied for or approved.'}
        </SafetyCallout>
      </div>
    </Panel>
  )
}
