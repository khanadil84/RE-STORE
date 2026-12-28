import React, { useState } from 'react'
import {
  CheckCircle2,
  Clock,
  FileCheck2,
  Plus,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { formatShortDate, formatStatusLabel, getStatusTone } from '../lib/format'
import type { ApprovalRecord } from '../types/restore'
import {
  EmptyState,
  Modal,
  Panel,
  SafetyCallout,
  SectionHeader,
  Spinner,
  StatusBadge,
} from '../components/ui/Primitives'

export function ApprovalCenterView() {
  const {
    activeMission,
    aiPlan,
    approvals,
    createApproval,
    decideApproval,
    setRoute,
    setNewMissionModalOpen,
  } = useRestore()

  const [createOpen, setCreateOpen] = useState(false)
  const [actionText, setActionText] = useState('')
  const [detailsText, setDetailsText] = useState('')
  const [creating, setCreating] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const [pendingDecision, setPendingDecision] = useState<{
    approval: ApprovalRecord
    decision: 'approved' | 'rejected'
  } | null>(null)
  const [deciding, setDeciding] = useState(false)

  const pending = approvals.filter((a) => a.status === 'pending')
  const decided = approvals.filter((a) => a.status !== 'pending')

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeMission) return
    if (actionText.trim().length < 3) {
      setFormError('Action title must be at least 3 characters.')
      return
    }
    if (detailsText.trim().length < 5) {
      setFormError('Approval details must be at least 5 characters.')
      return
    }
    setFormError(null)
    setCreating(true)
    const ok = await createApproval(activeMission.id, actionText.trim(), detailsText.trim())
    setCreating(false)
    if (ok) {
      setActionText('')
      setDetailsText('')
      setCreateOpen(false)
    }
  }

  const handleConfirmDecision = async () => {
    if (!activeMission || !pendingDecision) return
    setDeciding(true)
    const ok = await decideApproval(
      activeMission.id,
      pendingDecision.approval.id,
      pendingDecision.decision,
    )
    setDeciding(false)
    if (ok) {
      setPendingDecision(null)
    }
  }

  if (!activeMission) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Human-in-the-Loop Governance"
          title="Approval Center"
          description="Explicit authorization gate for sensitive household recovery actions. No external submissions are ever executed automatically."
        />
        <EmptyState
          icon={FileCheck2}
          title="No active mission selected"
          description="Create or select a recovery mission to review or request human approvals."
          action={
            <button
              type="button"
              onClick={() => setNewMissionModalOpen(true)}
              className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              Create Mission
            </button>
          }
        />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Human-in-the-Loop Governance"
        title="Approval Center"
        description={`Authorization ledger for "${activeMission.title}". Pending requests require explicit Approve or Reject decisions from a human reviewer.`}
        actions={
          <button
            type="button"
            onClick={() => {
              setFormError(null)
              setCreateOpen(true)
            }}
            disabled={!aiPlan}
            title={!aiPlan ? 'Generate an AI recovery plan before requesting approval' : undefined}
            className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] disabled:opacity-45 disabled:cursor-not-allowed text-[#202124] rounded-[4px] cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Request Approval
          </button>
        }
      />

      <SafetyCallout title="Non-Execution Guarantee" tone="warning">
        Approving a request records your authorization only — backend returns{' '}
        <span className="font-mono-tech font-semibold text-[#F5B942]">execution: &quot;NOT_EXECUTED&quot;</span>.
        RE:STORE never silently transmits personal records or submits external applications.
      </SafetyCallout>

      {!aiPlan && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 bg-[#26282B] border border-[#FF8A32]/40 rounded-[4px]">
          <div className="flex items-start gap-3">
            <Sparkles className="w-4 h-4 text-[#FF8A32] shrink-0 mt-0.5" />
            <div className="text-xs text-[#F5F2ED]">
              <span className="font-semibold">AI recovery plan required.</span> The backend enforces
              generating a Sarvam AI recovery plan before creating new approval requests.
            </div>
          </div>
          <button
            type="button"
            onClick={() => setRoute('ai-planner')}
            className="shrink-0 px-3 py-1.5 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
          >
            Go to AI Planner
          </button>
        </div>
      )}

      {/* Pending queue */}
      <Panel className="overflow-hidden">
        <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-[#F5B942]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Pending Approvals
            </h2>
          </div>
          <StatusBadge
            label={`${pending.length} AWAITING DECISION`}
            tone={pending.length > 0 ? 'warning' : 'success'}
            dot
          />
        </div>

        {pending.length === 0 ? (
          <div className="p-8 text-center text-xs text-[#B8B8B8]">
            No approval requests are currently awaiting review for this mission.
          </div>
        ) : (
          <div className="divide-y divide-[#45474B]/70">
            {pending.map((item) => (
              <div
                key={item.id}
                className="p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 hover:bg-[#383A3F]/30"
              >
                <div className="min-w-0 max-w-2xl">
                  <div className="flex flex-wrap items-center gap-2 mb-1.5">
                    <StatusBadge label="PENDING REVIEW" tone="warning" dot />
                    <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                      Requested {formatShortDate(item.requested_at)}
                    </span>
                  </div>
                  <h3 className="font-display text-base font-bold text-[#F5F2ED]">{item.action}</h3>
                  <p className="mt-1 text-xs text-[#B8B8B8] leading-relaxed">{item.details}</p>
                  {(item.task_title || item.source) && (
                    <div className="mt-1.5 flex flex-wrap gap-2.5 text-[10px] font-mono-tech uppercase">
                      {item.task_title && (
                        <span className="text-[#F5B942]">task: {item.task_title}</span>
                      )}
                      {item.source && <span className="text-[#8D8E92]">source: {item.source}</span>}
                      <span className="text-[#5A5C61]">execution: NOT_EXECUTED</span>
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-2.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => setPendingDecision({ approval: item, decision: 'rejected' })}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold bg-[#202124] hover:bg-[#EF6461] hover:text-[#202124] border border-[#EF6461]/60 text-[#EF6461] rounded-[4px] transition-colors cursor-pointer"
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => setPendingDecision({ approval: item, decision: 'approved' })}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold bg-[#55B987] hover:bg-[#66c997] text-[#202124] rounded-[4px] transition-colors cursor-pointer"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Approve
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      {/* Decision ledger */}
      <Panel className="overflow-hidden">
        <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileCheck2 className="w-4 h-4 text-[#FF8A32]" />
            <h2 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Decided Approval Ledger
            </h2>
          </div>
          <span className="text-[10px] font-mono-tech text-[#8D8E92]">{decided.length} RECORDED</span>
        </div>

        {decided.length === 0 ? (
          <div className="p-8 text-center text-xs text-[#B8B8B8]">
            No approval decisions recorded yet.
          </div>
        ) : (
          <div className="divide-y divide-[#45474B]/70">
            {decided.map((item) => (
              <div
                key={item.id}
                className="p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <StatusBadge
                      label={formatStatusLabel(item.status)}
                      tone={getStatusTone(item.status)}
                      dot
                    />
                    <StatusBadge label="NOT EXECUTED" tone="neutral" />
                  </div>
                  <div className="font-display text-sm font-semibold text-[#F5F2ED]">
                    {item.action}
                  </div>
                  <p className="mt-1 text-xs text-[#B8B8B8] leading-relaxed">{item.details}</p>
                  {(item.task_title || item.source) && (
                    <div className="mt-1.5 flex flex-wrap gap-2.5 text-[10px] font-mono-tech uppercase">
                      {item.task_title && (
                        <span className="text-[#F5B942]">task: {item.task_title}</span>
                      )}
                      {item.source && <span className="text-[#8D8E92]">source: {item.source}</span>}
                    </div>
                  )}
                </div>

                <div className="text-left sm:text-right shrink-0 text-[10px] font-mono-tech text-[#8D8E92] space-y-0.5">
                  <div>Requested: {formatShortDate(item.requested_at)}</div>
                  <div>Decided: {formatShortDate(item.decided_at)}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      {/* Create Approval Modal */}
      <Modal
        open={createOpen}
        onClose={() => !creating && setCreateOpen(false)}
        title="Create Approval Request"
        subtitle="Logs a human authorization gate via POST /api/missions/{mission_id}/approvals."
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label
              htmlFor="approval-action"
              className="block text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#B8B8B8] mb-1.5"
            >
              Proposed Action
            </label>
            <input
              id="approval-action"
              type="text"
              value={actionText}
              onChange={(e) => setActionText(e.target.value)}
              placeholder="e.g., Prepare replacement identity document draft"
              maxLength={200}
              className="w-full px-3.5 py-2.5 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-sm text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
              required
            />
          </div>
          <div>
            <label
              htmlFor="approval-details"
              className="block text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#B8B8B8] mb-1.5"
            >
              Scope &amp; Safety Details
            </label>
            <textarea
              id="approval-details"
              value={detailsText}
              onChange={(e) => setDetailsText(e.target.value)}
              placeholder="Specify exact data scope, target purpose, and confirm whether submission is excluded."
              rows={4}
              maxLength={3000}
              className="w-full px-3.5 py-2.5 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-sm text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none resize-y"
              required
            />
          </div>
          {formError && (
            <div className="px-3 py-2 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
              {formError}
            </div>
          )}
          <div className="flex justify-end gap-2.5 pt-2 border-t border-[#45474B]">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="px-4 py-2 text-xs font-medium text-[#B8B8B8] bg-[#303236] border border-[#45474B] rounded-[4px] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              {creating ? <Spinner label="Creating…" /> : 'Submit Request'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Decision Confirmation Modal */}
      <Modal
        open={Boolean(pendingDecision)}
        onClose={() => !deciding && setPendingDecision(null)}
        title={
          pendingDecision?.decision === 'approved'
            ? 'Confirm Authorization'
            : 'Confirm Rejection'
        }
        subtitle="Decisions are immutable once written to the approval ledger."
      >
        {pendingDecision && (
          <div className="space-y-4">
            <div
              className={`flex items-start gap-3 p-3.5 rounded-[4px] border ${
                pendingDecision.decision === 'approved'
                  ? 'bg-[#55B987]/10 border-[#55B987]/40'
                  : 'bg-[#EF6461]/10 border-[#EF6461]/40'
              }`}
            >
              <ShieldAlert
                className={`w-5 h-5 shrink-0 mt-0.5 ${
                  pendingDecision.decision === 'approved' ? 'text-[#55B987]' : 'text-[#EF6461]'
                }`}
              />
              <div className="text-xs text-[#F5F2ED] leading-relaxed">
                <div className="font-semibold mb-1">{pendingDecision.approval.action}</div>
                <p className="text-[#B8B8B8]">{pendingDecision.approval.details}</p>
              </div>
            </div>
            <p className="text-xs text-[#B8B8B8]">
              {pendingDecision.decision === 'approved'
                ? 'This records human authorization only. No external action will be automatically executed.'
                : 'This rejects the requested action permanently. Nothing will be executed.'}
            </p>
            <div className="flex justify-end gap-2.5 pt-2 border-t border-[#45474B]">
              <button
                type="button"
                onClick={() => setPendingDecision(null)}
                className="px-4 py-2 text-xs font-medium text-[#B8B8B8] bg-[#303236] border border-[#45474B] rounded-[4px] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deciding}
                onClick={handleConfirmDecision}
                className={`px-4 py-2 text-xs font-semibold rounded-[4px] cursor-pointer text-[#202124] ${
                  pendingDecision.decision === 'approved'
                    ? 'bg-[#55B987] hover:bg-[#66c997]'
                    : 'bg-[#EF6461] hover:bg-[#f27876]'
                }`}
              >
                {deciding ? (
                  <Spinner label="Recording…" />
                ) : pendingDecision.decision === 'approved' ? (
                  'Record Approval'
                ) : (
                  'Record Rejection'
                )}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
