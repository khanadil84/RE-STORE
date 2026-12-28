import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, ApiError, getApiBaseUrl, setApiBaseUrl } from '../lib/api'
import { buildActivityEvents } from '../lib/format'
import type {
  ActivityEvent,
  AiRecoveryPlan,
  ApprovalRecord,
  DocProcessingJob,
  DocResultsResponse,
  EvidenceFile,
  HealthResponse,
  Mission,
  MissionStatus,
  NavRoute,
  RuleRecoveryPlan,
  ToastMessage,
} from '../types/restore'

interface MissionAggregate {
  evidenceCount: number
  unverifiedCount: number
  pendingApprovals: number
  totalApprovals: number
}

interface RestoreContextValue {
  route: NavRoute
  setRoute: (route: NavRoute) => void
  selectedEvidenceIdForDocAI: string | null
  openEvidenceInDocAI: (evidenceId: string) => void

  apiBaseUrl: string
  updateApiBaseUrl: (url: string) => Promise<boolean>

  health: HealthResponse | null
  connectionState: 'checking' | 'connected' | 'offline'
  lastHealthCheck: string | null
  refreshHealth: () => Promise<boolean>

  missions: Mission[]
  activeMissionId: string | null
  activeMission: Mission | null
  setActiveMissionId: (id: string) => void
  loadingMissions: boolean

  rulePlan: RuleRecoveryPlan | null
  aiPlan: AiRecoveryPlan | null
  evidence: EvidenceFile[]
  approvals: ApprovalRecord[]
  docJobs: Record<string, DocProcessingJob>
  docResults: Record<string, DocResultsResponse>
  loadingMissionData: boolean
  missionError: string | null

  aggregates: Record<string, MissionAggregate>
  totalPendingApprovals: number
  totalEvidenceCount: number
  totalUnverifiedCount: number

  activities: ActivityEvent[]

  newMissionModalOpen: boolean
  setNewMissionModalOpen: (open: boolean) => void

  toasts: ToastMessage[]
  addToast: (toast: Omit<ToastMessage, 'id'>) => void
  dismissToast: (id: string) => void

  refreshAll: () => Promise<void>
  refreshMissionData: (missionId?: string) => Promise<void>
  createMission: (title: string, description: string) => Promise<Mission | null>
  updateMissionStatus: (missionId: string, status: MissionStatus) => Promise<boolean>
  generateRulePlan: (missionId: string) => Promise<boolean>
  generateAiPlan: (missionId: string) => Promise<boolean>
  uploadEvidence: (
    missionId: string,
    file: File,
    onProgress?: (percent: number) => void,
  ) => Promise<EvidenceFile | null>
  submitDocProcessing: (evidenceId: string, consent: boolean) => Promise<DocProcessingJob | null>
  refreshDocStatus: (evidenceId: string, silent?: boolean) => Promise<DocProcessingJob | null>
  fetchDocResults: (evidenceId: string, silent?: boolean) => Promise<DocResultsResponse | null>
  createApproval: (missionId: string, action: string, details: string) => Promise<boolean>
  decideApproval: (
    missionId: string,
    approvalId: string,
    decision: 'approved' | 'rejected',
  ) => Promise<boolean>
}

const RestoreContext = createContext<RestoreContextValue | null>(null)

const ACTIVE_MISSION_STORAGE_KEY = 'restore_active_mission_id'

