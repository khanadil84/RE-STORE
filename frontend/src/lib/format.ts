import type {
  ActivityEvent,
  AiRecoveryPlan,
  ApprovalRecord,
  DocProcessingJob,
  DocResultsResponse,
  EvidenceFile,
  Mission,
  RuleRecoveryPlan,
} from '../types/restore'

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1)
  const value = bytes / 1024 ** exponent
  return `${value >= 10 || exponent === 0 ? value.toFixed(0) : value.toFixed(2)} ${units[exponent]}`
}

export function formatTimestamp(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function formatShortDate(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function truncateHash(hash?: string | null, chars = 10): string {
  if (!hash) return '—'
  if (hash.length <= chars * 2 + 3) return hash
  return `${hash.slice(0, chars)}…${hash.slice(-chars)}`
}

export function formatStatusLabel(status?: string | null): string {
  if (!status) return 'UNKNOWN'
  return status.replace(/_/g, ' ').toUpperCase()
}

export function getStatusTone(status?: string | null): 'accent' | 'warning' | 'success' | 'error' | 'neutral' {
  const s = (status || '').toLowerCase()
  if (['completed', 'complete', 'succeeded', 'success', 'approved', 'verified', 'healthy'].includes(s)) {
    return 'success'
  }
  if (['awaiting_approval', 'pending', 'unverified', 'verification', 'warning'].includes(s)) {
    return 'warning'
  }
  if (['blocked', 'rejected', 'failed', 'error', 'offline'].includes(s)) {
    return 'error'
  }
  if (['in_progress', 'planning', 'processing', 'running', 'submitted', 'queued'].includes(s)) {
    return 'accent'
  }
  return 'neutral'
}

export function extractDetectedLanguage(results?: DocResultsResponse | null): string | null {
  if (!results?.results) return null
  const docs = results.results.documents || []
  const candidates: string[] = []

  const pushIfString = (v: unknown) => {
    if (typeof v === 'string' && v.trim()) candidates.push(v.trim())
    if (Array.isArray(v)) {
      v.forEach((item) => {
        if (typeof item === 'string' && item.trim()) candidates.push(item.trim())
      })
    }
  }

  for (const doc of docs) {
    pushIfString(doc.language)
    pushIfString(doc.detected_language)
    pushIfString(doc.languages)
    pushIfString(doc.language_code)
    const pages = doc.pages
    if (Array.isArray(pages)) {
      for (const page of pages as Array<Record<string, unknown>>) {
        pushIfString(page.language)
        pushIfString(page.detected_language)
        pushIfString(page.language_code)
      }
    }
  }

  const unique = Array.from(new Set(candidates))
  return unique.length > 0 ? unique.join(', ') : null
}

export function buildActivityEvents(params: {
  mission: Mission | null
  rulePlan: RuleRecoveryPlan | null
  aiPlan: AiRecoveryPlan | null
  evidence: EvidenceFile[]
  approvals: ApprovalRecord[]
  docJobs: Record<string, DocProcessingJob>
}): ActivityEvent[] {
  const { mission, rulePlan, aiPlan, evidence, approvals, docJobs } = params
  const events: ActivityEvent[] = []

  if (mission) {
    events.push({
      id: `mission-created-${mission.id}`,
      category: 'mission',
      title: `Mission initialized: ${mission.title}`,
      description: mission.description,
      timestamp: mission.created_at,
      status: 'accent',
      source: 'missions',
      badge: 'RECORDED',
      metadata: `ID ${mission.id.slice(0, 8)}`,
    })

    if (mission.updated_at && mission.updated_at !== mission.created_at) {
      events.push({
        id: `mission-updated-${mission.id}`,
        category: 'mission',
        title: `Mission status updated to ${formatStatusLabel(mission.status)}`,
        description: `Active mission state recorded in backend database.`,
        timestamp: mission.updated_at,
        status: getStatusTone(mission.status),
        source: 'missions',
        badge: formatStatusLabel(mission.status),
      })
    }
  }

  if (rulePlan) {
    events.push({
      id: `rule-plan-${mission?.id ?? 'active'}`,
      category: 'planning',
      title: 'Rule-based baseline recovery plan generated',
      description: `${rulePlan.steps.length} structured recovery steps and ${rulePlan.evidence_categories.length} evidence categories prepared.`,
      timestamp: rulePlan.created_at,
      status: 'neutral',
      source: 'recovery_plans',
      badge: `v${rulePlan.planner_version}`,
    })
  }

  if (aiPlan && mission) {
    events.push({
      id: `ai-plan-${mission.id}`,
      category: 'planning',
      title: `Sarvam AI recovery plan active (${aiPlan.model})`,
      description: `${aiPlan.steps.length} AI-proposed steps, ${aiPlan.evidence_categories.length} evidence categories. Requires human review before action.`,
      timestamp: mission.updated_at || mission.created_at,
      status: 'accent',
      source: 'ai_recovery_plans',
      badge: 'AI SUGGESTION',
      metadata: aiPlan.model,
    })
  }

  for (const item of evidence) {
    events.push({
      id: `evidence-${item.id}`,
      category: 'evidence',
      title: `Evidence stored: ${item.original_filename}`,
      description: `Stored privately (${formatBytes(item.file_size)}, ${item.content_type}). Verification status remains ${formatStatusLabel(item.verification_status)}.`,
      timestamp: item.created_at,
      status: item.verification_status === 'verified' ? 'success' : 'warning',
      source: 'evidence_files',
      badge: formatStatusLabel(item.verification_status),
      metadata: `SHA-256 ${truncateHash(item.sha256, 6)}`,
    })

    const job = docJobs[item.id]
    if (job) {
      events.push({
        id: `docjob-${job.job_id}`,
        category: 'document_ai',
        title: `Sarvam Document AI job: ${item.original_filename}`,
        description: `Job ${job.job_id} is ${formatStatusLabel(job.status)}. Parsed output remains unverified until human review.`,
        timestamp: job.consent_recorded_at || item.created_at,
        status: getStatusTone(job.status),
        source: 'document_processing_jobs',
        badge: formatStatusLabel(job.status),
        metadata: `JOB ${job.job_id.slice(0, 10)}`,
      })
    }
  }

  for (const approval of approvals) {
    events.push({
      id: `approval-req-${approval.id}`,
      category: 'approval',
      title: `Approval requested: ${approval.action}`,
      description: approval.details,
      timestamp: approval.requested_at,
      status: approval.status === 'pending' ? 'warning' : 'neutral',
      source: 'approval_requests',
      badge: 'GATE OPENED',
    })

    if (approval.decided_at && approval.status !== 'pending') {
      events.push({
        id: `approval-dec-${approval.id}`,
        category: 'approval',
        title: `Human decision: ${formatStatusLabel(approval.status)} — ${approval.action}`,
        description:
          approval.status === 'approved'
            ? 'Action authorized by human reviewer. External execution remains NOT_EXECUTED.'
            : 'Action rejected by human reviewer. Nothing was executed.',
        timestamp: approval.decided_at,
        status: approval.status === 'approved' ? 'success' : 'error',
        source: 'approval_requests',
        badge: formatStatusLabel(approval.status),
        metadata: 'NOT_EXECUTED',
      })
    }
  }

  return events.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
}

export const ALL_MISSION_STATUSES = [
  'received',
  'planning',
  'awaiting_approval',
  'in_progress',
  'verification',
  'completed',
  'blocked',
] as const
