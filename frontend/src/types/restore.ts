export type NavRoute =
  | 'mission-control'
  | 'command-center'
  | 'household-twin'
  | 'evidence-vault'
  | 'document-intelligence'
  | 'ai-planner'
  | 'approval-center'
  | 'autonomous-activity'
  | 'recovery-timeline'
  | 'voice-recovery'
  | 'settings'

export type MissionStatus =
  | 'received'
  | 'planning'
  | 'awaiting_approval'
  | 'in_progress'
  | 'verification'
  | 'completed'
  | 'blocked'

export interface Mission {
  id: string
  title: string
  description: string
  status: MissionStatus | string
  created_at: string
  updated_at?: string
}

export interface RulePlanStep {
  step: number
  title: string
  action: string
  status: string
  approval_required: boolean
}

export interface RuleRecoveryPlan {
  planner_version: string
  planning_mode: string
  created_at: string
  household_description: string
  evidence_categories: string[]
  steps: RulePlanStep[]
  safety_rules: string[]
  mission_status: string
}

export interface EvidenceCategory {
  name: string
  reason: string
  priority: 'high' | 'medium' | 'low' | string
}

export interface AiPlanStep {
  step: number
  title: string
  action: string
  requires_user_input: boolean
  approval_required: boolean
  status: string
}

export interface AiRecoveryPlan {
  summary: string
  affected_domains: string[]
  evidence_categories: EvidenceCategory[]
  missing_information: string[]
  risk_flags: string[]
  steps: AiPlanStep[]
  verification_requirements: string[]
  planning_mode: string
  model: string
  human_approval_required: boolean
}

export interface EvidenceFile {
  id: string
  mission_id: string
  original_filename: string
  filename?: string
  content_type: string
  file_size: number
  size_bytes?: number
  sha256: string
  verification_status: 'unverified' | 'verified' | 'rejected' | string
  created_at: string
  verification_note?: string | null
  verification_decided_at?: string | null
}

export interface ApprovalRecord {
  id: string
  mission_id: string
  action: string
  details: string
  status: 'pending' | 'approved' | 'rejected' | string
  requested_at: string
  decided_at?: string | null
  task_id?: string | null
  task_title?: string | null
  source?: string | null
}

export interface DocProcessingJob {
  success?: boolean
  cached?: boolean
  processing_id?: string
  evidence_id: string
  job_id: string
  run_id?: string | null
  status: string
  phase?: string | null
  consent_granted?: boolean
  consent_status?: 'granted' | 'awaiting_consent' | string
  progress?: number | string | Record<string, unknown> | null
  documents?: unknown[] | null
  error?: { message?: string; code?: string; [key: string]: unknown } | string | null
  consent_recorded_at?: string | null
  updated_at?: string | null
  message?: string
}

export interface DocTextBlock {
  block_id?: string | null
  text?: string | null
  reading_order?: number | null
  layout_tag?: string | null
}

export interface DocPage {
  page_num?: number | null
  status?: string | null
  text_blocks: DocTextBlock[]
}

export interface DocResultsResponse {
  success: boolean
  cached: boolean
  evidence_id: string
  verification_status: string
  message?: string
  results: {
    type?: string | null
    job_id?: string | null
    documents?: Array<Record<string, unknown>>
    pages: DocPage[]
  }
}

export type ClaimStatus = 'UNREVIEWED' | 'CONFIRMED' | 'REJECTED'

export interface ExtractedClaim {
  id: string
  evidence_id: string
  mission_id: string
  source_document: string
  source_sha256: string
  page_num: number | null
  block_id: string | null
  reading_order: number | null
  layout_tag: string | null
  extracted_value: string
  verification_status: ClaimStatus | string
  reviewer_decision: string | null
  reviewer_identity: string | null
  reviewer_note: string | null
  reviewed_at: string | null
  created_at: string
  updated_at: string
}

export interface ClaimReviewAuditEntry {
  id: string
  claim_id: string
  evidence_id: string
  mission_id: string
  previous_status: string
  new_status: string
  decision: string
  reviewer_identity: string
  reviewer_note: string | null
  document_sha256: string
  decided_at: string
}

export interface ClaimSummary {
  total: number
  unreviewed: number
  confirmed: number
  rejected: number
}

export interface EvidenceClaimsResponse {
  success: boolean
  evidence_id: string
  source_document: string
  document_sha256: string
  document_verification_status: string
  reviewer_identity_notice: string
  authenticity_notice: string
  summary: ClaimSummary
  claims: ExtractedClaim[]
  audit_trail: ClaimReviewAuditEntry[]
}

