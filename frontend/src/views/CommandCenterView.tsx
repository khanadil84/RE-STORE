import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  Gauge,
  History,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { api } from '../lib/api'
import { formatShortDate, formatStatusLabel } from '../lib/format'
import {
  EmptyState,
  MetricTile,
  Panel,
  SectionHeader,
  Spinner,
  StatusBadge,
} from '../components/ui/Primitives'
import type { MissionOrchestrator, NavRoute } from '../types/restore'

export function CommandCenterContent({
  missionId,
  onNavigate,
}: {
  missionId: string | null
  onNavigate?: (route: NavRoute) => void
}) {
  const [data, setData] = useState<MissionOrchestrator | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    if (!missionId) return
    setLoading(true)
    setError(null)
    try {
      const response = await api.getOrchestrator(missionId)
      setData(response)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load orchestrator status')
    } finally {
      setLoading(false)
    }
  }, [missionId])

  useEffect(() => {
    void load()
  }, [load])

  if (!missionId) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Recovery Operations"
          title="Command Center"
          description="Central operations view for the recovery lifecycle, next recommended action, gaps and audit history."
        />
        <EmptyState
          icon={Gauge}
          title="No active mission selected"
          description="Select a recovery mission to open its command center."
        />
      </div>
    )
  }

  if (error) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Recovery Operations"
          title="Command Center"
          description="Central operations view for the recovery lifecycle, next recommended action, gaps and audit history."
        />
        <div
          data-testid="cc-error"
          className="p-5 bg-[#26282B] border border-[#EF6461]/50 rounded-[6px] flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-center gap-3 min-w-0">
            <AlertTriangle className="w-5 h-5 text-[#EF6461] shrink-0" />
            <span className="text-sm text-[#F5F2ED]">{error}</span>
          </div>
          <button
            type="button"
            onClick={() => void load()}
            className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
          >
            Retry
          </button>
        </div>
      </div>
    )
  }

  if (!data) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Recovery Operations"
          title="Command Center"
          description="Central operations view for the recovery lifecycle, next recommended action, gaps and audit history."
        />
        <Panel className="p-8 flex justify-center">
          <Spinner label="Loading orchestrator status" />
        </Panel>
      </div>
    )
  }

  const { lifecycle, progress, decision, priorities } = data
  const action = decision.recommended_action
  const events = [...data.recent_events].reverse()

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Recovery Operations"
        title="Command Center"
        description={`Lifecycle, next action and audit history for "${data.mission.title}" — one shared mission context across every RE:STORE module.`}
        actions={
          <>
            {priorities.emergency_mode && (
              <StatusBadge label="EMERGENCY" tone="error" dot />
            )}
            <StatusBadge label={lifecycle.label} tone="accent" dot />
            <button
              type="button"
              data-testid="cc-refresh"
              onClick={() => void load()}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold border border-[#45474B] hover:border-[#FF8A32] text-[#F5F2ED] rounded-[4px] cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </>
        }
      />

      {/* Operational metrics */}
      <div data-testid="cc-metrics" className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricTile
          label="Lifecycle Progress"
          value={`${progress.percent}%`}
          sublabel={`${lifecycle.label} · stage ${progress.stage_index + 1} of ${progress.stages_total}`}
          tone="accent"
          icon={Gauge}
        />
        <MetricTile
          label="Pending Approvals"
          value={data.pending_approvals.length}
          sublabel={`${data.decided_approvals_count} decided · nothing executes unapproved`}
          tone={data.pending_approvals.length > 0 ? 'warning' : 'neutral'}
          icon={ShieldAlert}
        />
        <MetricTile
          label="Blocked Tasks"
          value={data.blocked_tasks.length}
          sublabel={
            priorities.tasks.length > 0
              ? `${progress.tasks_completed}/${progress.tasks_total} tasks completed`
              : 'No recovery tasks defined yet'
          }
          tone={data.blocked_tasks.length > 0 ? 'error' : 'neutral'}
          icon={ClipboardList}
        />
        <MetricTile
          label="Verified Outcomes"
          value={data.verified_outcomes.length}
          sublabel={`${data.critical_missing_evidence.length} critical evidence gap(s)`}
          tone={data.verified_outcomes.length > 0 ? 'success' : 'neutral'}
          icon={CheckCircle2}
        />
      </div>

      {/* Mission lifecycle stepper */}
      <div data-testid="cc-lifecycle">
        <Panel className="p-5 overflow-x-auto">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
          <div className="text-[11px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8]">
            Mission Lifecycle
          </div>
          <div className="text-[11px] font-mono-tech text-[#8D8E92]">
            {progress.tasks_completed}/{progress.tasks_total} tasks completed
          </div>
        </div>

        <div className="min-w-[860px] grid grid-cols-10 gap-2">
          {lifecycle.stages.map((stage, idx) => (
            <div key={stage.id} className="relative">
              {idx < lifecycle.stages.length - 1 && (
                <div
                  className={`hidden sm:block absolute top-3.5 left-8 right-[-8px] h-[2px] ${
                    stage.status === 'completed' ? 'bg-[#FF8A32]' : 'bg-[#45474B]'
                  }`}
                />
              )}
              <div className="relative z-10 flex flex-col gap-1.5">
                <div
                  className={`w-7 h-7 rounded-[4px] border flex items-center justify-center text-[10px] font-mono-tech font-bold ${
                    stage.status === 'completed'
                      ? 'bg-[#FF8A32] border-[#FF8A32] text-[#202124]'
                      : stage.status === 'current'
                        ? 'bg-[#303236] border-[#FF8A32] text-[#FF8A32]'
                        : 'bg-[#26282B] border-[#45474B] text-[#8D8E92]'
                  }`}
                >
                  {String(stage.index + 1).padStart(2, '0')}
                </div>
                <div
                  className={`text-[10px] leading-tight ${
                    stage.status === 'current'
                      ? 'text-[#FF8A32] font-semibold'
                      : stage.status === 'completed'
                        ? 'text-[#F5F2ED]'
                        : 'text-[#8D8E92]'
                  }`}
                >
                  {stage.label}
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="mt-5 h-2 bg-[#202124] border border-[#45474B] rounded-[3px] overflow-hidden">
          <div
            className="h-full bg-[#FF8A32] transition-all"
            style={{ width: `${progress.percent}%` }}
          />
        </div>
        </Panel>
      </div>

      {/* Next recommended action — the single central decision */}
      <div data-testid="cc-next-action">
        <Panel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2">
            <Gauge className="w-4 h-4 text-[#FF8A32]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Next Recommended Action
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge
              label={`CONFIDENCE: ${decision.confidence.toUpperCase()}`}
              tone={
                decision.confidence === 'high'
                  ? 'success'
                  : decision.confidence === 'medium'
                    ? 'accent'
                    : 'neutral'
              }
            />
            {decision.requires_human_approval && (
              <StatusBadge label="HUMAN APPROVAL REQUIRED" tone="warning" dot />
            )}
          </div>
        </div>

        {action ? (
          <div className="p-4 bg-[#202124] border border-[#45474B] rounded-[4px]">
            <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#FF8A32]">
              {formatStatusLabel(action.type)}
              {action.category ? ` · ${formatStatusLabel(action.category)}` : ''}
            </div>
            <h3 className="mt-1.5 font-display text-base font-bold text-[#F5F2ED]">
              {action.label}
            </h3>
            <p className="mt-1.5 text-sm text-[#B8B8B8] leading-relaxed">{decision.reason}</p>
          </div>
        ) : (
          <p className="text-sm text-[#8D8E92]">No recommendation available yet.</p>
        )}

        <div className="mt-4 grid md:grid-cols-2 gap-4">
          <div>
            <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92] mb-2">
              Supporting Facts
            </div>
            {decision.supporting_facts.length === 0 ? (
              <p className="text-xs text-[#8D8E92]">No recorded facts support this action yet.</p>
            ) : (
              <ul className="space-y-1.5">
                {decision.supporting_facts.map((fact) => (
                  <li
                    key={`${fact.key}-${fact.value}`}
                    className="text-xs text-[#F5F2ED] bg-[#303236] border border-[#45474B] rounded-[3px] px-2.5 py-1.5"
                  >
                    <span className="font-mono-tech text-[#FF8A32] mr-2">{fact.key}</span>
                    {fact.value}
                    <span className="ml-2 text-[10px] text-[#8D8E92] font-mono-tech">
                      {formatStatusLabel(fact.provenance)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92] mb-2">
              Missing Information
            </div>
            {data.missing_information.length === 0 ? (
              <p className="text-xs text-[#8D8E92]">Nothing missing recorded.</p>
            ) : (
              <ul className="space-y-1.5">
                {data.missing_information.map((item) => (
                  <li
                    key={item}
                    className="text-xs text-[#F5F2ED] flex items-start gap-2"
                  >
                    <AlertTriangle className="w-3.5 h-3.5 text-[#F5B942] shrink-0 mt-0.5" />
                    {item}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {decision.evidence_references.length > 0 && (
          <div className="mt-4">
            <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92] mb-2">
              Evidence References
            </div>
            <div className="flex flex-wrap gap-2">
              {decision.evidence_references.map((ref) => (
                <span
                  key={ref.evidence_id}
                  className="text-[11px] font-mono-tech bg-[#303236] border border-[#45474B] rounded-[3px] px-2 py-1 text-[#B8B8B8]"
                >
                  {ref.filename || ref.evidence_id.slice(0, 8)} ·{' '}
                  {formatStatusLabel(ref.verification_status)}
                </span>
              ))}
            </div>
          </div>
        )}
        </Panel>
      </div>

      {/* Gaps, blockers, approvals, outcomes */}
      <div className="grid lg:grid-cols-2 gap-6">
        <div data-testid="cc-missing-evidence">
        <Panel className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <AlertTriangle className="w-4 h-4 text-[#F5B942]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Critical Missing Evidence
            </h2>
            <span className="ml-auto text-[10px] font-mono-tech text-[#8D8E92]">
              {data.critical_missing_evidence.length} gap(s)
            </span>
          </div>
          {data.critical_missing_evidence.length === 0 ? (
            <p className="text-xs text-[#8D8E92]">
              No evidence gaps recorded for this mission yet.
            </p>
          ) : (
            <ul className="space-y-2">
              {data.critical_missing_evidence.slice(0, 8).map((gap) => (
                <li
                  key={gap.name}
                  className="flex items-center justify-between gap-3 p-2.5 bg-[#202124] border border-[#45474B] rounded-[4px]"
                >
                  <span className="text-sm text-[#F5F2ED] truncate">{gap.name}</span>
                  <StatusBadge
                    label={formatStatusLabel(gap.evidence_status)}
                    tone={gap.evidence_status === 'available' ? 'success' : 'warning'}
                  />
                </li>
              ))}
            </ul>
          )}
        </Panel>
        </div>

        <div data-testid="cc-blocked">
        <Panel className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <ClipboardList className="w-4 h-4 text-[#EF6461]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Blocked Tasks
            </h2>
            <span className="ml-auto text-[10px] font-mono-tech text-[#8D8E92]">
              {data.blocked_tasks.length} blocked
            </span>
          </div>
          {data.blocked_tasks.length === 0 ? (
            <p className="text-xs text-[#8D8E92]">No blocked tasks — dependencies are clear.</p>
          ) : (
            <ul className="space-y-2">
              {data.blocked_tasks.map((task) => (
                <li
                  key={task.id}
                  className="p-2.5 bg-[#202124] border border-[#EF6461]/40 rounded-[4px]"
                >
                  <div className="text-sm text-[#F5F2ED]">{task.title}</div>
                  <div className="mt-1 text-[10px] font-mono-tech text-[#8D8E92]">
                    {formatStatusLabel(task.category)} · DEPENDS ON:{' '}
                    {task.depends_on.length > 0 ? task.depends_on.join(', ') : 'UNKNOWN'}
                  </div>
                </li>
              ))}
            </ul>
          )}

          <div className="mt-5 pt-4 border-t border-[#45474B]">
            <div className="flex items-center gap-2 mb-3">
              <ShieldAlert className="w-4 h-4 text-[#F5B942]" />
              <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                Pending Approvals
              </h3>
              <span className="ml-auto text-[10px] font-mono-tech text-[#8D8E92]">
                {data.pending_approvals.length} pending
              </span>
              {data.pending_approvals.length > 0 && onNavigate && (
                <button
                  type="button"
                  onClick={() => onNavigate('approval-center')}
                  className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.08em] text-[#FF8A32] hover:underline cursor-pointer"
                >
                  Open Approval Center →
                </button>
              )}
            </div>
            <div data-testid="cc-approvals">
              {data.pending_approvals.length === 0 ? (
                <p className="text-xs text-[#8D8E92]">No approvals waiting for a human decision.</p>
              ) : (
                <ul className="space-y-2">
                  {data.pending_approvals.map((approval) => (
                    <li
                      key={approval.id}
                      className="p-2.5 bg-[#202124] border border-[#F5B942]/40 rounded-[4px] flex items-start justify-between gap-3"
                    >
                      <div className="min-w-0">
                        <div className="text-sm text-[#F5F2ED]">{approval.action}</div>
                        <div className="mt-0.5 text-[10px] font-mono-tech text-[#8D8E92]">
                          REQUESTED {formatShortDate(approval.requested_at)}
                          {approval.task_title ? ` · TASK: ${approval.task_title}` : ''}
                        </div>
                      </div>
                      <StatusBadge label="PENDING" tone="warning" dot />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Panel>
        </div>
      </div>

      {/* Verified outcomes */}
      <div data-testid="cc-outcomes">
      <Panel className="p-5">
        <div className="flex items-center gap-2 mb-4">
          <CheckCircle2 className="w-4 h-4 text-[#55B987]" />
          <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
            Verified Outcomes
          </h2>
          <span className="ml-auto text-[10px] font-mono-tech text-[#8D8E92]">
            HUMAN-CONFIRMED ONLY
          </span>
        </div>
        {data.verified_outcomes.length === 0 ? (
          <p className="text-xs text-[#8D8E92]">
            No human-verified outcomes yet. Completed tasks alone never count as recovery.
          </p>
        ) : (
          <ul className="grid sm:grid-cols-2 gap-2">
            {data.verified_outcomes.map((outcome) => (
              <li
                key={`${outcome.type}-${outcome.claim_id || outcome.evidence_id}`}
                className="p-3 bg-[#202124] border border-[#55B987]/40 rounded-[4px]"
              >
                <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#55B987]">
                  {formatStatusLabel(outcome.type)}
                </div>
                <div className="mt-1 text-sm text-[#F5F2ED] truncate">
                  {outcome.value || outcome.filename || outcome.evidence_id}
                </div>
                <div className="mt-1 text-[10px] font-mono-tech text-[#8D8E92]">
                  {outcome.decided_at ? formatShortDate(outcome.decided_at) : '—'}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      </div>

      {/* Mission event timeline */}
      <div data-testid="cc-timeline">
      <Panel className="p-5">
        <div className="flex items-center gap-2 mb-4">
          <History className="w-4 h-4 text-[#FF8A32]" />
          <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
            Mission Event Timeline
          </h2>
          <span className="ml-auto text-[10px] font-mono-tech text-[#8D8E92]">
            {events.length} EVENT(S) · APPEND-ONLY
          </span>
        </div>
        {events.length === 0 ? (
          <p className="text-xs text-[#8D8E92]">No events recorded yet.</p>
        ) : (
          <ol className="relative pl-5 border-l-2 border-[#45474B] space-y-4">
            {events.map((event) => (
              <li key={event.id} className="relative">
                <span className="absolute -left-[27px] top-1.5 w-2.5 h-2.5 rounded-full bg-[#FF8A32] border-2 border-[#202124]" />
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#FF8A32]">
                    {formatStatusLabel(event.event_type)}
                  </span>
                  <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                    SOURCE: {event.source}
                  </span>
                  <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                    {formatShortDate(event.created_at)}
                  </span>
                </div>
              </li>
            ))}
          </ol>
        )}
      </Panel>
      </div>

      <p className="text-[11px] text-[#8D8E92] leading-relaxed">{data.notice}</p>
    </div>
  )
}

export function CommandCenterView() {
  const { activeMission, setRoute } = useRestore()

  return (
    <CommandCenterContent
      missionId={activeMission?.id ?? null}
      onNavigate={setRoute}
    />
  )
}
