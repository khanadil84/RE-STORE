import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  FileText,
  FolderLock,
  Languages,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import {
  extractDetectedLanguage,
  formatBytes,
  formatShortDate,
  formatStatusLabel,
  getStatusTone,
} from '../lib/format'
import {
  EmptyState,
  Modal,
  Panel,
  SafetyCallout,
  SectionHeader,
  Spinner,
  StatusBadge,
} from '../components/ui/Primitives'
import { ClaimReviewPanel } from '../components/docai/ClaimReviewPanel'

const IN_PROGRESS_STATUSES = new Set([
  'submitted',
  'queued',
  'running',
  'processing',
  'in_progress',
  'pending',
])

const COMPLETED_STATUSES = new Set([
  'completed',
  'complete',
  'succeeded',
  'success',
])

const FAILED_STATUSES = new Set([
  'failed',
  'error',
  'cancelled',
  'canceled',
])

export function DocumentIntelligenceView() {
  const {
    evidence,
    selectedEvidenceIdForDocAI,
    openEvidenceInDocAI,
    docJobs,
    docResults,
    submitDocProcessing,
    refreshDocStatus,
    fetchDocResults,
    setRoute,
  } = useRestore()

  const [selectedIdOverride, setSelectedIdOverride] = useState<string | null>(null)
  const [consentModalOpen, setConsentModalOpen] = useState(false)
  const [consentChecked, setConsentChecked] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [checkingStatus, setCheckingStatus] = useState(false)
  const [loadingResults, setLoadingResults] = useState(false)
  const [activePageIndex, setActivePageIndex] = useState(0)

  const selectedId = useMemo(() => {
    if (selectedIdOverride && evidence.some((e) => e.id === selectedIdOverride)) {
      return selectedIdOverride
    }
    if (selectedEvidenceIdForDocAI && evidence.some((e) => e.id === selectedEvidenceIdForDocAI)) {
      return selectedEvidenceIdForDocAI
    }
    return evidence[0]?.id ?? null
  }, [selectedIdOverride, selectedEvidenceIdForDocAI, evidence])

  const selectedEvidence = useMemo(
    () => evidence.find((e) => e.id === selectedId) ?? null,
    [evidence, selectedId],
  )

  const currentJob = selectedId ? docJobs[selectedId] ?? null : null
  const currentResults = selectedId ? docResults[selectedId] ?? null : null
  const detectedLanguage = useMemo(
    () => extractDetectedLanguage(currentResults),
    [currentResults],
  )

  const normalizedJobStatus = (currentJob?.status || '').toLowerCase()
  const isCompleted = COMPLETED_STATUSES.has(normalizedJobStatus)
  const isFailed = FAILED_STATUSES.has(normalizedJobStatus)
  const isPending = normalizedJobStatus === 'pending' || normalizedJobStatus === 'queued'
  const isProcessing =
    IN_PROGRESS_STATUSES.has(normalizedJobStatus) && !isPending

  // Separate consent state derived strictly from backend fields
  const consentGranted = Boolean(
    currentJob &&
      (currentJob.consent_granted === true ||
        currentJob.consent_status?.toLowerCase() === 'granted' ||
        Boolean(currentJob.consent_recorded_at)),
  )
  const consentLabel = !currentJob
    ? 'AWAITING CONSENT'
    : consentGranted
      ? 'GRANTED'
      : currentJob.consent_status
        ? formatStatusLabel(currentJob.consent_status)
        : 'NOT REPORTED'
  const consentTone = !currentJob
    ? 'warning'
    : consentGranted
      ? 'success'
      : 'neutral'

  // Verification status always reflects backend evidence/results — never auto-verified
  const verificationStatus =
    currentResults?.verification_status || selectedEvidence?.verification_status || 'unverified'

  // Soft-check if a processing job already exists when switching evidence
  useEffect(() => {
    if (!selectedId || docJobs[selectedId]) return
    const timer = window.setTimeout(() => {
      void refreshDocStatus(selectedId, true)
    }, 0)
    return () => window.clearTimeout(timer)
  }, [selectedId, docJobs, refreshDocStatus])

  // Auto-poll when job is pending or actively processing
  useEffect(() => {
    if (!selectedId || !currentJob) return
    if (!IN_PROGRESS_STATUSES.has(currentJob.status.toLowerCase())) return

    const timer = window.setInterval(() => {
      void refreshDocStatus(selectedId, true)
    }, 5000)
    return () => window.clearInterval(timer)
  }, [selectedId, currentJob, refreshDocStatus])

  // Auto-load results once job status completes
  useEffect(() => {
    if (!selectedId || !currentJob || currentResults) return
    if (COMPLETED_STATUSES.has(currentJob.status.toLowerCase())) {
      void fetchDocResults(selectedId, true)
    }
  }, [selectedId, currentJob, currentResults, fetchDocResults])

  const handleConfirmProcess = async () => {
    if (!selectedEvidence || !consentChecked) return
    setSubmitting(true)
    const job = await submitDocProcessing(selectedEvidence.id, true)
    setSubmitting(false)
    if (job) {
      setConsentModalOpen(false)
      setConsentChecked(false)
    }
  }

  const handleRefreshStatus = async () => {
    if (!selectedEvidence) return
    setCheckingStatus(true)
    await refreshDocStatus(selectedEvidence.id)
    setCheckingStatus(false)
  }

  const handleLoadResults = async () => {
    if (!selectedEvidence) return
    setLoadingResults(true)
    await fetchDocResults(selectedEvidence.id)
    setLoadingResults(false)
  }

  const pages = currentResults?.results?.pages ?? []
  const activePage = pages[activePageIndex] ?? null

  const errorMessage = (() => {
    if (!currentJob?.error) return null
    if (typeof currentJob.error === 'string') return currentJob.error
    return currentJob.error.message || JSON.stringify(currentJob.error)
  })()

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Sarvam Document AI Integration"
        title="Document Intelligence"
        description="Submit consented household documents to Sarvam Document AI, monitor parsing jobs, and review page-level extracted text. Parsed output remains UNVERIFIED until human review."
        actions={
          <button
            type="button"
            onClick={() => setRoute('evidence-vault')}
            className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer"
          >
            <FolderLock className="w-3.5 h-3.5 text-[#FF8A32]" />
            Manage Evidence Vault
          </button>
        }
      />

      <SafetyCallout title="Consent & Unverified Output Guarantee" tone="accent">
        Documents are <span className="font-semibold text-[#F5F2ED]">never</span> sent to Sarvam
        Document AI automatically. Explicit user consent is required for every submission
        (<span className="font-mono-tech">consent: true</span>). All parsed text stays permanently marked{' '}
        <span className="font-mono-tech text-[#F5B942]">UNVERIFIED</span> until human review.
      </SafetyCallout>

      {evidence.length === 0 ? (
        <EmptyState
          icon={Cpu}
          title="No uploaded evidence available"
          description="Upload a PDF, JPG, JPEG, or PNG record in the Evidence Vault before initiating Sarvam Document AI processing."
          action={
            <button
              type="button"
              onClick={() => setRoute('evidence-vault')}
              className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              Open Evidence Vault
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Left document selector */}
          <Panel className="xl:col-span-4 overflow-hidden flex flex-col">
            <div className="px-4 py-3 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
              <span className="text-[11px] font-mono-tech font-semibold uppercase tracking-[0.1em] text-[#B8B8B8]">
                Mission Documents ({evidence.length})
              </span>
            </div>
            <div className="divide-y divide-[#45474B]/70 max-h-[540px] overflow-y-auto">
              {evidence.map((item) => {
                const isSelected = selectedId === item.id
                const job = docJobs[item.id]
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setSelectedIdOverride(item.id)
                      setActivePageIndex(0)
                      openEvidenceInDocAI(item.id)
                    }}
                    className={`w-full text-left px-4 py-3.5 transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-[#383A3F] border-l-2 border-l-[#FF8A32]'
                        : 'hover:bg-[#383A3F]/50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold text-[#F5F2ED] truncate">
                        {item.original_filename}
                      </span>
                      <StatusBadge
                        label={job ? formatStatusLabel(job.status) : 'NOT SENT'}
                        tone={job ? getStatusTone(job.status) : 'neutral'}
                      />
                    </div>
                    <div className="mt-1.5 flex items-center justify-between text-[10px] font-mono-tech text-[#8D8E92]">
                      <span>{formatBytes(item.file_size)}</span>
                      <span className={item.verification_status === 'verified' ? 'text-[#55B987]' : 'text-[#F5B942]'}>
                        {formatStatusLabel(item.verification_status)}
                      </span>
                    </div>
                  </button>
                )
              })}
            </div>
          </Panel>

          {/* Right processing workspace */}
          <div className="xl:col-span-8 space-y-4">
            {selectedEvidence && (
              <>
                {/* Selected document header + controls */}
                <Panel className="p-5">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 mb-2">
                        <StatusBadge
                          label={
                            verificationStatus === 'unverified'
                              ? 'UNVERIFIED · HUMAN REVIEW REQUIRED'
                              : formatStatusLabel(verificationStatus)
                          }
                          tone={verificationStatus === 'verified' ? 'success' : 'warning'}
                          dot
                        />
                        {currentJob && (
                          <StatusBadge
                            label={`PROCESSING: ${formatStatusLabel(currentJob.status)}`}
                            tone={getStatusTone(currentJob.status)}
                          />
                        )}
                        <StatusBadge
                          label={`CONSENT: ${consentLabel}`}
                          tone={consentTone}
                        />
                      </div>
                      <h2 className="font-display text-lg font-bold text-[#F5F2ED] truncate">
                        {selectedEvidence.original_filename}
                      </h2>
                      <div className="mt-1 text-[11px] font-mono-tech text-[#8D8E92]">
                        {selectedEvidence.content_type} · {formatBytes(selectedEvidence.file_size)} ·
                        Uploaded {formatShortDate(selectedEvidence.created_at)}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {!currentJob ? (
                        <button
                          type="button"
                          onClick={() => {
                            setConsentChecked(false)
                            setConsentModalOpen(true)
                          }}
                          className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
                        >
                          <ShieldCheck className="w-3.5 h-3.5" />
                          Process with Consent
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={handleRefreshStatus}
                            disabled={checkingStatus}
                            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer"
                          >
                            <RefreshCw className={`w-3.5 h-3.5 ${checkingStatus ? 'animate-spin text-[#FF8A32]' : ''}`} />
                            Check Status
                          </button>
                          <button
                            type="button"
                            onClick={handleLoadResults}
                            disabled={loadingResults || isFailed}
                            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] disabled:opacity-45 disabled:cursor-not-allowed text-[#202124] rounded-[4px] cursor-pointer"
                          >
                            {loadingResults ? <Spinner /> : <FileText className="w-3.5 h-3.5" />}
                            Retrieve Results
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Separate telemetry fields: Processing, Consent, Phase, Verification, Job ID, Run ID, Language */}
                  <div className="mt-5 pt-4 border-t border-[#45474B] grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1">
                        Processing Status
                      </div>
                      <div className="text-xs font-mono-tech font-semibold text-[#F5F2ED] flex items-center gap-1.5">
                        {isCompleted && <CheckCircle2 className="w-3.5 h-3.5 text-[#55B987] shrink-0" />}
                        {isFailed && <AlertTriangle className="w-3.5 h-3.5 text-[#EF6461] shrink-0" />}
                        {(isPending || isProcessing) && <Clock className="w-3.5 h-3.5 text-[#F5B942] shrink-0" />}
                        <span>
                          {currentJob ? formatStatusLabel(currentJob.status) : 'NOT SUBMITTED'}
                        </span>
                      </div>
                    </div>

                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1">
                        Consent Status
                      </div>
                      <div
                        className={`text-xs font-mono-tech font-semibold ${
                          consentGranted
                            ? 'text-[#55B987]'
                            : currentJob
                              ? 'text-[#B8B8B8]'
                              : 'text-[#F5B942]'
                        }`}
                      >
                        {consentLabel}
                      </div>
                      {currentJob?.consent_recorded_at && (
                        <div className="mt-0.5 text-[10px] font-mono-tech text-[#8D8E92]">
                          {formatShortDate(currentJob.consent_recorded_at)}
                        </div>
                      )}
                    </div>

                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1">
                        Processing Phase
                      </div>
                      <div className="text-xs font-mono-tech text-[#F5F2ED] truncate">
                        {currentJob?.phase
                          ? formatStatusLabel(currentJob.phase)
                          : currentJob
                            ? 'Not reported by API'
                            : '—'}
                      </div>
                    </div>

                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1">
                        Sarvam Job ID
                      </div>
                      <div
                        className="text-xs font-mono-tech text-[#F5F2ED] truncate"
                        title={currentJob?.job_id || undefined}
                      >
                        {currentJob?.job_id || 'Not submitted yet'}
                      </div>
                    </div>

                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1">
                        Sarvam Run ID
                      </div>
                      <div
                        className="text-xs font-mono-tech text-[#F5F2ED] truncate"
                        title={currentJob?.run_id || undefined}
                      >
                        {currentJob?.run_id || (currentJob ? 'Not reported by API' : '—')}
                      </div>
                    </div>

                    <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
                      <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-1 flex items-center gap-1">
                        <Languages className="w-3 h-3 text-[#FF8A32]" />
                        Detected Language
                      </div>
                      <div className="text-xs font-mono-tech text-[#F5F2ED]">
                        {detectedLanguage || 'Not reported by API'}
                      </div>
                    </div>
                  </div>

                  {/* Lifecycle state banner */}
                  {currentJob && isPending && (
                    <div className="mt-4 flex items-center justify-between gap-2 p-3 bg-[#F5B942]/10 border border-[#F5B942]/35 rounded-[4px] text-xs text-[#F5F2ED]">
                      <span className="flex items-center gap-2">
                        <Clock className="w-4 h-4 text-[#F5B942] shrink-0" />
                        Job is <span className="font-mono-tech font-semibold">{formatStatusLabel(currentJob.status)}</span> in the queue. Auto-polling every 5s.
                      </span>
                      <Spinner />
                    </div>
                  )}

                  {currentJob && isProcessing && (
                    <div className="mt-4 flex items-center justify-between gap-2 p-3 bg-[#FF8A32]/10 border border-[#FF8A32]/35 rounded-[4px] text-xs text-[#F5F2ED]">
                      <span className="flex items-center gap-2">
                        <Cpu className="w-4 h-4 text-[#FF8A32] shrink-0" />
                        Sarvam Document AI is actively processing (<span className="font-mono-tech font-semibold">{formatStatusLabel(currentJob.status)}</span>). Auto-polling every 5s.
                      </span>
                      <Spinner />
                    </div>
                  )}

                  {currentJob && isCompleted && (
                    <div className="mt-4 flex items-start gap-2.5 p-3 bg-[#55B987]/10 border border-[#55B987]/35 rounded-[4px] text-xs text-[#F5F2ED]">
                      <CheckCircle2 className="w-4 h-4 text-[#55B987] shrink-0 mt-0.5" />
                      <div>
                        Processing status is <span className="font-mono-tech font-semibold text-[#55B987]">COMPLETED</span>.
                        Extracted output remains{' '}
                        <span className="font-mono-tech font-semibold text-[#F5B942]">
                          {formatStatusLabel(verificationStatus)}
                        </span>{' '}
                        until human verification.
                      </div>
                    </div>
                  )}

                  {/* Processing error */}
                  {(errorMessage || isFailed) && (
                    <div className="mt-4 flex items-start gap-2.5 p-3.5 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                      <div>
                        <div className="font-mono-tech font-semibold uppercase text-[10px]">
                          Processing Failed{currentJob ? ` · ${formatStatusLabel(currentJob.status)}` : ''}
                        </div>
                        <div className="mt-0.5 text-[#F5F2ED]">
                          {errorMessage || 'Sarvam reported a processing failure without an error message.'}
                        </div>
                      </div>
                    </div>
                  )}
                </Panel>

                {/* Parsed text & page viewer */}
                <Panel className="overflow-hidden">
                  <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <FileText className="w-4 h-4 text-[#FF8A32]" />
                      <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                        Parsed Document Output
                      </h3>
                    </div>
                    <StatusBadge
                      label={
                        currentResults
                          ? formatStatusLabel(currentResults.verification_status)
                          : 'NO OUTPUT YET'
                      }
                      tone={currentResults ? 'warning' : 'neutral'}
                    />
                  </div>

                  {!currentResults ? (
                    <div className="p-8">
                      <EmptyState
                        icon={Cpu}
                        title={
                          currentJob
                            ? isFailed
                              ? 'Document processing failed'
                              : 'Results not retrieved yet'
                            : 'Document not submitted for parsing'
                        }
                        description={
                          currentJob
                            ? isFailed
                              ? 'Review the reported error above. No parsed output is available for this job.'
                              : `Current processing status is ${formatStatusLabel(currentJob.status)}. Click "Retrieve Results" once Sarvam completes parsing.`
                            : 'Click "Process with Consent" above to review data-sharing consent before submitting this document to Sarvam Document AI.'
                        }
                      />
                    </div>
                  ) : pages.length === 0 ? (
                    <div className="p-8 text-center text-xs text-[#B8B8B8]">
                      Sarvam returned results with no structured page blocks. Review the job metadata above.
                    </div>
                  ) : (
                    <div>
                      {/* Page selector tabs */}
                      <div className="px-4 py-2.5 bg-[#202124] border-b border-[#45474B] flex items-center gap-2 overflow-x-auto">
                        <span className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mr-1 shrink-0">
                          Pages:
                        </span>
                        {pages.map((page, idx) => (
                          <button
                            key={page.page_num ?? idx}
                            type="button"
                            onClick={() => setActivePageIndex(idx)}
                            className={`px-2.5 py-1 text-[11px] font-mono-tech rounded-[3px] border cursor-pointer shrink-0 ${
                              idx === activePageIndex
                                ? 'bg-[#FF8A32] border-[#FF8A32] text-[#202124] font-semibold'
                                : 'bg-[#303236] border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED]'
                            }`}
                          >
                            Page {page.page_num ?? idx + 1}
                          </button>
                        ))}
                      </div>

                      {/* Blocks */}
                      <div className="p-5 space-y-2.5 max-h-[480px] overflow-y-auto">
                        {activePage?.text_blocks.length ? (
                          activePage.text_blocks.map((block, idx) => (
                            <div
                              key={block.block_id ?? idx}
                              className="p-3.5 bg-[#26282B] border border-[#45474B] rounded-[4px]"
                            >
                              <div className="flex items-center justify-between gap-2 mb-1.5">
                                <div className="flex items-center gap-2">
                                  <span className="text-[10px] font-mono-tech text-[#FF8A32]">
                                    #{block.reading_order ?? idx + 1}
                                  </span>
                                  {block.layout_tag && (
                                    <span className="px-1.5 py-0.5 text-[9px] font-mono-tech uppercase bg-[#383A3F] border border-[#45474B] text-[#B8B8B8] rounded-[2px]">
                                      {block.layout_tag}
                                    </span>
                                  )}
                                </div>
                                <span className="text-[9px] font-mono-tech uppercase text-[#F5B942]">
                                  UNVERIFIED TEXT
                                </span>
                              </div>
                              <p className="text-xs text-[#F5F2ED] leading-relaxed whitespace-pre-wrap">
                                {block.text || '—'}
                              </p>
                            </div>
                          ))
                        ) : (
                          <div className="text-xs text-[#8D8E92] text-center py-6">
                            No text blocks extracted on this page.
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </Panel>

                {/* Human Verification Workflow: individual extracted claims */}
                <ClaimReviewPanel
                  key={selectedEvidence.id}
                  evidenceId={selectedEvidence.id}
                  resultsAvailable={Boolean(currentResults)}
                />
              </>
            )}
          </div>
        </div>
      )}

      {/* Mandatory Explicit Consent Modal */}
      <Modal
        open={consentModalOpen}
        onClose={() => !submitting && setConsentModalOpen(false)}
        title="Confirm Sarvam Document AI Consent"
        subtitle="Explicit user permission is required by POST /api/evidence/{evidence_id}/process."
      >
        <div className="space-y-4">
          <div className="flex items-start gap-3 p-3.5 bg-[#FF8A32]/10 border border-[#FF8A32]/40 rounded-[4px]">
            <ShieldAlert className="w-5 h-5 text-[#FF8A32] shrink-0 mt-0.5" />
            <div className="text-xs text-[#F5F2ED] leading-relaxed">
              You are authorizing RE:STORE to transmit{' '}
              <span className="font-semibold font-mono-tech">
                {selectedEvidence?.original_filename}
              </span>{' '}
              to the external Sarvam Document AI service for OCR and layout extraction.
            </div>
          </div>

          <ul className="space-y-2 text-xs text-[#B8B8B8] pl-1">
            <li>• Your consent timestamp is recorded in the local database.</li>
            <li>• Parsed output is never automatically verified or trusted as fact.</li>
            <li>• No government or external applications will be submitted.</li>
          </ul>

          <label className="flex items-start gap-3 p-3.5 bg-[#202124] border border-[#45474B] rounded-[4px] cursor-pointer">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
              className="mt-0.5 accent-[#FF8A32] w-4 h-4 cursor-pointer"
            />
            <span className="text-xs text-[#F5F2ED] leading-relaxed">
              I explicitly consent to sending this selected evidence document to Sarvam Document AI
              for text extraction, and I understand the parsed text requires human verification.
            </span>
          </label>

          <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#45474B]">
            <button
              type="button"
              onClick={() => setConsentModalOpen(false)}
              className="px-4 py-2 text-xs font-medium text-[#B8B8B8] hover:text-[#F5F2ED] bg-[#303236] border border-[#45474B] rounded-[4px] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!consentChecked || submitting}
              onClick={handleConfirmProcess}
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] disabled:opacity-40 disabled:cursor-not-allowed text-[#202124] rounded-[4px] cursor-pointer"
            >
              {submitting ? <Spinner label="Submitting…" /> : 'Confirm & Submit Document'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