export interface HealthResponse {
  status: string
  service: string
}

export type ActivityCategory =
  | 'mission'
  | 'planning'
  | 'evidence'
  | 'document_ai'
  | 'approval'

export interface ActivityEvent {
  id: string
  category: ActivityCategory
  title: string
  description: string
  timestamp: string
  status: 'neutral' | 'success' | 'warning' | 'error' | 'accent'
  source: string
  badge?: string
  metadata?: string
}

export interface ToastMessage {
  id: string
  type: 'success' | 'error' | 'warning' | 'info'
  title: string
  message?: string
}

export interface VoiceSession {
  id: string
  mission_id: string
  status: 'open' | 'ended' | string
  language_code: string
  consent_at: string
  created_at: string
  ended_at: string | null
  last_activity_at: string
  turn_count: number
  has_household_context: boolean
}

export interface VoiceSessionCreateResponse {
  success: boolean
  session: VoiceSession
  consent: {
    granted: boolean
    recorded_at: string
    notice: string
  }
}

export interface VoiceTurn {
  id: string
  session_id: string
  mission_id: string
  client_turn_id: string
  turn_index: number
  user_transcript: string
  assistant_reply: string | null
  tool: {
    name: string
    args: Record<string, unknown> | null
    result: Record<string, unknown> | null
    status: string
  } | null
  tool_status: string
  risk_flags: string[]
  execution: string
  status: string
  error: string | null
  created_at: string
}

export interface VoiceStagedFact {
  key: string
  value: string
}

export type VoiceTurnEvent =
  | {
      type: 'meta'
      duplicate: boolean
      turn_id: string
      turn_index: number
      client_turn_id: string
      user_transcript: string
      assistant_text: string | null
      tool: { name: string; status: string; result: Record<string, unknown> | null } | null
      staged_facts: VoiceStagedFact[] | null
      risk_flags: string[]
      execution: string
      detected_language?: string | null
      memory?: {
        answered_topics?: string[]
        recorded_facts?: Array<{ key: string; value: string; provenance: string }>
        questions_asked?: string[]
      } | null
    }
  | { type: 'audio'; data: string }
  | { type: 'error'; code: string; message: string }
  | { type: 'done'; status: 'completed' | 'error'; turn_id?: string }

export type VoiceSttEvent =
  | { type: 'session_begin'; language?: string }
  | { type: 'partial'; text: string }
  | { type: 'final'; text: string; language?: string }
  | { type: 'vad'; state: string }
  | { type: 'pong' }
  | { type: 'session_end'; audio_duration_s?: number }
  | { type: 'error'; code: string; message: string; fatal?: boolean }
  | {
      type: 'stt_window_reset'
      reason?: string
      window?: number
      message?: string
    }
  | {
      type: 'stt_reconnecting'
      attempt?: number
      message?: string
    }

export type ConversationProvenance =
  | 'USER_STATED'
  | 'AI_INFERRED'
  | 'EVIDENCE_SUPPORTED'
  | 'UNKNOWN'
  | string

export interface ConversationFact {
  id?: string
  mission_id?: string
  fact_key: string
  fact_value: string
  provenance: ConversationProvenance
  source?: string
  source_ref?: string | null
  created_at?: string
  updated_at?: string
}

export interface ConversationQuestion {
  id?: string
  topic: string
  status: 'asked' | 'answered' | string
  answer_summary?: string | null
  source_turn_id?: string | null
  asked_at?: string
  updated_at?: string
}

export interface RecoveryTaskRecord {
  id: string
  mission_id?: string
  title: string
  detail?: string | null
  source?: string
  status: string
  approval_required?: boolean
  depends_on?: string[] | string | null
  order_index?: number | null
  created_at?: string
  updated_at?: string
}

export interface AutonomousPlanTask {
  id: string
  order?: number
  title: string
  detail?: string
  status?: string
  approval_required?: boolean
  depends_on?: string[]
  execution?: string
}

export interface AutonomousPlanSummary {
  exists: boolean
  plan_version?: string
  planning_mode?: string
  created_at?: string
  recovery_objective?: string
  counts?: Record<string, number>
  tasks: AutonomousPlanTask[]
  official_procedures_to_verify?: Array<{
    document: string
    verification_step: string
    status: string
    submitted?: boolean
    note?: string
  }>
  safety_guarantees?: string[]
}