export function RestoreProvider({ children }: { children: React.ReactNode }) {
  const [route, setRoute] = useState<NavRoute>('mission-control')
  const [selectedEvidenceIdForDocAI, setSelectedEvidenceIdForDocAI] = useState<string | null>(null)

  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(() => getApiBaseUrl())
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [connectionState, setConnectionState] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [lastHealthCheck, setLastHealthCheck] = useState<string | null>(null)

  const [missions, setMissions] = useState<Mission[]>([])
  const [activeMissionId, setActiveMissionIdState] = useState<string | null>(() => {
    try {
      return localStorage.getItem(ACTIVE_MISSION_STORAGE_KEY)
    } catch {
      return null
    }
  })
  const [loadingMissions, setLoadingMissions] = useState(true)

  const [rulePlan, setRulePlan] = useState<RuleRecoveryPlan | null>(null)
  const [aiPlan, setAiPlan] = useState<AiRecoveryPlan | null>(null)
  const [evidence, setEvidence] = useState<EvidenceFile[]>([])
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([])
  const [docJobs, setDocJobs] = useState<Record<string, DocProcessingJob>>({})
  const [docResults, setDocResults] = useState<Record<string, DocResultsResponse>>({})
  const [loadingMissionData, setLoadingMissionData] = useState(false)
  const [missionError, setMissionError] = useState<string | null>(null)

  const [aggregates, setAggregates] = useState<Record<string, MissionAggregate>>({})
  const [newMissionModalOpen, setNewMissionModalOpen] = useState(false)
  const [toasts, setToasts] = useState<ToastMessage[]>([])

  const addToast = useCallback((toast: Omit<ToastMessage, 'id'>) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    setToasts((prev) => [...prev.slice(-4), { ...toast, id }])
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id))
    }, 5000)
  }, [])

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const setActiveMissionId = useCallback((id: string) => {
    setActiveMissionIdState(id)
    try {
      localStorage.setItem(ACTIVE_MISSION_STORAGE_KEY, id)
    } catch {
      // ignore
    }
  }, [])

  const refreshHealth = useCallback(async (baseOverride?: string) => {
    try {
      const res = await api.checkHealth(baseOverride)
      setHealth(res)
      setConnectionState(res.status === 'healthy' ? 'connected' : 'offline')
      setLastHealthCheck(new Date().toISOString())
      return res.status === 'healthy'
    } catch {
      setHealth(null)
      setConnectionState('offline')
      setLastHealthCheck(new Date().toISOString())
      return false
    }
  }, [])

  const refreshAggregates = useCallback(async (missionList: Mission[]) => {
    const next: Record<string, MissionAggregate> = {}
    await Promise.all(
      missionList.map(async (mission) => {
        try {
          const [evRes, apRes] = await Promise.all([
            api.listEvidence(mission.id),
            api.listApprovals(mission.id),
          ])
          next[mission.id] = {
            evidenceCount: evRes.evidence.length,
            unverifiedCount: evRes.evidence.filter((e) => e.verification_status === 'unverified').length,
            pendingApprovals: apRes.approvals.filter((a) => a.status === 'pending').length,
            totalApprovals: apRes.approvals.length,
          }
        } catch {
          next[mission.id] = {
            evidenceCount: 0,
            unverifiedCount: 0,
            pendingApprovals: 0,
            totalApprovals: 0,
          }
        }
      }),
    )
    setAggregates(next)
  }, [])

  const refreshMissions = useCallback(async () => {
    setLoadingMissions(true)
    try {
      const res = await api.listMissions()
      setMissions(res.missions)
      setMissionError(null)
      if (res.missions.length > 0) {
        setActiveMissionIdState((current) => {
          if (current && res.missions.some((m) => m.id === current)) return current
          const fallback = res.missions[0].id
          try {
            localStorage.setItem(ACTIVE_MISSION_STORAGE_KEY, fallback)
          } catch {
            // ignore
          }
          return fallback
        })
      } else {
        setActiveMissionIdState(null)
      }
      void refreshAggregates(res.missions)
    } catch (err) {
      setMissionError(err instanceof Error ? err.message : 'Unable to reach RE:STORE API')
    } finally {
      setLoadingMissions(false)
    }
  }, [refreshAggregates])

  const refreshMissionData = useCallback(
    async (targetId?: string) => {
      const id = targetId ?? activeMissionId
      if (!id) {
        setRulePlan(null)
        setAiPlan(null)
        setEvidence([])
        setApprovals([])
        return
      }
      setLoadingMissionData(true)
      try {
        const [ruleRes, aiRes, evRes, apRes] = await Promise.allSettled([
          api.getRulePlan(id),
          api.getAiPlan(id),
          api.listEvidence(id),
          api.listApprovals(id),
        ])

        setRulePlan(ruleRes.status === 'fulfilled' ? ruleRes.value.plan : null)
        setAiPlan(aiRes.status === 'fulfilled' ? aiRes.value.plan : null)

        const evidenceList = evRes.status === 'fulfilled' ? evRes.value.evidence : []
        const approvalsList = apRes.status === 'fulfilled' ? apRes.value.approvals : []

        setEvidence(evidenceList)
        setApprovals(approvalsList)

        setAggregates((prev) => ({
          ...prev,
          [id]: {
            evidenceCount: evidenceList.length,
            unverifiedCount: evidenceList.filter((e) => e.verification_status === 'unverified').length,
            pendingApprovals: approvalsList.filter((a) => a.status === 'pending').length,
            totalApprovals: approvalsList.length,
          },
        }))

        if (evidenceList.length > 0) {
          setSelectedEvidenceIdForDocAI((prev) =>
            prev && evidenceList.some((e) => e.id === prev) ? prev : evidenceList[0].id,
          )
        }
      } finally {
        setLoadingMissionData(false)
      }
    },
    [activeMissionId],
  )

  const refreshAll = useCallback(async () => {
    await refreshHealth()
    await refreshMissions()
    if (activeMissionId) {
      await refreshMissionData(activeMissionId)
    }
  }, [refreshHealth, refreshMissions, refreshMissionData, activeMissionId])

  useEffect(() => {
    void refreshHealth()
    void refreshMissions()
    const interval = window.setInterval(() => {
      void refreshHealth()
    }, 20000)
    return () => window.clearInterval(interval)
  }, [refreshHealth, refreshMissions])

  useEffect(() => {
    if (activeMissionId) {
      void refreshMissionData(activeMissionId)
    }
  }, [activeMissionId, refreshMissionData])

  const updateApiBaseUrl = useCallback(
    async (url: string) => {
      const normalized = setApiBaseUrl(url)
      setApiBaseUrlState(normalized)
      const ok = await refreshHealth(normalized)
      if (ok) {
        addToast({
          type: 'success',
          title: 'Backend connected',
          message: normalized || 'Using Vite proxy (/api → http://127.0.0.1:8000)',
        })
        await refreshMissions()
      } else {
        addToast({
          type: 'error',
          title: 'Connection failed',
          message: 'RE:STORE backend did not respond at /health.',
        })
      }
      return ok
    },
    [refreshHealth, refreshMissions, addToast],
  )

  const openEvidenceInDocAI = useCallback((evidenceId: string) => {
    setSelectedEvidenceIdForDocAI(evidenceId)
    setRoute('document-intelligence')
  }, [])

  const createMission = useCallback(
    async (title: string, description: string) => {
      try {
        const res = await api.createMission({ title, description })
        addToast({
          type: 'success',
          title: 'Mission created',
          message: `${res.mission.title} is ready for evidence intake and planning.`,
        })
        await refreshMissions()
        setActiveMissionId(res.mission.id)
        return res.mission
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Failed to create mission',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return null
      }
    },
    [addToast, refreshMissions, setActiveMissionId],
  )

  const updateMissionStatus = useCallback(
    async (missionId: string, status: MissionStatus) => {
      try {
        const res = await api.updateMissionStatus(missionId, status)
        setMissions((prev) => prev.map((m) => (m.id === missionId ? res.mission : m)))
        addToast({
          type: 'success',
          title: 'Mission status updated',
          message: `Status changed to ${status.replace(/_/g, ' ').toUpperCase()}.`,
        })
        return true
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Status update failed',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return false
      }
    },
    [addToast],
  )

  const generateRulePlan = useCallback(
    async (missionId: string) => {
      try {
        const res = await api.createRulePlan(missionId)
        setRulePlan(res.plan)
        addToast({
          type: 'success',
          title: 'Baseline plan ready',
          message: `Rule-based plan generated with ${res.plan.steps.length} steps.`,
        })
        await refreshMissions()
        return true
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Plan generation failed',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return false
      }
    },
    [addToast, refreshMissions],
  )

  const generateAiPlan = useCallback(
    async (missionId: string) => {
      try {
        const res = await api.createAiPlan(missionId)
        setAiPlan(res.plan)
        addToast({
          type: 'success',
          title: res.cached ? 'Loaded cached Sarvam AI plan' : 'Sarvam AI plan generated',
          message: `Model: ${res.plan.model} — review all suggestions before acting.`,
        })
        await refreshMissionData(missionId)
        return true
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Sarvam AI planner error',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return false
      }
    },
    [addToast, refreshMissionData],
  )

  const uploadEvidence = useCallback(
    async (missionId: string, file: File, onProgress?: (percent: number) => void) => {
      try {
        const res = await api.uploadEvidence(missionId, file, onProgress)
        addToast({
          type: 'success',
          title: 'Evidence stored securely',
          message: `${res.evidence.original_filename} saved as UNVERIFIED. No AI processing occurred.`,
        })
        await refreshMissionData(missionId)
        return res.evidence
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Upload failed',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return null
      }
    },
    [addToast, refreshMissionData],
  )

  const mergeDocJob = useCallback((existing: DocProcessingJob | undefined, incoming: DocProcessingJob): DocProcessingJob => {
    return {
      ...existing,
      ...incoming,
      job_id: incoming.job_id || existing?.job_id || '',
      run_id: incoming.run_id ?? existing?.run_id ?? null,
      phase: incoming.phase !== undefined ? incoming.phase : existing?.phase ?? null,
      consent_granted:
        incoming.consent_granted !== undefined
          ? incoming.consent_granted
          : existing?.consent_granted ?? Boolean(incoming.consent_recorded_at || existing?.consent_recorded_at),
      consent_status:
        incoming.consent_status ??
        existing?.consent_status ??
        (incoming.consent_recorded_at || existing?.consent_recorded_at ? 'granted' : undefined),
      consent_recorded_at: incoming.consent_recorded_at ?? existing?.consent_recorded_at ?? null,
      error: incoming.error !== undefined ? incoming.error : null,
    }
  }, [])

  const submitDocProcessing = useCallback(
    async (evidenceId: string, consent: boolean) => {
      try {
        const job = await api.submitDocumentProcessing(evidenceId, consent)
        setDocJobs((prev) => ({
          ...prev,
          [evidenceId]: mergeDocJob(prev[evidenceId], job),
        }))
        addToast({
          type: job.cached ? 'info' : 'success',
          title: job.cached ? 'Existing job located' : 'Submitted to Sarvam Document AI',
          message: job.message || `Job ${job.job_id} status: ${job.status}`,
        })
        return job
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Document AI submission blocked',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return null
      }
    },
    [addToast, mergeDocJob],
  )

  const refreshDocStatus = useCallback(
    async (evidenceId: string, silent = false) => {
      try {
        const job = await api.getDocumentProcessingStatus(evidenceId)
        setDocJobs((prev) => ({
          ...prev,
          [evidenceId]: mergeDocJob(prev[evidenceId], job),
        }))
        return job
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          return null
        }
        if (!silent) {
          addToast({
            type: 'error',
            title: 'Status check failed',
            message: err instanceof Error ? err.message : 'Unknown error',
          })
        }
        return null
      }
    },
    [addToast, mergeDocJob],
  )

  const fetchDocResults = useCallback(
    async (evidenceId: string, silent = false) => {
      try {
        const results = await api.getDocumentProcessingResults(evidenceId)
        setDocResults((prev) => ({ ...prev, [evidenceId]: results }))
        if (!silent) {
          addToast({
            type: 'info',
            title: 'Parsed text retrieved',
            message: 'Document output remains UNVERIFIED until human review.',
          })
        }
        return results
      } catch (err) {
        if (!silent) {
          addToast({
            type: 'warning',
            title: 'Results not ready',
            message: err instanceof Error ? err.message : 'Processing may still be running.',
          })
        }
        return null
      }
    },
    [addToast],
  )

  const createApproval = useCallback(
    async (missionId: string, action: string, details: string) => {
      try {
        const res = await api.createApproval(missionId, { action, details })
        if (res.duplicate) {
          addToast({
            type: 'warning',
            title: 'Duplicate request skipped',
            message:
              'An identical approval request is already pending. No new request was created.',
          })
        } else {
          addToast({
            type: 'success',
            title: 'Approval request created',
            message: 'Awaiting human review. No external action has been executed.',
          })
        }
        await refreshMissions()
        await refreshMissionData(missionId)
        return true
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Unable to create approval',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return false
      }
    },
    [addToast, refreshMissions, refreshMissionData],
  )

  const decideApproval = useCallback(
    async (missionId: string, approvalId: string, decision: 'approved' | 'rejected') => {
      try {
        const res = await api.decideApproval(missionId, approvalId, decision)
        addToast({
          type: decision === 'approved' ? 'success' : 'warning',
          title: `Decision recorded: ${decision.toUpperCase()}`,
          message: `${res.message} (execution: ${res.execution})`,
        })
        await refreshMissionData(missionId)
        return true
      } catch (err) {
        addToast({
          type: 'error',
          title: 'Decision failed',
          message: err instanceof Error ? err.message : 'Unknown error',
        })
        return false
      }
    },
    [addToast, refreshMissionData],
  )

  const activeMission = useMemo(
    () => missions.find((m) => m.id === activeMissionId) ?? null,
    [missions, activeMissionId],
  )

  const activities = useMemo(
    () =>
      buildActivityEvents({
        mission: activeMission,
        rulePlan,
        aiPlan,
        evidence,
        approvals,
        docJobs,
      }),
    [activeMission, rulePlan, aiPlan, evidence, approvals, docJobs],
  )

  const totalPendingApprovals = useMemo(
    () => Object.values(aggregates).reduce((sum, a) => sum + a.pendingApprovals, 0),
    [aggregates],
  )

  const totalEvidenceCount = useMemo(
    () => Object.values(aggregates).reduce((sum, a) => sum + a.evidenceCount, 0),
    [aggregates],
  )

  const totalUnverifiedCount = useMemo(
    () => Object.values(aggregates).reduce((sum, a) => sum + a.unverifiedCount, 0),
    [aggregates],
  )

  const value: RestoreContextValue = {
    route,
    setRoute,
    selectedEvidenceIdForDocAI,
    openEvidenceInDocAI,
    apiBaseUrl,
    updateApiBaseUrl,
    health,
    connectionState,
    lastHealthCheck,
    refreshHealth,
    missions,
    activeMissionId,
    activeMission,
    setActiveMissionId,
    loadingMissions,
    rulePlan,
    aiPlan,
    evidence,
    approvals,
    docJobs,
    docResults,
    loadingMissionData,
    missionError,
    aggregates,
    totalPendingApprovals,
    totalEvidenceCount,
    totalUnverifiedCount,
    activities,
    newMissionModalOpen,
    setNewMissionModalOpen,
    toasts,
    addToast,
    dismissToast,
    refreshAll,
    refreshMissionData,
    createMission,
    updateMissionStatus,
    generateRulePlan,
    generateAiPlan,
    uploadEvidence,
    submitDocProcessing,
    refreshDocStatus,
    fetchDocResults,
    createApproval,
    decideApproval,
  }

  return <RestoreContext.Provider value={value}>{children}</RestoreContext.Provider>
}

export function useRestore() {
  const ctx = useContext(RestoreContext)
  if (!ctx) throw new Error('useRestore must be used inside RestoreProvider')
  return ctx
}
