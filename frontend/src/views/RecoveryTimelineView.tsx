import { CheckCircle2, Clock3, CircleDot, ShieldAlert, Sparkles } from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { formatShortDate, formatStatusLabel, getStatusTone } from '../lib/format'
import {
  EmptyState,
  Panel,
  SectionHeader,
  StatusBadge,
} from '../components/ui/Primitives'

export function RecoveryTimelineView() {
  const { activeMission, aiPlan, rulePlan, evidence, approvals, setRoute } = useRestore()

  if (!activeMission) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Chronological Execution Map"
          title="Recovery Timeline"
          description="Sequenced view of recorded mission checkpoints, AI-proposed recovery steps, and human approval gates."
        />
        <EmptyState
          icon={Clock3}
          title="No active mission selected"
          description="Select a recovery mission to inspect its chronological timeline."
        />
      </div>
    )
  }

  const steps = aiPlan?.steps ?? rulePlan?.steps ?? []
  const timelineNodes = [
    {
      label: 'Mission Initialized',
      detail: activeMission.title,
      timestamp: formatShortDate(activeMission.created_at),
      state: 'done' as const,
    },
    {
      label: 'Baseline Rule Plan',
      detail: rulePlan ? `${rulePlan.steps.length} deterministic steps` : 'Not generated yet',
      timestamp: rulePlan ? formatShortDate(rulePlan.created_at) : '—',
      state: rulePlan ? ('done' as const) : ('pending' as const),
    },
    {
      label: 'Sarvam AI Plan',
      detail: aiPlan ? `${aiPlan.model} · ${aiPlan.steps.length} proposed steps` : 'Not generated yet',
      timestamp: aiPlan ? formatShortDate(activeMission.updated_at || activeMission.created_at) : '—',
      state: aiPlan ? ('done' as const) : ('pending' as const),
    },
    {
      label: 'Evidence Intake',
      detail:
        evidence.length > 0
          ? `${evidence.length} file(s) stored privately`
          : 'Awaiting document uploads',
      timestamp: evidence.length > 0 ? formatShortDate(evidence[0].created_at) : '—',
      state: evidence.length > 0 ? ('done' as const) : ('pending' as const),
    },
    {
      label: 'Human Approval Gates',
      detail:
        approvals.length > 0
          ? `${approvals.filter((a) => a.status !== 'pending').length}/${approvals.length} decided`
          : 'No approval gates created',
      timestamp: approvals.length > 0 ? formatShortDate(approvals[0].requested_at) : '—',
      state:
        approvals.length > 0 && approvals.every((a) => a.status !== 'pending')
          ? ('done' as const)
          : approvals.some((a) => a.status === 'pending')
            ? ('waiting' as const)
            : ('pending' as const),
    },
  ]

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Chronological Execution Map"
        title="Recovery Timeline"
        description={`Phase progression and step-by-step recovery roadmap for "${activeMission.title}".`}
        actions={
          <StatusBadge
            label={formatStatusLabel(activeMission.status)}
            tone={getStatusTone(activeMission.status)}
            dot
          />
        }
      />

      {/* Horizontal phase strip */}
      <Panel className="p-5 overflow-x-auto">
        <div className="text-[11px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8] mb-5">
          Recorded Pipeline Phases
        </div>
        <div className="min-w-[700px] grid grid-cols-5 gap-3 relative">
          {timelineNodes.map((node, idx) => (
            <div key={node.label} className="relative">
              {idx < timelineNodes.length - 1 && (
                <div
                  className={`hidden sm:block absolute top-3.5 left-8 right-[-12px] h-[2px] ${
                    node.state === 'done' ? 'bg-[#FF8A32]' : 'bg-[#45474B]'
                  }`}
                />
              )}
              <div className="relative z-10 flex flex-col gap-2">
                <div
                  className={`w-7 h-7 rounded-[4px] border flex items-center justify-center ${
                    node.state === 'done'
                      ? 'bg-[#FF8A32] border-[#FF8A32] text-[#202124]'
                      : node.state === 'waiting'
                        ? 'bg-[#F5B942]/20 border-[#F5B942] text-[#F5B942]'
                        : 'bg-[#26282B] border-[#45474B] text-[#8D8E92]'
                  }`}
                >
                  {node.state === 'done' ? (
                    <CheckCircle2 className="w-4 h-4" />
                  ) : node.state === 'waiting' ? (
                    <ShieldAlert className="w-4 h-4" />
                  ) : (
                    <CircleDot className="w-4 h-4" />
                  )}
                </div>
                <div className="pr-2">
                  <div className="font-display text-xs font-bold text-[#F5F2ED]">{node.label}</div>
                  <div className="mt-0.5 text-[11px] text-[#B8B8B8]">{node.detail}</div>
                  <div className="mt-1 text-[10px] font-mono-tech text-[#8D8E92]">
                    {node.timestamp}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      </Panel>

      {/* Detailed vertical recovery steps */}
      <Panel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[#FF8A32]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              {aiPlan ? `Sarvam AI Recovery Roadmap (${aiPlan.model})` : 'Baseline Recovery Roadmap'}
            </h2>
          </div>
          {aiPlan && <StatusBadge label="AI SUGGESTION" tone="ai" />}
        </div>

        {steps.length === 0 ? (
          <EmptyState
            icon={Clock3}
            title="No recovery steps scheduled yet"
            description="Generate a baseline or Sarvam AI recovery plan to populate the step-by-step recovery timeline."
            action={
              <button
                type="button"
                onClick={() => setRoute('ai-planner')}
                className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
              >
                Open AI Planner
              </button>
            }
          />
        ) : (
          <div className="relative pl-6 border-l-2 border-[#45474B] space-y-5">
            {steps.map((step) => (
              <div key={step.step} className="relative">
                <span
                  className={`absolute -left-[31px] top-1.5 w-3.5 h-3.5 rounded-[2px] border-2 ${
                    step.approval_required
                      ? 'bg-[#F5B942] border-[#202124]'
                      : 'bg-[#FF8A32] border-[#202124]'
                  }`}
                />
                <div className="p-4 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                    <span className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#FF8A32]">
                      Step {String(step.step).padStart(2, '0')}
                    </span>
                    <div className="flex items-center gap-2">
                      <StatusBadge label={formatStatusLabel(step.status)} tone="neutral" />
                      {step.approval_required && (
                        <StatusBadge label="APPROVAL GATE" tone="warning" dot />
                      )}
                    </div>
                  </div>
                  <h3 className="font-display text-sm font-bold text-[#F5F2ED]">{step.title}</h3>
                  <p className="mt-1 text-xs text-[#B8B8B8] leading-relaxed">{step.action}</p>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  )
}