export interface ConversationIntelligence {
  success: boolean
  mission_id: string
  mission_title: string
  generated_at: string
  memory: {
    summary: string
    fact_count: number
    by_provenance: Record<string, number>
    facts: ConversationFact[]
    provenance_legend: Record<string, string>
  }
  questions: {
    answered: ConversationQuestion[]
    open: ConversationQuestion[]
    missing_topics: Array<{ topic: string; label: string }>
  }
  recovery_tasks: {
    total: number
    by_status: Record<string, number>
    approval_required: number
    tasks: RecoveryTaskRecord[]
  }
  evidence: {
    available: Array<Record<string, unknown>>
    required: Array<Record<string, unknown>>
    missing: Array<Record<string, unknown>>
    available_count: number
    missing_count: number
  }
  approvals: {
    pending: ApprovalRecord[]
    decided: ApprovalRecord[]
    pending_count: number
    decided_count: number
  }
  language: {
    session_language: string | null
    detected_language: string | null
    recent_sessions: Array<Record<string, unknown>>
  }
  recovery_plan: AutonomousPlanSummary
  notice: string
}

export type LifecycleStageId =
  | 'DISASTER_REPORTED'
  | 'HOUSEHOLD_ASSESSMENT'
  | 'EVIDENCE_COLLECTION'
  | 'DOCUMENT_IDENTIFICATION'
  | 'RECOVERY_PLANNING'
  | 'TASK_PREPARATION'
  | 'AWAITING_APPROVAL'
  | 'AUTHORIZED_ACTION'
  | 'OUTCOME_VERIFICATION'
  | 'RECOVERY_COMPLETED'

export interface LifecycleStageInfo {
  id: LifecycleStageId
  label: string
  index: number
  status: 'completed' | 'current' | 'upcoming'
}

export interface OrchestratorProgress {
  percent: number
  stage_index: number
  stages_total: number
  tasks_total: number
  tasks_completed: number
  task_completion_percent: number
}

export interface OrchestratorRecommendedAction {
  type: string
  label: string
  target_id: string | null
  category: string | null
}

export interface OrchestratorDecision {
  mission_id: string
  current_stage: LifecycleStageId
  decided_at: string
  emergency_mode: boolean
  recommended_action: OrchestratorRecommendedAction | null
  reason: string
  supporting_facts: Array<{ key: string; value: string; provenance: ConversationProvenance }>
  evidence_references: Array<{
    evidence_id: string
    filename: string | null
    verification_status: string
  }>
  confidence: 'low' | 'medium' | 'high' | string
  missing_information: string[]
  requires_human_approval: boolean
  blocked_tasks: Array<{ id: string; title: string; category: string; depends_on: string[] }>
  pending_approvals: Array<{ id: string; action: string; task_id: string | null }>
  verified_outcomes_count: number
  notice: string
}

export interface OrchestratorPriorityTask {
  id: string
  title: string
  status: string
  category: string
  score: number
  emergency: boolean
  blocked: boolean
  approval_required: boolean
}

export interface OrchestratorEvent {
  id: string
  mission_id: string
  event_type: string
  source: string
  dedupe_key?: string | null
  created_at: string
  payload: Record<string, unknown>
}

export interface EvidenceGapItem {
  name: string
  status?: string
  provenance?: ConversationProvenance
  matching_evidence_ids: string[]
  evidence_status: string
}

export interface VerifiedOutcome {
  type: 'claim_confirmed' | 'evidence_verified' | string
  claim_id?: string
  evidence_id: string
  value?: string
  filename?: string
  decided_at?: string | null
}

export interface MissionOrchestrator {
  success: boolean
  mission_id: string
  generated_at: string
  mission: Mission
  lifecycle: {
    current_stage: LifecycleStageId
    label: string
    stages: LifecycleStageInfo[]
    allowed_next: LifecycleStageId[]
  }
  progress: OrchestratorProgress
  decision: OrchestratorDecision
  priorities: { emergency_mode: boolean; tasks: OrchestratorPriorityTask[] }
  critical_missing_evidence: EvidenceGapItem[]
  blocked_tasks: OrchestratorDecision['blocked_tasks']
  pending_approvals: ApprovalRecord[]
  decided_approvals_count: number
  verified_outcomes: VerifiedOutcome[]
  missing_information: string[]
  missing_topics: Array<{ topic: string; label?: string }>
  recent_events: OrchestratorEvent[]
  notice: string
}
