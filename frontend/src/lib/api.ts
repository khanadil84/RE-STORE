import type {
  AiRecoveryPlan,
  ApprovalRecord,
  AutonomousPlanSummary,
  ConversationIntelligence,
  DocProcessingJob,
  DocResultsResponse,
  EvidenceClaimsResponse,
  EvidenceFile,
  ExtractedClaim,
  ClaimReviewAuditEntry,
  HealthResponse,
  Mission,
  MissionOrchestrator,
  MissionStatus,
  RecoveryTaskRecord,
  RuleRecoveryPlan,
  VoiceSession,
  VoiceSessionCreateResponse,
  VoiceTurn,
  VoiceTurnEvent,
} from '../types/restore'

const BASE_URL_STORAGE_KEY = 'restore_api_base_url'

export function getApiBaseUrl(): string {
  try {
    return (localStorage.getItem(BASE_URL_STORAGE_KEY) || '').replace(/\/+$/, '')
  } catch {
    return ''
  }
}

export function setApiBaseUrl(url: string): string {
  const normalized = url.trim().replace(/\/+$/, '')
  try {
    if (normalized) {
      localStorage.setItem(BASE_URL_STORAGE_KEY, normalized)
    } else {
      localStorage.removeItem(BASE_URL_STORAGE_KEY)
    }
  } catch {
    // ignore storage errors
  }
  return normalized
}

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(message: string, status: number, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

function buildUrl(path: string, baseOverride?: string): string {
  const base = baseOverride !== undefined ? baseOverride.replace(/\/+$/, '') : getApiBaseUrl()
  return `${base}${path}`
}

function parseErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== 'object') return fallback
  const record = payload as Record<string, unknown>
  const detail = record.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    const d = detail as Record<string, unknown>
    if (typeof d.message === 'string') {
      return typeof d.status === 'string' ? `${d.message} (status: ${d.status})` : d.message
    }
    return JSON.stringify(detail)
  }
  if (typeof record.message === 'string') return record.message
  return fallback
}

