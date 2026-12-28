import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardEdit,
  Clock,
  FileText,
  FolderLock,
  Home,
  Network,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { formatBytes, formatShortDate, formatStatusLabel, getStatusTone } from '../lib/format'
import {
  HOUSEHOLD_INFO_FIELDS,
  HouseholdInfoModal,
  loadHouseholdInfo,
  saveHouseholdInfo,
  type HouseholdInfoData,
} from '../components/modals/HouseholdInfoModal'
import {
  EmptyState,
  Panel,
  SectionHeader,
  StatusBadge,
} from '../components/ui/Primitives'

type ProvenanceKind =
  | 'recorded_fact'
  | 'ai_suggestion'
  | 'unverified_evidence'
  | 'verified_evidence'
  | 'approval_gate'
  | 'rejected'

interface GraphNode {
  id: string
  x: number
  y: number
  width: number
  height: number
  label: string
  sublabel: string
  kindLabel: string
  provenance: ProvenanceKind
  sourceTable: string
  relationshipNote: string
  details: string
  dashedBorder?: boolean
}

interface GraphEdge {
  from: string
  to: string
  dashed?: boolean
  stroke: string
  label: string
}

function truncateLabel(value: string, max: number) {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value
}

function getProvenanceColor(provenance: ProvenanceKind): string {
  switch (provenance) {
    case 'verified_evidence':
      return '#55B987'
    case 'unverified_evidence':
      return '#F5B942'
    case 'ai_suggestion':
      return '#FF8A32'
    case 'approval_gate':
      return '#F5B942'
    case 'rejected':
      return '#EF6461'
    case 'recorded_fact':
    default:
      return '#F5F2ED'
  }
}

function getProvenanceBadge(provenance: ProvenanceKind): {
  label: string
  tone: 'accent' | 'warning' | 'success' | 'error' | 'neutral' | 'ai'
} {
  switch (provenance) {
    case 'verified_evidence':
      return { label: 'VERIFIED EVIDENCE', tone: 'success' }
    case 'unverified_evidence':
      return { label: 'UNVERIFIED EVIDENCE', tone: 'warning' }
    case 'ai_suggestion':
      return { label: 'AI SUGGESTION', tone: 'ai' }
    case 'approval_gate':
      return { label: 'APPROVAL · NOT EXECUTED', tone: 'warning' }
    case 'rejected':
      return { label: 'REJECTED · NOT EXECUTED', tone: 'error' }
    case 'recorded_fact':
    default:
      return { label: 'RECORDED FACT', tone: 'success' }
  }
}

