import { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileCheck,
  Hash,
  History,
  Lock,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  XCircle,
} from 'lucide-react'
import { api } from '../../lib/api'
import { formatTimestamp, truncateHash } from '../../lib/format'
import type {
  ClaimReviewAuditEntry,
  EvidenceClaimsResponse,
  ExtractedClaim,
} from '../../types/restore'
import { useRestore } from '../../context/RestoreContext'
import { EmptyState, Modal, Panel, Spinner, StatusBadge } from '../ui/Primitives'

function getClaimTone(status: string): 'warning' | 'success' | 'error' {
  const s = status.toUpperCase()
  if (s === 'CONFIRMED') return 'success'
  if (s === 'REJECTED') return 'error'
  return 'warning'
}

export function ClaimReviewPanel({
  evidenceId,
  resultsAvailable,
}: {
  evidenceId: string
  resultsAvailable: boolean
}) {
  const { addToast } = useRestore()
  const [bundle, setBundle] = useState<EvidenceClaimsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notesByClaim, setNotesByClaim] = useState<Record<string, string>>({})
  const [submittingClaimId, setSubmittingClaimId] = useState<string | null>(null)
  const [showAudit, setShowAudit] = useState(false)

  // Explicit overwrite-protection modal state
  const [revisionTarget, setRevisionTarget] = useState<{
    claim: ExtractedClaim
    decision: 'CONFIRMED' | 'REJECTED'
  } | null>(null)
  const [revisionNote, setRevisionNote] = useState('')
  const [revisionAcknowledged, setRevisionAcknowledged] = useState(false)
  const [revisionError, setRevisionError] = useState<string | null>(null)

  const fetchClaims = useCallback(async () => {
    try {
      const data = await api.listEvidenceClaims(evidenceId)
      setBundle(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load extracted claims.')
    }
  }, [evidenceId])

  const loadClaims = useCallback(async () => {
    setLoading(true)
    try {
      await fetchClaims()
    } finally {
      setLoading(false)
    }
  }, [fetchClaims])

  useEffect(() => {
    void fetchClaims()
  }, [fetchClaims, resultsAvailable])

  const submitDecision = async (
    claim: ExtractedClaim,
    decision: 'CONFIRMED' | 'REJECTED',
    options?: { note?: string; override_previous?: boolean },
  ) => {
    setSubmittingClaimId(claim.id)
    try {
      const res = await api.reviewEvidenceClaim(evidenceId, claim.id, {
        decision,
        note: options?.note ?? (notesByClaim[claim.id] || '').trim() ?? undefined,
        override_previous: options?.override_previous ?? false,
      })

      setBundle((prev) => {
        if (!prev) return prev
        const nextClaims = prev.claims.map((c) => (c.id === claim.id ? res.claim : c))
        const nextAudit: ClaimReviewAuditEntry[] = [res.audit_entry, ...prev.audit_trail]
        return {
          ...prev,
          document_verification_status: res.document_verification_status,
          claims: nextClaims,
          audit_trail: nextAudit,
          summary: {
            total: nextClaims.length,
            unreviewed: nextClaims.filter((c) => c.verification_status === 'UNREVIEWED').length,
            confirmed: nextClaims.filter((c) => c.verification_status === 'CONFIRMED').length,
            rejected: nextClaims.filter((c) => c.verification_status === 'REJECTED').length,
          },
        }
      })

      setNotesByClaim((prev) => ({ ...prev, [claim.id]: '' }))
      addToast({
        type: decision === 'CONFIRMED' ? 'success' : 'warning',
        title: `Claim marked ${decision}`,
        message: `Recorded by ${res.claim.reviewer_identity}. Execution: ${res.execution}.`,
      })
      return true
    } catch (err) {
      addToast({
        type: 'error',
        title: 'Claim review failed',
        message: err instanceof Error ? err.message : 'Unable to save review decision.',
      })
      return false
    } finally {
      setSubmittingClaimId(null)
    }
  }

  const handleOpenRevision = (claim: ExtractedClaim, decision: 'CONFIRMED' | 'REJECTED') => {
    setRevisionTarget({ claim, decision })
    setRevisionNote('')
    setRevisionAcknowledged(false)
    setRevisionError(null)
  }

  const handleConfirmRevision = async () => {
    if (!revisionTarget) return
    const clean = revisionNote.trim()
    if (!revisionAcknowledged) {
      setRevisionError('Confirm that you intend to append a revised decision to the audit trail.')
      return
    }
    if (!clean) {
      setRevisionError('A reason note is required when revising a previous human decision.')
      return
    }
    setRevisionError(null)
    const ok = await submitDecision(revisionTarget.claim, revisionTarget.decision, {
      note: clean,
      override_previous: true,
    })
    if (ok) {
      setRevisionTarget(null)
      setRevisionNote('')
      setRevisionAcknowledged(false)
    }
  }

  return (
    <Panel className="overflow-hidden">
      {/* Header */}
      <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ClipboardCheck className="w-4 h-4 text-[#FF8A32]" />
          <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
            Human Claim Verification
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAudit((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[10px] font-mono-tech uppercase rounded-[3px] border cursor-pointer transition-colors ${
              showAudit
                ? 'bg-[#FF8A32] border-[#FF8A32] text-[#202124] font-semibold'
                : 'bg-[#303236] border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED]'
            }`}
          >
            <History className="w-3 h-3" />
            Audit Trail ({bundle?.audit_trail.length ?? 0})
          </button>
          <button
            type="button"
            onClick={() => void loadClaims()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[10px] font-mono-tech uppercase bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED] rounded-[3px] cursor-pointer"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin text-[#FF8A32]' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      <div className="p-5 space-y-4">
        {/* Authenticity & identity disclaimer */}
        <div className="flex items-start gap-3 p-3.5 bg-[#F5B942]/10 border border-[#F5B942]/40 rounded-[4px] text-xs">
          <ShieldAlert className="w-4 h-4 text-[#F5B942] shrink-0 mt-0.5" />
          <div className="text-[#F5F2ED]/90 leading-relaxed">
            <span className="font-mono-tech font-semibold uppercase text-[#F5B942] text-[10px]">
              Review Scope &amp; Identity Notice:{' '}
            </span>
            Human confirmation reflects reviewer agreement with the extracted OCR text only — it is{' '}
            <span className="font-semibold text-[#F5F2ED]">not</span> independent proof of document
            authenticity and does <span className="font-semibold text-[#F5F2ED]">not</span> execute
            any external action or submit any application. Reviewer identity is recorded as{' '}
            <span className="font-mono-tech text-[#F5B942]">
              {bundle?.reviewer_identity_notice ?? 'local_session (unauthenticated)'}
            </span>
            .
          </div>
        </div>

        {/* Summary counters + Document Fingerprint */}
        {bundle && (
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5">
            <div className="p-3 bg-[#26282B] border border-[#F5B942]/40 rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#F5B942]">Unreviewed</div>
              <div className="mt-1 font-display text-xl font-bold text-[#F5B942] tabular-nums">
                {bundle.summary.unreviewed}
              </div>
            </div>
            <div className="p-3 bg-[#26282B] border border-[#55B987]/40 rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#55B987]">Confirmed</div>
              <div className="mt-1 font-display text-xl font-bold text-[#55B987] tabular-nums">
                {bundle.summary.confirmed}
              </div>
            </div>
            <div className="p-3 bg-[#26282B] border border-[#EF6461]/40 rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#EF6461]">Rejected</div>
              <div className="mt-1 font-display text-xl font-bold text-[#EF6461] tabular-nums">
                {bundle.summary.rejected}
              </div>
            </div>
            <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Document Auth</div>
              <div className="mt-1.5">
                <StatusBadge
                  label={bundle.document_verification_status.toUpperCase()}
                  tone={bundle.document_verification_status === 'verified' ? 'success' : 'warning'}
                  dot
                />
              </div>
            </div>
            <div className="col-span-2 lg:col-span-1 p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] flex items-center gap-1">
                <Hash className="w-3 h-3 text-[#FF8A32]" />
                SHA-256
              </div>
              <div
                className="mt-1 text-[11px] font-mono-tech text-[#F5F2ED] truncate"
                title={bundle.document_sha256}
              >
                {truncateHash(bundle.document_sha256, 6)}
              </div>
            </div>
          </div>
        )}

        {/* Loading / error / empty states */}
        {!bundle && !error ? (
          <div className="py-8 flex justify-center">
            <Spinner label="Loading extracted claims…" />
          </div>
        ) : error ? (
          <div className="p-3.5 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
            {error}
          </div>
        ) : !bundle || bundle.claims.length === 0 ? (
          <EmptyState
            icon={FileCheck}
            title="No extracted claims available for review"
            description="Retrieve completed Sarvam Document AI results first. Each extracted text block will appear here as UNREVIEWED for explicit human confirmation or rejection."
          />
        ) : (
          <div className="space-y-3">
            {bundle.claims.map((claim) => {
              const isUnreviewed = claim.verification_status === 'UNREVIEWED'
              const isSubmitting = submittingClaimId === claim.id

              return (
                <div
                  key={claim.id}
                  className="grid grid-cols-1 lg:grid-cols-12 bg-[#26282B] border border-[#45474B] rounded-[4px] overflow-hidden"
                >
                  {/* Left: Immutable extracted claim & source provenance */}
                  <div className="lg:col-span-7 p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono-tech text-[#B8B8B8]">
                        <span className="text-[#FF8A32] font-semibold">
                          PAGE {claim.page_num ?? '—'}
                        </span>
                        {claim.reading_order !== null && (
                          <span>· BLOCK #{claim.reading_order}</span>
                        )}
                        {claim.layout_tag && (
                          <span className="px-1.5 py-0.5 uppercase bg-[#383A3F] border border-[#45474B] rounded-[2px] text-[#B8B8B8]">
                            {claim.layout_tag}
                          </span>
                        )}
                      </div>
                      <StatusBadge
                        label={claim.verification_status}
                        tone={getClaimTone(claim.verification_status)}
                        dot
                      />
                    </div>

                    <div className="p-3 bg-[#202124] border border-[#45474B] rounded-[4px] text-xs text-[#F5F2ED] leading-relaxed whitespace-pre-wrap">
                      {claim.extracted_value}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] font-mono-tech text-[#8D8E92]">
                      <span className="truncate max-w-[260px]" title={claim.source_document}>
                        Source: <span className="text-[#B8B8B8]">{claim.source_document}</span>
                      </span>
                      <span title={claim.source_sha256}>
                        SHA-256: <span className="text-[#B8B8B8]">{truncateHash(claim.source_sha256, 5)}</span>
                      </span>
                      <span>
                        ID: <span className="text-[#B8B8B8]">{claim.block_id || claim.id.slice(0, 8)}</span>
                      </span>
                    </div>
                  </div>

                  {/* Right: Explicit human review controls */}
                  <div className="lg:col-span-5 p-4 bg-[#2C2E32] border-t lg:border-t-0 lg:border-l border-[#45474B] flex flex-col justify-between gap-3">
                    {isUnreviewed ? (
                      <>
                        <div className="space-y-2">
                          <div className="flex items-center justify-between text-[10px] font-mono-tech uppercase text-[#8D8E92]">
                            <span>Reviewer Decision</span>
                            <span className="text-[#F5B942]">Local Session</span>
                          </div>
                          <textarea
                            value={notesByClaim[claim.id] || ''}
                            onChange={(e) =>
                              setNotesByClaim((prev) => ({ ...prev, [claim.id]: e.target.value }))
                            }
                            placeholder="Optional reviewer note (e.g., matches physical copy, OCR typo on line 2)"
                            rows={2}
                            maxLength={1000}
                            className="w-full px-2.5 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none resize-y"
                          />
                        </div>

                        <div className="grid grid-cols-2 gap-2">
                          <button
                            type="button"
                            disabled={isSubmitting}
                            onClick={() => void submitDecision(claim, 'REJECTED')}
                            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold bg-[#202124] hover:bg-[#EF6461] hover:text-[#202124] border border-[#EF6461]/60 text-[#EF6461] disabled:opacity-45 rounded-[4px] transition-colors cursor-pointer"
                          >
                            {isSubmitting ? <Spinner /> : <XCircle className="w-3.5 h-3.5" />}
                            Reject
                          </button>
                          <button
                            type="button"
                            disabled={isSubmitting}
                            onClick={() => void submitDecision(claim, 'CONFIRMED')}
                            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold bg-[#55B987] hover:bg-[#66c997] text-[#202124] disabled:opacity-45 rounded-[4px] transition-colors cursor-pointer"
                          >
                            {isSubmitting ? <Spinner /> : <CheckCircle2 className="w-3.5 h-3.5" />}
                            Confirm
                          </button>
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="space-y-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[10px] font-mono-tech uppercase text-[#8D8E92] flex items-center gap-1">
                              <Lock className="w-3 h-3 text-[#FF8A32]" />
                              Decision Recorded
                            </span>
                            <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                              {claim.reviewer_decision}
                            </span>
                          </div>

                          <div className="p-2.5 bg-[#202124] border border-[#45474B] rounded-[4px] space-y-1 text-[11px]">
                            <div className="flex items-center gap-1.5 text-[#F5F2ED]">
                              <UserCheck className="w-3.5 h-3.5 text-[#FF8A32] shrink-0" />
                              <span className="font-mono-tech truncate">
                                {claim.reviewer_identity || 'local_session (unauthenticated)'}
                              </span>
                            </div>
                            <div className="flex items-center gap-1.5 text-[#B8B8B8]">
                              <Clock className="w-3.5 h-3.5 text-[#8D8E92] shrink-0" />
                              <span className="font-mono-tech">
                                {formatTimestamp(claim.reviewed_at)}
                              </span>
                            </div>
                            {claim.reviewer_note && (
                              <div className="pt-1 border-t border-[#45474B]/70 text-[#B8B8B8] leading-snug">
                                Note: <span className="text-[#F5F2ED]">{claim.reviewer_note}</span>
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="pt-2 border-t border-[#45474B]/70 flex items-center justify-between gap-2">
                          <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                            Locked against silent overwrite
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              handleOpenRevision(
                                claim,
                                claim.verification_status === 'CONFIRMED' ? 'REJECTED' : 'CONFIRMED',
                              )
                            }
                            className="text-[10px] font-mono-tech uppercase text-[#FF8A32] hover:underline cursor-pointer shrink-0"
                          >
                            Revise →
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Append-only Audit Trail */}
        {showAudit && bundle && (
          <div className="pt-4 border-t border-[#45474B] space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#B8B8B8] flex items-center gap-1.5">
                <History className="w-3.5 h-3.5 text-[#FF8A32]" />
                Immutable Claim Review Audit Trail
              </span>
              <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                {bundle.audit_trail.length} ENTRIES
              </span>
            </div>

            {bundle.audit_trail.length === 0 ? (
              <div className="p-4 bg-[#202124] border border-dashed border-[#45474B] rounded-[4px] text-xs text-[#8D8E92] text-center">
                No human review decisions recorded yet.
              </div>
            ) : (
              <div className="overflow-x-auto border border-[#45474B] rounded-[4px]">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-[#202124] border-b border-[#45474B] text-[10px] font-mono-tech uppercase text-[#8D8E92]">
                      <th className="py-2 px-3">Timestamp</th>
                      <th className="py-2 px-3">Transition</th>
                      <th className="py-2 px-3">Reviewer</th>
                      <th className="py-2 px-3">Note</th>
                      <th className="py-2 px-3">Doc Fingerprint</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#45474B]/70 bg-[#26282B]">
                    {bundle.audit_trail.map((entry) => (
                      <tr key={entry.id}>
                        <td className="py-2 px-3 font-mono-tech text-[11px] text-[#B8B8B8] whitespace-nowrap">
                          {formatTimestamp(entry.decided_at)}
                        </td>
                        <td className="py-2 px-3 font-mono-tech text-[11px] whitespace-nowrap">
                          <span className="text-[#B8B8B8]">{entry.previous_status}</span>
                          <span className="mx-1.5 text-[#FF8A32]">→</span>
                          <span
                            className={
                              entry.new_status === 'CONFIRMED'
                                ? 'text-[#55B987] font-semibold'
                                : 'text-[#EF6461] font-semibold'
                            }
                          >
                            {entry.new_status}
                          </span>
                        </td>
                        <td className="py-2 px-3 font-mono-tech text-[10px] text-[#F5F2ED] whitespace-nowrap">
                          {entry.reviewer_identity}
                        </td>
                        <td className="py-2 px-3 text-[#B8B8B8] max-w-[260px] truncate">
                          {entry.reviewer_note || '—'}
                        </td>
                        <td
                          className="py-2 px-3 font-mono-tech text-[10px] text-[#8D8E92] whitespace-nowrap"
                          title={entry.document_sha256}
                        >
                          {truncateHash(entry.document_sha256, 5)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Explicit Revision Confirmation Modal (prevents silent overwrites) */}
      <Modal
        open={Boolean(revisionTarget)}
        onClose={() => !submittingClaimId && setRevisionTarget(null)}
        title="Record Revised Review Decision"
        subtitle="Previous decisions are preserved in claim_review_audit and never silently erased."
      >
        {revisionTarget && (
          <div className="space-y-4">
            <div className="p-3 bg-[#202124] border border-[#45474B] rounded-[4px] text-xs space-y-1.5">
              <div className="font-mono-tech text-[10px] uppercase text-[#8D8E92]">
                {revisionTarget.claim.verification_status} → {revisionTarget.decision}
              </div>
              <div className="text-[#F5F2ED] leading-relaxed whitespace-pre-wrap max-h-28 overflow-y-auto">
                {revisionTarget.claim.extracted_value}
              </div>
            </div>

            <div>
              <label
                htmlFor="revision-reason"
                className="block text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#B8B8B8] mb-1.5"
              >
                Mandatory Reason for Revision
              </label>
              <textarea
                id="revision-reason"
                value={revisionNote}
                onChange={(e) => setRevisionNote(e.target.value)}
                placeholder="Explain why the prior human decision is being revised…"
                rows={3}
                maxLength={1000}
                className="w-full px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none resize-y"
              />
            </div>

            <label className="flex items-start gap-2.5 p-3 bg-[#F5B942]/10 border border-[#F5B942]/40 rounded-[4px] cursor-pointer">
              <input
                type="checkbox"
                checked={revisionAcknowledged}
                onChange={(e) => setRevisionAcknowledged(e.target.checked)}
                className="mt-0.5 accent-[#FF8A32] w-4 h-4 cursor-pointer"
              />
              <span className="text-xs text-[#F5F2ED] leading-snug">
                I understand this appends a new audited entry as{' '}
                <span className="font-mono-tech">local_session (unauthenticated)</span> and does not
                establish independent proof of document authenticity.
              </span>
            </label>

            {revisionError && (
              <div className="px-3 py-2 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
                {revisionError}
              </div>
            )}

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#45474B]">
              <button
                type="button"
                onClick={() => setRevisionTarget(null)}
                className="px-3.5 py-2 text-xs font-medium text-[#B8B8B8] bg-[#303236] border border-[#45474B] rounded-[4px] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={Boolean(submittingClaimId)}
                onClick={handleConfirmRevision}
                className={`px-4 py-2 text-xs font-semibold rounded-[4px] cursor-pointer text-[#202124] ${
                  revisionTarget.decision === 'CONFIRMED'
                    ? 'bg-[#55B987] hover:bg-[#66c997]'
                    : 'bg-[#EF6461] hover:bg-[#f27876]'
                }`}
              >
                {submittingClaimId ? (
                  <Spinner label="Recording…" />
                ) : (
                  `Append ${revisionTarget.decision} Decision`
                )}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </Panel>
  )
}