async function request<T>(
  path: string,
  options?: RequestInit,
  baseOverride?: string,
): Promise<T> {
  const response = await fetch(buildUrl(path, baseOverride), {
    ...options,
    headers: {
      ...(options?.body && !(options.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...options?.headers,
    },
  })

  let data: unknown = null
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    try {
      data = await response.json()
    } catch {
      data = null
    }
  } else {
    const text = await response.text().catch(() => '')
    data = text ? { message: text } : null
  }

  if (!response.ok) {
    throw new ApiError(
      parseErrorMessage(data, `Request failed with HTTP ${response.status}`),
      response.status,
      (data as Record<string, unknown> | null)?.detail ?? data,
    )
  }

  return data as T
}

export const api = {
  checkHealth(baseOverride?: string) {
    return request<HealthResponse>('/health', { method: 'GET' }, baseOverride)
  },

  listMissions() {
    return request<{ count: number; missions: Mission[] }>('/api/missions')
  },

  createMission(payload: { title: string; description: string }) {
    return request<{ success: boolean; mission: Mission }>('/api/missions', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  getMission(missionId: string) {
    return request<{ mission: Mission }>(`/api/missions/${encodeURIComponent(missionId)}`)
  },

  updateMissionStatus(missionId: string, status: MissionStatus) {
    return request<{ success: boolean; mission: Mission }>(
      `/api/missions/${encodeURIComponent(missionId)}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      },
    )
  },

  getRulePlan(missionId: string) {
    return request<{ success: boolean; plan: RuleRecoveryPlan }>(
      `/api/missions/${encodeURIComponent(missionId)}/plan`,
    )
  },

  createRulePlan(missionId: string) {
    return request<{ success: boolean; mission_id?: string; plan: RuleRecoveryPlan }>(
      `/api/missions/${encodeURIComponent(missionId)}/plan`,
      { method: 'POST' },
    )
  },

  getAiPlan(missionId: string) {
    return request<{ success: boolean; plan: AiRecoveryPlan }>(
      `/api/missions/${encodeURIComponent(missionId)}/ai-plan`,
    )
  },

  createAiPlan(missionId: string) {
    return request<{
      success: boolean
      cached: boolean
      mission_id?: string
      plan: AiRecoveryPlan
    }>(`/api/missions/${encodeURIComponent(missionId)}/ai-plan`, {
      method: 'POST',
    })
  },

  listApprovals(missionId: string) {
    return request<{ count: number; approvals: ApprovalRecord[] }>(
      `/api/missions/${encodeURIComponent(missionId)}/approvals`,
    )
  },

  createApproval(missionId: string, payload: { action: string; details: string; task_id?: string }) {
    return request<{
      success: boolean
      duplicate?: boolean
      message: string
      approval: ApprovalRecord
    }>(`/api/missions/${encodeURIComponent(missionId)}/approvals`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  decideApproval(
    missionId: string,
    approvalId: string,
    decision: 'approved' | 'rejected',
  ) {
    return request<{
      success: boolean
      approval_id: string
      decision: string
      decided_at: string
      execution: string
      message: string
    }>(
      `/api/missions/${encodeURIComponent(missionId)}/approvals/${encodeURIComponent(approvalId)}/decision`,
      {
        method: 'POST',
        body: JSON.stringify({ decision }),
      },
    )
  },

  listEvidence(missionId: string) {
    return request<{ count: number; evidence: EvidenceFile[] }>(
      `/api/missions/${encodeURIComponent(missionId)}/evidence`,
    )
  },

  uploadEvidence(
    missionId: string,
    file: File,
    onProgress?: (percent: number) => void,
  ): Promise<{ success: boolean; message: string; evidence: EvidenceFile }> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open(
        'POST',
        buildUrl(`/api/missions/${encodeURIComponent(missionId)}/evidence`),
      )

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) {
          onProgress(Math.round((event.loaded / event.total) * 100))
        }
      }

      xhr.onload = () => {
        let parsed: unknown = null
        try {
          parsed = JSON.parse(xhr.responseText)
        } catch {
          parsed = null
        }

        if (xhr.status >= 200 && xhr.status < 300) {
          const data = parsed as { success: boolean; message: string; evidence: Record<string, unknown> }
          const ev = data.evidence
          resolve({
            success: data.success,
            message: data.message,
            evidence: {
              id: String(ev.id),
              mission_id: String(ev.mission_id),
              original_filename: String(ev.filename ?? ev.original_filename ?? file.name),
              filename: String(ev.filename ?? ev.original_filename ?? file.name),
              content_type: String(ev.content_type ?? file.type),
              file_size: Number(ev.size_bytes ?? ev.file_size ?? file.size),
              size_bytes: Number(ev.size_bytes ?? ev.file_size ?? file.size),
              sha256: String(ev.sha256 ?? ''),
              verification_status: String(ev.verification_status ?? 'unverified'),
              created_at: String(ev.created_at ?? new Date().toISOString()),
            },
          })
        } else {
          reject(
            new ApiError(
              parseErrorMessage(parsed, `Upload failed with HTTP ${xhr.status}`),
              xhr.status,
              parsed,
            ),
          )
        }
      }

      xhr.onerror = () => {
        reject(new ApiError('Network error while uploading evidence file.', 0))
      }

      const formData = new FormData()
      formData.append('file', file)
      xhr.send(formData)
    })
  },

  submitDocumentProcessing(evidenceId: string, consent: boolean) {
    return request<DocProcessingJob>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/process`,
      {
        method: 'POST',
        body: JSON.stringify({ consent }),
      },
    )
  },

  getDocumentProcessingStatus(evidenceId: string) {
    return request<DocProcessingJob>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/process`,
    )
  },

  getDocumentProcessingResults(evidenceId: string) {
    return request<DocResultsResponse>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/results`,
    )
  },

  listEvidenceClaims(evidenceId: string) {
    return request<EvidenceClaimsResponse>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/claims`,
    )
  },

  reviewEvidenceClaim(
    evidenceId: string,
    claimId: string,
    payload: {
      decision: 'CONFIRMED' | 'REJECTED'
      note?: string
      override_previous?: boolean
    },
  ) {
    return request<{
      success: boolean
      claim: ExtractedClaim
      audit_entry: ClaimReviewAuditEntry
      document_verification_status: string
      execution: string
      message: string
    }>(
      `/api/evidence/${encodeURIComponent(evidenceId)}/claims/${encodeURIComponent(claimId)}/review`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  getConversationIntelligence(missionId: string) {
    return request<ConversationIntelligence>(
      `/api/missions/${encodeURIComponent(missionId)}/conversation-intelligence`,
    )
  },

  getOrchestrator(missionId: string) {
    return request<MissionOrchestrator>(
      `/api/missions/${encodeURIComponent(missionId)}/orchestrator`,
    )
  },

  createAutonomousPlan(missionId: string) {
    return request<{
      success: boolean
      cached: boolean
      mission_id?: string
      plan: AutonomousPlanSummary
      message?: string
    }>(`/api/missions/${encodeURIComponent(missionId)}/autonomous-plan`, {
      method: 'POST',
    })
  },

  getAutonomousPlan(missionId: string) {
    return request<{ success: boolean; plan: AutonomousPlanSummary }>(
      `/api/missions/${encodeURIComponent(missionId)}/autonomous-plan`,
    )
  },

  listRecoveryTasks(missionId: string) {
    return request<{
      success: boolean
      mission_id: string
      count: number
      summary: { total: number; by_status: Record<string, number>; approval_required: number }
      tasks: RecoveryTaskRecord[]
    }>(`/api/missions/${encodeURIComponent(missionId)}/recovery-tasks`)
  },

  createVoiceSession(payload: {
    mission_id: string
    language_code?: string
    consent: boolean
    household_context?: Record<string, unknown> | null
  }) {
    return request<VoiceSessionCreateResponse>('/api/voice/sessions', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  getVoiceSession(sessionId: string, missionId?: string) {
    const query = missionId ? `?mission_id=${encodeURIComponent(missionId)}` : ''
    return request<{ success: boolean; session: VoiceSession; turns: VoiceTurn[] }>(
      `/api/voice/sessions/${encodeURIComponent(sessionId)}${query}`,
    )
  },

  listVoiceTurns(sessionId: string, missionId?: string) {
    const query = missionId ? `?mission_id=${encodeURIComponent(missionId)}` : ''
    return request<{ success: boolean; session_id: string; count: number; turns: VoiceTurn[] }>(
      `/api/voice/sessions/${encodeURIComponent(sessionId)}/turns${query}`,
    )
  },

  endVoiceSession(sessionId: string, missionId?: string) {
    const query = missionId ? `?mission_id=${encodeURIComponent(missionId)}` : ''
    return request<{ success: boolean; session: VoiceSession; message: string }>(
      `/api/voice/sessions/${encodeURIComponent(sessionId)}/end${query}`,
      { method: 'POST' },
    )
  },

  confirmVoiceTurn(sessionId: string, turnId: string, confirm: boolean) {
    return request<{
      success: boolean
      turn: VoiceTurn
      execution: string
      message: string
    }>(
      `/api/voice/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(turnId)}/confirm`,
      {
        method: 'POST',
        body: JSON.stringify({ confirm }),
      },
    )
  },

  async streamVoiceTurn(
    sessionId: string,
    payload: { transcript: string; client_turn_id: string },
    handlers: {
      onEvent: (event: VoiceTurnEvent) => void
      signal?: AbortSignal
    },
  ): Promise<void> {
    const response = await fetch(
      buildUrl(`/api/voice/sessions/${encodeURIComponent(sessionId)}/turns`),
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: handlers.signal,
      },
    )

    if (!response.ok) {
      let data: unknown = null
      try {
        data = await response.json()
      } catch {
        data = null
      }
      throw new ApiError(
        parseErrorMessage(data, `Voice turn failed with HTTP ${response.status}`),
        response.status,
        (data as Record<string, unknown> | null)?.detail ?? data,
      )
    }

    if (!response.body) {
      throw new ApiError('Voice turn stream is unavailable in this browser.', 0)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let newlineIndex = buffer.indexOf('\n')
      while (newlineIndex >= 0) {
        const line = buffer.slice(0, newlineIndex).trim()
        buffer = buffer.slice(newlineIndex + 1)
        if (line) {
          try {
            handlers.onEvent(JSON.parse(line) as VoiceTurnEvent)
          } catch {
            // ignore malformed NDJSON lines
          }
        }
        newlineIndex = buffer.indexOf('\n')
      }
    }

    const tail = buffer.trim()
    if (tail) {
      try {
        handlers.onEvent(JSON.parse(tail) as VoiceTurnEvent)
      } catch {
        // ignore malformed NDJSON tail
      }
    }
  },
}

export function buildVoiceSttWsUrl(sessionId: string, missionId?: string): string {
  const base = getApiBaseUrl()
  const path = `/api/voice/sessions/${encodeURIComponent(sessionId)}/stt${
    missionId ? `?mission_id=${encodeURIComponent(missionId)}` : ''
  }`
  if (base) {
    return `${base.replace(/^http/, 'ws')}${path}`
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${path}`
}