export function HouseholdTwinView() {
  const {
    activeMission,
    aiPlan,
    rulePlan,
    evidence,
    approvals,
    setRoute,
    setNewMissionModalOpen,
    createMission,
    addToast,
  } = useRestore()

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [infoModalOpen, setInfoModalOpen] = useState(false)
  const [savedRevision, setSavedRevision] = useState(0)

  // Load mission-scoped household facts stored locally (never fabricated)
  const householdInfo: HouseholdInfoData = useMemo(() => {
    void savedRevision
    if (!activeMission) return {}
    return loadHouseholdInfo(activeMission.id)
  }, [activeMission, savedRevision])

  const confirmedLocalFields = useMemo(
    () =>
      HOUSEHOLD_INFO_FIELDS.filter((f) => (householdInfo[f.key] || '').trim().length > 0).map(
        (f) => ({
          label: f.label,
          value: (householdInfo[f.key] || '').trim(),
        }),
      ),
    [householdInfo],
  )

  const unknownLocalFields = useMemo(
    () => HOUSEHOLD_INFO_FIELDS.filter((f) => !(householdInfo[f.key] || '').trim()),
    [householdInfo],
  )

  const affectedDomains = useMemo(
    () => aiPlan?.affected_domains ?? [],
    [aiPlan?.affected_domains],
  )
  const missingItems = useMemo(
    () => aiPlan?.missing_information ?? [],
    [aiPlan?.missing_information],
  )

  // Separate approval counts — never treating approval as completed execution
  const approvalCounts = useMemo(() => {
    const pending = approvals.filter((a) => a.status === 'pending').length
    const approved = approvals.filter((a) => a.status === 'approved').length
    const rejected = approvals.filter((a) => a.status === 'rejected').length
    return { pending, approved, rejected, total: approvals.length }
  }, [approvals])

  const categories = useMemo(() => {
    if (aiPlan?.evidence_categories?.length) {
      return aiPlan.evidence_categories.map((c) => ({ ...c, source: 'ai' as const }))
    }
    if (rulePlan?.evidence_categories?.length) {
      return rulePlan.evidence_categories.map((name) => ({
        name,
        reason: 'Suggested by baseline rule-based recovery planner.',
        priority: 'medium',
        source: 'rule' as const,
      }))
    }
    return []
  }, [aiPlan, rulePlan])

  // Build truthful SVG relationship graph: ONLY edges backed by real DB keys or plan JSON ownership
  const graph = useMemo(() => {
    const nodes: GraphNode[] = []
    const edges: GraphEdge[] = []
    if (!activeMission) return { nodes, edges, hiddenEvidence: 0, hiddenCategories: 0, hiddenApprovals: 0, viewBoxHeight: 410 }

    const missionNodeId = 'mission-root'
    nodes.push({
      id: missionNodeId,
      x: 450,
      y: 48,
      width: 240,
      height: 50,
      label: truncateLabel(activeMission.title, 26),
      sublabel: `STATUS: ${formatStatusLabel(activeMission.status)}`,
      kindLabel: 'MISSION',
      provenance: 'recorded_fact',
      sourceTable: 'missions',
      relationshipNote: 'Root database entity (missions.id). All child links represent actual foreign-key or plan ownership.',
      details: `${activeMission.description} · Logged ${formatShortDate(activeMission.created_at)}.`,
    })

    // Tier 02: Household Profile (1:1 from mission) + Affected Domains (if any) + Record Categories
    const tier2Items: Array<{
      id: string
      label: string
      sublabel: string
      kindLabel: string
      provenance: ProvenanceKind
      sourceTable: string
      relationshipNote: string
      details: string
      dashed: boolean
    }> = [
      {
        id: 'household-profile',
        label: 'Household Profile',
        sublabel:
          confirmedLocalFields.length > 0
            ? `${confirmedLocalFields.length} LOCAL + DB RECORD`
            : 'MISSION RECORD ONLY',
        kindLabel: 'HOUSEHOLD PROFILE',
        provenance: 'recorded_fact',
        sourceTable: confirmedLocalFields.length > 0 ? 'missions + local draft' : 'missions',
        relationshipNote: 'Direct 1:1 profile derived from missions.title and missions.description (plus optional local user-confirmed draft).',
        details: activeMission.description,
        dashed: false,
      },
    ]

    affectedDomains.slice(0, 2).forEach((domain, idx) => {
      tier2Items.push({
        id: `domain-${idx}`,
        label: truncateLabel(domain, 18),
        sublabel: 'AFFECTED DOMAIN',
        kindLabel: 'DOMAIN',
        provenance: 'ai_suggestion',
        sourceTable: 'ai_recovery_plans.plan_json',
        relationshipNote: `Returned inside affected_domains for mission ${activeMission.id.slice(0, 8)}…`,
        details: `Domain identified by Sarvam AI (${aiPlan?.model ?? 'model'}) for this mission.`,
        dashed: true,
      })
    })

    const maxCats = affectedDomains.length > 0 ? 3 : 4
    const shownCategories = categories.slice(0, maxCats)
    shownCategories.forEach((cat, idx) => {
      tier2Items.push({
        id: `cat-${idx}`,
        label: truncateLabel(cat.name, 18),
        sublabel: `${(cat.priority || 'medium').toUpperCase()} · ${cat.source === 'ai' ? 'AI' : 'RULE'}`,
        kindLabel: 'RECORD CATEGORY',
        provenance: cat.source === 'ai' ? 'ai_suggestion' : 'recorded_fact',
        sourceTable: cat.source === 'ai' ? 'ai_recovery_plans.plan_json' : 'recovery_plans.plan_json',
        relationshipNote: `Owned by mission ${activeMission.id.slice(0, 8)}…. Not linked directly to specific evidence files because evidence_files has no category column.`,
        details: cat.reason,
        dashed: cat.source === 'ai',
      })
    })

    const tier2Width = tier2Items.length > 4 ? 132 : 148
    const tier2Span = Math.min(760, (tier2Items.length - 1) * (tier2Width + 18))
    const tier2Start = 450 - tier2Span / 2

    tier2Items.forEach((item, idx) => {
      const x =
        tier2Items.length === 1 ? 450 : tier2Start + (idx / (tier2Items.length - 1)) * tier2Span
      nodes.push({
        id: item.id,
        x,
        y: 158,
        width: tier2Width,
        height: 48,
        label: item.label,
        sublabel: item.sublabel,
        kindLabel: item.kindLabel,
        provenance: item.provenance,
        sourceTable: item.sourceTable,
        relationshipNote: item.relationshipNote,
        details: item.details,
        dashedBorder: item.dashed,
      })
      edges.push({
        from: missionNodeId,
        to: item.id,
        dashed: item.dashed,
        stroke: item.dashed ? '#FF8A32' : '#55B987',
        label: item.dashed ? 'AI plan' : 'missions.id',
      })
    })

    // Tier 03: Evidence Files (linked directly to Mission via mission_id FK) + Approval Requests (linked directly to Mission via mission_id FK)
    const shownEvidence = evidence.slice(0, 3)
    const shownApprovals = approvals.slice(0, 3)
    const tier3Total = shownEvidence.length + shownApprovals.length

    if (tier3Total > 0) {
      const tier3Items: Array<{
        node: GraphNode
        edgeStroke: string
        edgeDashed: boolean
        edgeLabel: string
        verificationChild?: GraphNode
      }> = []

      shownEvidence.forEach((ev) => {
        const isVerified = ev.verification_status === 'verified'
        const isRejected = ev.verification_status === 'rejected'
        const prov: ProvenanceKind = isVerified
          ? 'verified_evidence'
          : isRejected
            ? 'rejected'
            : 'unverified_evidence'

        tier3Items.push({
          node: {
            id: `ev-${ev.id}`,
            x: 0,
            y: 278,
            width: 140,
            height: 48,
            label: truncateLabel(ev.original_filename, 17),
            sublabel: formatBytes(ev.file_size),
            kindLabel: 'EVIDENCE FILE',
            provenance: prov,
            sourceTable: 'evidence_files',
            relationshipNote: `Direct foreign-key link: evidence_files.mission_id = ${activeMission.id.slice(0, 8)}…`,
            details: `${ev.content_type} · ${formatBytes(ev.file_size)} · Uploaded ${formatShortDate(ev.created_at)} · SHA-256 ${ev.sha256.slice(0, 12)}…`,
          },
          edgeStroke: getProvenanceColor(prov),
          edgeDashed: false,
          edgeLabel: 'evidence_files.mission_id',
          verificationChild: {
            id: `ver-${ev.id}`,
            x: 0,
            y: 368,
            width: 132,
            height: 36,
            label: formatStatusLabel(ev.verification_status),
            sublabel: isVerified ? 'HUMAN VERIFIED' : isRejected ? 'REJECTED' : 'REVIEW REQUIRED',
            kindLabel: 'VERIFICATION STATUS',
            provenance: prov,
            sourceTable: 'evidence_files.verification_status',
            relationshipNote: `Recorded verification_status column for evidence ${ev.id.slice(0, 8)}….`,
            details: ev.verification_note || 'No human verification note recorded in database yet.',
          },
        })
      })

      shownApprovals.forEach((ap) => {
        const isApproved = ap.status === 'approved'
        const isRejected = ap.status === 'rejected'
        const prov: ProvenanceKind = isRejected
          ? 'rejected'
          : isApproved
            ? 'recorded_fact'
            : 'approval_gate'

        tier3Items.push({
          node: {
            id: `ap-${ap.id}`,
            x: 0,
            y: 278,
            width: 142,
            height: 48,
            label: truncateLabel(ap.action, 17),
            sublabel: `${formatStatusLabel(ap.status)} · NO EXEC`,
            kindLabel: 'APPROVAL REQUEST',
            provenance: isApproved ? 'approval_gate' : prov,
            sourceTable: 'approval_requests',
            relationshipNote: `Direct foreign-key link: approval_requests.mission_id = ${activeMission.id.slice(0, 8)}…. Authorization never executes external actions.`,
            details: `${ap.details} · Status: ${ap.status.toUpperCase()} · Execution: NOT_EXECUTED.`,
            dashedBorder: ap.status === 'pending',
          },
          edgeStroke: isRejected ? '#EF6461' : isApproved ? '#55B987' : '#F5B942',
          edgeDashed: ap.status === 'pending',
          edgeLabel: 'approval_requests.mission_id',
        })
      })

      const tier3Width = tier3Total >= 6 ? 118 : tier3Total === 5 ? 132 : 142
      const span = Math.min(760, Math.max(0, (tier3Items.length - 1) * (tier3Width + 14)))
      const startX = 450 - span / 2

      tier3Items.forEach((entry, idx) => {
        const x =
          tier3Items.length === 1 ? 450 : startX + (idx / (tier3Items.length - 1)) * span
        entry.node.width = tier3Width
        entry.node.x = x
        nodes.push(entry.node)
        edges.push({
          from: missionNodeId,
          to: entry.node.id,
          dashed: entry.edgeDashed,
          stroke: entry.edgeStroke,
          label: entry.edgeLabel,
        })

        if (entry.verificationChild) {
          entry.verificationChild.width = Math.min(entry.verificationChild.width, tier3Width)
          entry.verificationChild.x = x
          nodes.push(entry.verificationChild)
          edges.push({
            from: entry.node.id,
            to: entry.verificationChild.id,
            dashed: entry.verificationChild.provenance === 'unverified_evidence',
            stroke: getProvenanceColor(entry.verificationChild.provenance),
            label: 'verification_status',
          })
        }
      })
    }

    const hasVerificationRow = shownEvidence.length > 0
    return {
      nodes,
      edges,
      hiddenEvidence: Math.max(0, evidence.length - shownEvidence.length),
      hiddenCategories: Math.max(0, categories.length - shownCategories.length),
      hiddenApprovals: Math.max(0, approvals.length - shownApprovals.length),
      viewBoxHeight: hasVerificationRow ? 416 : tier3Total > 0 ? 336 : 220,
    }
  }, [activeMission, affectedDomains, categories, evidence, approvals, aiPlan, confirmedLocalFields.length])

  const selectedNode = useMemo(
    () => graph.nodes.find((n) => n.id === selectedNodeId) ?? graph.nodes[0] ?? null,
    [graph.nodes, selectedNodeId],
  )

  const handleSaveLocalInfo = (data: HouseholdInfoData) => {
    if (!activeMission) return
    saveHouseholdInfo(activeMission.id, data)
    setSavedRevision((n) => n + 1)
    addToast({
      type: 'info',
      title: 'Household draft saved locally',
      message: 'Stored in browser session for this mission. Not yet synced to a backend profile endpoint.',
    })
  }

  const handleCreateUpdatedMission = async (
    title: string,
    description: string,
    savedData: HouseholdInfoData,
  ) => {
    const created = await createMission(title, description)
    if (created) {
      saveHouseholdInfo(created.id, savedData)
      setSavedRevision((n) => n + 1)
      return true
    }
    return false
  }

  if (!activeMission) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Structured Recovery Graph"
          title="Household Recovery Twin"
          description="Unified model linking the affected household profile, recovery domains, essential records, missing information, and approval gates."
        />
        <EmptyState
          icon={Network}
          title="No active mission selected"
          description="Create or select a recovery mission to inspect its Household Recovery Twin."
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
        eyebrow="Structured Recovery Graph"
        title="Household Recovery Twin"
        description="A live representation of the active household recovery situation, confirmed facts vs. unknown information, backend-verified relationships, and separate approval statuses."
        actions={
          <>
            <button
              type="button"
              onClick={() => setInfoModalOpen(true)}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer"
            >
              <ClipboardEdit className="w-3.5 h-3.5 text-[#FF8A32]" />
              Collect Household Info
            </button>
            <button
              type="button"
              onClick={() => setRoute('ai-planner')}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {aiPlan ? 'Inspect AI Plan' : 'Generate AI Plan'}
            </button>
          </>
        }
      />

      {/* Household Profile + Affected Domains */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <Panel className="xl:col-span-7 p-5 accent-rule flex flex-col justify-between gap-4">
          <div>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-[4px] bg-[#202124] border border-[#45474B] flex items-center justify-center">
                  <Home className="w-5 h-5 text-[#FF8A32]" />
                </div>
                <div>
                  <div className="text-[10px] font-mono-tech uppercase tracking-[0.12em] text-[#8D8E92]">
                    Household Profile · Recorded Fact
                  </div>
                  <h2 className="font-display text-lg font-bold text-[#F5F2ED]">
                    {activeMission.title}
                  </h2>
                </div>
              </div>
              <StatusBadge
                label={formatStatusLabel(activeMission.status)}
                tone={getStatusTone(activeMission.status)}
                dot
              />
            </div>

            <p className="mt-4 text-sm text-[#B8B8B8] leading-relaxed">
              {activeMission.description}
            </p>
          </div>

          <div className="pt-4 border-t border-[#45474B] space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div>
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Mission ID</div>
                <div className="mt-0.5 font-mono-tech text-[#F5F2ED]">
                  {activeMission.id.slice(0, 8)}…
                </div>
              </div>
              <div>
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Logged</div>
                <div className="mt-0.5 font-mono-tech text-[#F5F2ED]">
                  {formatShortDate(activeMission.created_at)}
                </div>
              </div>
              <div>
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Evidence Files</div>
                <div className="mt-0.5 font-mono-tech text-[#F5F2ED] tabular-nums">
                  {evidence.length} stored
                </div>
              </div>
              <div>
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Confirmed Draft</div>
                <div className="mt-0.5 font-mono-tech text-[#F5F2ED] tabular-nums">
                  {confirmedLocalFields.length} / {HOUSEHOLD_INFO_FIELDS.length} fields
                </div>
              </div>
            </div>

            {/* Separate Approval Breakdown (never treated as completed execution) */}
            <div className="pt-3 border-t border-[#45474B]/80">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                <span className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8]">
                  Approval Status Breakdown · Authorization Only (Not Execution)
                </span>
                <button
                  type="button"
                  onClick={() => setRoute('approval-center')}
                  className="text-[10px] font-mono-tech text-[#FF8A32] hover:underline cursor-pointer"
                >
                  Open Approval Center →
                </button>
              </div>
              <div className="grid grid-cols-3 gap-2.5">
                <div className="p-2.5 bg-[#26282B] border border-[#F5B942]/40 rounded-[4px]">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono-tech uppercase text-[#F5B942]">
                    <Clock className="w-3 h-3" />
                    Pending
                  </div>
                  <div className="mt-1 font-display text-xl font-bold text-[#F5B942] tabular-nums">
                    {approvalCounts.pending}
                  </div>
                  <div className="text-[9px] font-mono-tech text-[#8D8E92]">Awaiting decision</div>
                </div>
                <div className="p-2.5 bg-[#26282B] border border-[#55B987]/40 rounded-[4px]">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono-tech uppercase text-[#55B987]">
                    <CheckCircle2 className="w-3 h-3" />
                    Approved
                  </div>
                  <div className="mt-1 font-display text-xl font-bold text-[#55B987] tabular-nums">
                    {approvalCounts.approved}
                  </div>
                  <div className="text-[9px] font-mono-tech text-[#8D8E92]">Not executed</div>
                </div>
                <div className="p-2.5 bg-[#26282B] border border-[#EF6461]/40 rounded-[4px]">
                  <div className="flex items-center gap-1.5 text-[10px] font-mono-tech uppercase text-[#EF6461]">
                    <XCircle className="w-3 h-3" />
                    Rejected
                  </div>
                  <div className="mt-1 font-display text-xl font-bold text-[#EF6461] tabular-nums">
                    {approvalCounts.rejected}
                  </div>
                  <div className="text-[9px] font-mono-tech text-[#8D8E92]">Blocked</div>
                </div>
              </div>
            </div>
          </div>
        </Panel>

        {/* Affected Recovery Domains (strictly from backend AI plan) */}
        <Panel className="xl:col-span-5 p-5 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                Affected Recovery Domains
              </h3>
              <StatusBadge
                label={aiPlan ? `AI · ${aiPlan.model}` : 'NO AI PLAN'}
                tone={aiPlan ? 'ai' : 'neutral'}
              />
            </div>

            {affectedDomains.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {affectedDomains.map((domain, idx) => (
                  <span
                    key={`${domain}-${idx}`}
                    className="px-2.5 py-1.5 bg-[#26282B] border border-dashed border-[#FF8A32]/50 rounded-[4px] text-xs font-medium text-[#F5F2ED]"
                  >
                    {domain}
                  </span>
                ))}
              </div>
            ) : (
              <div className="p-4 bg-[#26282B] border border-dashed border-[#45474B] rounded-[4px] space-y-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 text-[#F5B942] shrink-0 mt-0.5" />
                  <div className="text-xs text-[#B8B8B8] leading-relaxed">
                    <div className="font-semibold text-[#F5F2ED] mb-0.5">
                      No affected domains reported
                    </div>
                    {aiPlan
                      ? 'The backend AI plan returned an empty affected_domains array. RE:STORE never invents domain classifications.'
                      : 'No AI recovery plan exists yet for this mission. Collect household details or generate an AI plan first.'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setInfoModalOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
                >
                  <ClipboardEdit className="w-3.5 h-3.5" />
                  Collect Household Information
                </button>
              </div>
            )}
          </div>

          <div className="pt-3 border-t border-[#45474B] text-[11px] text-[#8D8E92] leading-relaxed">
            Source: <span className="font-mono-tech text-[#B8B8B8]">GET /api/missions/{'{id}'}/ai-plan</span>
            {' · '}Count:{' '}
            <span className="font-mono-tech text-[#F5F2ED] tabular-nums">
              {affectedDomains.length}
            </span>
          </div>
        </Panel>
      </div>

      {/* Missing Information & Confirmed vs Unknown Household Facts */}
      <Panel className="overflow-hidden">
        <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-[#F5B942]" />
            <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Missing Information &amp; Household Fact Inventory
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {householdInfo.updatedAt && (
              <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                Local draft updated {formatShortDate(householdInfo.updatedAt)}
              </span>
            )}
            <button
              type="button"
              onClick={() => setInfoModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono-tech font-medium bg-[#303236] hover:bg-[#FF8A32] hover:text-[#202124] border border-[#45474B] hover:border-[#FF8A32] text-[#F5F2ED] rounded-[4px] transition-colors cursor-pointer"
            >
              <ClipboardEdit className="w-3 h-3" />
              {confirmedLocalFields.length > 0 ? 'Update Info' : 'Collect Info'}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-[#45474B]">
          {/* Confirmed Facts */}
          <div className="p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#55B987] flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Confirmed Facts
              </span>
              <StatusBadge label="RECORDED / USER-ENTERED" tone="success" />
            </div>

            <div className="p-3 bg-[#55B987]/10 border border-[#55B987]/35 rounded-[4px]">
              <div className="text-[10px] font-mono-tech uppercase text-[#55B987]">
                Backend Mission Record
              </div>
              <div className="mt-1 text-xs text-[#F5F2ED]">{activeMission.description}</div>
            </div>

            {confirmedLocalFields.length > 0 ? (
              <div className="space-y-2">
                {confirmedLocalFields.map((field) => (
                  <div
                    key={field.label}
                    className="p-2.5 bg-[#26282B] border border-[#55B987]/30 rounded-[4px] flex flex-col gap-0.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">
                        {field.label}
                      </span>
                      <span className="text-[9px] font-mono-tech uppercase text-[#55B987]">
                        LOCAL DRAFT
                      </span>
                    </div>
                    <span className="text-xs text-[#F5F2ED]">{field.value}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[#8D8E92] leading-relaxed">
                No additional structured household facts have been entered yet. Click{' '}
                <span className="text-[#F5F2ED] font-medium">Collect Info</span> to confirm details
                without inventing assumptions.
              </p>
            )}
          </div>

          {/* Unknown / Missing Information */}
          <div className="p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#F5B942] flex items-center gap-1.5">
                <ShieldAlert className="w-3.5 h-3.5" />
                Unknown / Missing Information
              </span>
              <StatusBadge
                label={`${missingItems.length} AI · ${unknownLocalFields.length} PROFILE`}
                tone={missingItems.length > 0 || unknownLocalFields.length > 0 ? 'warning' : 'success'}
              />
            </div>

            {missingItems.length > 0 ? (
              <div className="space-y-1.5">
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">
                  Flagged by Sarvam AI Plan (missing_information)
                </div>
                {missingItems.map((info, idx) => {
                  const localAnswer = (householdInfo.missingResponses?.[info] || '').trim()
                  return (
                    <div
                      key={idx}
                      className={`text-xs px-3 py-2 rounded-[3px] border flex items-start justify-between gap-2 ${
                        localAnswer
                          ? 'bg-[#55B987]/10 border-[#55B987]/35 text-[#F5F2ED]'
                          : 'bg-[#F5B942]/10 border-[#F5B942]/35 text-[#F5F2ED]'
                      }`}
                    >
                      <div>
                        <div>{info}</div>
                        {localAnswer && (
                          <div className="mt-1 text-[11px] text-[#55B987]">
                            Draft answer: {localAnswer}
                          </div>
                        )}
                      </div>
                      <span
                        className={`text-[9px] font-mono-tech uppercase shrink-0 ${
                          localAnswer ? 'text-[#55B987]' : 'text-[#F5B942]'
                        }`}
                      >
                        {localAnswer ? 'DRAFTED' : 'UNKNOWN'}
                      </span>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="p-3 bg-[#26282B] border border-dashed border-[#45474B] rounded-[4px] text-xs text-[#B8B8B8]">
                No explicit <span className="font-mono-tech">missing_information</span> items were
                returned by the backend AI plan.
              </div>
            )}

            {unknownLocalFields.length > 0 && (
              <div className="pt-2">
                <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92] mb-2">
                  Unconfirmed Structured Profile Fields
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {unknownLocalFields.map((f) => (
                    <span
                      key={f.key}
                      className="px-2 py-1 text-[10px] font-mono-tech bg-[#26282B] border border-[#45474B] text-[#B8B8B8] rounded-[3px]"
                    >
                      {f.label}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </Panel>

      {/* Connected Evidence Relationship Graph (Backend-Backed Links ONLY) */}
      <Panel className="overflow-hidden">
        <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Network className="w-4 h-4 text-[#FF8A32]" />
            <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Connected Evidence Relationship Graph
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[10px] font-mono-tech text-[#B8B8B8]">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 border border-[#F5F2ED] bg-[#303236] rounded-[2px]" /> Recorded Fact
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 border border-dashed border-[#FF8A32] bg-[#303236] rounded-[2px]" /> AI Suggestion
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 border border-[#F5B942] bg-[#F5B942]/20 rounded-[2px]" /> Unverified Evidence
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 border border-[#55B987] bg-[#55B987]/20 rounded-[2px]" /> Verified Evidence
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 border border-[#EF6461] bg-[#EF6461]/20 rounded-[2px]" /> Rejected
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-12">
          <div className="xl:col-span-9 bg-[#202124] grid-surface p-3 overflow-x-auto">
            <svg
              viewBox={`0 0 900 ${graph.viewBoxHeight}`}
              className="w-full min-w-[740px]"
              style={{ height: `${Math.min(430, Math.max(250, graph.viewBoxHeight))}px` }}
              role="img"
              aria-label="Backend-backed household recovery relationship graph"
            >
              {/* Layer labels */}
              <text x="16" y="20" fill="#5A5C61" fontSize="9" fontFamily="JetBrains Mono" letterSpacing="1.2">
                TIER 01 · MISSION (missions.id)
              </text>
              <text x="16" y="122" fill="#5A5C61" fontSize="9" fontFamily="JetBrains Mono" letterSpacing="1.2">
                TIER 02 · HOUSEHOLD PROFILE, DOMAINS &amp; ESSENTIAL RECORD CATEGORIES
              </text>
              {(evidence.length > 0 || approvals.length > 0) && (
                <text x="16" y="242" fill="#5A5C61" fontSize="9" fontFamily="JetBrains Mono" letterSpacing="1.2">
                  TIER 03 · UPLOADED EVIDENCE &amp; APPROVAL REQUESTS (DIRECT mission_id FK)
                </text>
              )}
              {evidence.length > 0 && (
                <text x="16" y="340" fill="#5A5C61" fontSize="9" fontFamily="JetBrains Mono" letterSpacing="1.2">
                  TIER 04 · VERIFICATION STATUS (evidence_files.verification_status)
                </text>
              )}

              {/* Edges — only rendered when backed by actual API data */}
              {graph.edges.map((edge, idx) => {
                const source = graph.nodes.find((n) => n.id === edge.from)
                const target = graph.nodes.find((n) => n.id === edge.to)
                if (!source || !target) return null
                const sy = source.y + source.height / 2
                const ty = target.y - target.height / 2
                const midY = (sy + ty) / 2
                return (
                  <path
                    key={`${edge.from}-${edge.to}-${idx}`}
                    d={`M ${source.x} ${sy} C ${source.x} ${midY}, ${target.x} ${midY}, ${target.x} ${ty}`}
                    fill="none"
                    stroke={edge.stroke}
                    strokeOpacity={edge.dashed ? 0.65 : 0.72}
                    strokeWidth={1.4}
                    strokeDasharray={edge.dashed ? '4 4' : undefined}
                  />
                )
              })}

              {/* Nodes */}
              {graph.nodes.map((node) => {
                const isSelected = selectedNode?.id === node.id
                const color = getProvenanceColor(node.provenance)
                const fill = isSelected ? '#383A3F' : '#303236'

                return (
                  <g
                    key={node.id}
                    transform={`translate(${node.x - node.width / 2}, ${node.y - node.height / 2})`}
                    onClick={() => setSelectedNodeId(node.id)}
                    style={{ cursor: 'pointer' }}
                  >
                    <rect
                      width={node.width}
                      height={node.height}
                      rx={4}
                      fill={fill}
                      stroke={isSelected ? '#FF8A32' : color}
                      strokeWidth={isSelected ? 2 : 1.25}
                      strokeDasharray={node.dashedBorder && !isSelected ? '4 3' : undefined}
                    />
                    <rect width={3} height={node.height} rx={1} fill={color} />
                    <text
                      x={11}
                      y={node.height <= 38 ? 16 : 20}
                      fill="#F5F2ED"
                      fontSize={node.height <= 38 ? '10' : '11'}
                      fontWeight="600"
                      fontFamily="Inter, sans-serif"
                    >
                      {node.label}
                    </text>
                    <text
                      x={11}
                      y={node.height <= 38 ? 28 : 35}
                      fill={color}
                      fontSize="8"
                      fontFamily="JetBrains Mono, monospace"
                      letterSpacing="0.5"
                    >
                      {node.sublabel}
                    </text>
                  </g>
                )
              })}
            </svg>

            {(graph.hiddenCategories > 0 || graph.hiddenEvidence > 0 || graph.hiddenApprovals > 0) && (
              <div className="px-2 pb-1 text-[10px] font-mono-tech text-[#8D8E92]">
                Additional records exist beyond canvas cap:{' '}
                {graph.hiddenCategories > 0 && `+${graph.hiddenCategories} categories `}
                {graph.hiddenEvidence > 0 && `+${graph.hiddenEvidence} evidence `}
                {graph.hiddenApprovals > 0 && `+${graph.hiddenApprovals} approvals`}
              </div>
            )}
          </div>

          {/* Node inspector */}
          <div className="xl:col-span-3 p-4 bg-[#26282B] border-t xl:border-t-0 xl:border-l border-[#45474B] flex flex-col justify-between gap-4">
            {selectedNode ? (
              <div className="space-y-3">
                <div className="text-[10px] font-mono-tech uppercase tracking-[0.12em] text-[#8D8E92]">
                  Selected Node Inspector
                </div>
                <StatusBadge
                  label={getProvenanceBadge(selectedNode.provenance).label}
                  tone={getProvenanceBadge(selectedNode.provenance).tone}
                  dot
                />
                <div>
                  <h4 className="font-display text-base font-bold text-[#F5F2ED]">
                    {selectedNode.label}
                  </h4>
                  <div className="mt-0.5 text-[10px] font-mono-tech text-[#FF8A32] uppercase">
                    {selectedNode.kindLabel} · {selectedNode.sublabel}
                  </div>
                </div>
                <p className="text-xs text-[#B8B8B8] leading-relaxed">{selectedNode.details}</p>
                <div className="p-2.5 bg-[#202124] border border-[#45474B] rounded-[4px] space-y-1 text-[10px] font-mono-tech">
                  <div className="text-[#8D8E92]">
                    SOURCE: <span className="text-[#F5F2ED]">{selectedNode.sourceTable}</span>
                  </div>
                  <div className="text-[#B8B8B8] leading-snug font-sans">
                    {selectedNode.relationshipNote}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-[#8D8E92]">Click any graph node to inspect details.</div>
            )}

            <div className="pt-3 border-t border-[#45474B] space-y-2">
              <button
                type="button"
                onClick={() => setRoute('evidence-vault')}
                className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer"
              >
                <FolderLock className="w-3.5 h-3.5 text-[#FF8A32]" />
                Open Evidence Vault
              </button>
              <button
                type="button"
                onClick={() => setRoute('approval-center')}
                className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer"
              >
                <ShieldCheck className="w-3.5 h-3.5 text-[#55B987]" />
                Open Approval Center
              </button>
            </div>
          </div>
        </div>
      </Panel>

      {/* Essential Records & Priorities */}
      <Panel className="overflow-hidden">
        <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-[#FF8A32]" />
            <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
              Essential Records &amp; Recovery Priorities
            </h3>
          </div>
          <span className="text-[10px] font-mono-tech text-[#8D8E92]">
            {categories.length} CATEGORIES
          </span>
        </div>

        {categories.length === 0 ? (
          <div className="p-6 text-center text-xs text-[#B8B8B8]">
            No recovery plan generated yet. Create a baseline or Sarvam AI plan to populate essential record priorities.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 p-5">
            {categories.map((cat, idx) => (
              <div
                key={`${cat.name}-${idx}`}
                className="p-4 bg-[#26282B] border border-dashed border-[#45474B] rounded-[4px] flex flex-col justify-between gap-3"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <h4 className="font-display text-sm font-bold text-[#F5F2ED]">{cat.name}</h4>
                    <StatusBadge
                      label={`${(cat.priority || 'medium').toUpperCase()} PRIORITY`}
                      tone={
                        cat.priority === 'high'
                          ? 'accent'
                          : cat.priority === 'low'
                            ? 'neutral'
                            : 'warning'
                      }
                    />
                  </div>
                  <p className="mt-2 text-xs text-[#B8B8B8] leading-relaxed">{cat.reason}</p>
                </div>
                <div className="pt-2.5 border-t border-[#45474B]/70 flex items-center justify-between text-[10px] font-mono-tech text-[#8D8E92]">
                  <span>
                    {cat.source === 'ai' ? 'Source: Sarvam AI Suggestion' : 'Source: Rule-Based Plan'}
                  </span>
                  <button
                    type="button"
                    onClick={() => setRoute('evidence-vault')}
                    className="text-[#FF8A32] hover:underline cursor-pointer"
                  >
                    Upload Record →
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      {/* Structured Household Information Collection Modal */}
      {infoModalOpen && (
        <HouseholdInfoModal
          key={`${activeMission.id}-${savedRevision}`}
          open={infoModalOpen}
          onClose={() => setInfoModalOpen(false)}
          missionTitle={activeMission.title}
          missionDescription={activeMission.description}
          missingItems={missingItems}
          initialData={householdInfo}
          onSaveLocal={handleSaveLocalInfo}
          onCreateUpdatedMission={handleCreateUpdatedMission}
        />
      )}
    </div>
  )
}
