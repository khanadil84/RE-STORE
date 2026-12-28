import {
  Activity,
  ArrowUpRight,
  CheckSquare,
  FileWarning,
  FolderLock,
  Layers,
  Plus,
  ShieldAlert,
  Sparkles,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useRestore } from '../context/RestoreContext'
import {
  ALL_MISSION_STATUSES,
  formatShortDate,
  formatStatusLabel,
  getStatusTone,
} from '../lib/format'
import type { MissionStatus } from '../types/restore'
import {
  EmptyState,
  MetricTile,
  Panel,
  SectionHeader,
  StatusBadge,
} from '../components/ui/Primitives'

export function MissionControlView() {
  const {
    missions,
    activeMission,
    setActiveMissionId,
    aiPlan,
    rulePlan,
    evidence,
    approvals,
    activities,
    aggregates,
    totalEvidenceCount,
    totalUnverifiedCount,
    totalPendingApprovals,
    setNewMissionModalOpen,
    setRoute,
    updateMissionStatus,
    loadingMissions,
  } = useRestore()

  // Strictly honest metrics from real API records — zero invented statistics
  const decidedApprovals = approvals.filter((a) => a.status !== 'pending').length
  const approvedCount = approvals.filter((a) => a.status === 'approved').length
  const rejectedCount = approvals.filter((a) => a.status === 'rejected').length
  const pendingApprovalCount = approvals.filter((a) => a.status === 'pending').length

  const missionUnverified = evidence.filter((e) => e.verification_status === 'unverified').length
  const missionVerified = evidence.filter((e) => e.verification_status === 'verified').length

  const planSteps = aiPlan?.steps ?? rulePlan?.steps ?? []
  const completedPlanSteps = planSteps.filter((s) =>
    ['completed', 'done', 'verified'].includes((s.status || '').toLowerCase()),
  ).length

  // Real readiness milestones strictly derived from backend objects
  const milestones = [
    { label: 'Mission Logged', done: Boolean(activeMission) },
    { label: 'Baseline Plan', done: Boolean(rulePlan) },
    { label: 'Sarvam AI Plan', done: Boolean(aiPlan) },
    { label: 'Evidence Collected', done: evidence.length > 0 },
    { label: 'Approvals Decided', done: approvals.length > 0 && pendingApprovalCount === 0 },
    { label: 'Evidence Verified', done: evidence.length > 0 && missionVerified === evidence.length },
  ]
  const doneMilestones = milestones.filter((m) => m.done).length
  const readinessPct = activeMission ? Math.round((doneMilestones / milestones.length) * 100) : 0

  const workflowChartData = [
    { name: 'Evidence', value: evidence.length, fill: '#FF8A32' },
    { name: 'Unverified', value: missionUnverified, fill: '#F5B942' },
    { name: 'Pending Gate', value: pendingApprovalCount, fill: '#F5B942' },
    { name: 'Approved', value: approvedCount, fill: '#55B987' },
    { name: 'Rejected', value: rejectedCount, fill: '#EF6461' },
  ]

  const pieData =
    doneMilestones === 0
      ? [{ name: 'Remaining', value: 1, fill: '#383A3F' }]
      : [
          { name: 'Completed Checkpoints', value: doneMilestones, fill: '#FF8A32' },
          { name: 'Remaining Checkpoints', value: Math.max(0, milestones.length - doneMilestones), fill: '#383A3F' },
        ]

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Command Center · Live API Telemetry"
        title="Mission Control"
        description="Operational oversight across active household recovery missions, evidence intake, AI planning status, and human-in-the-loop approval gates. All figures reflect live backend records."
        actions={
          <>
            <button
              type="button"
              onClick={() => setRoute('ai-planner')}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] transition-colors cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5 text-[#FF8A32]" />
              AI Planner
            </button>
            <button
              type="button"
              onClick={() => setNewMissionModalOpen(true)}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] transition-colors cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              New Mission
            </button>
          </>
        }
      />

      {/* Primary KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3.5">
        <MetricTile
          label="Active Missions"
          value={missions.length}
          sublabel={loadingMissions ? 'Syncing…' : `${missions.filter((m) => m.status !== 'completed').length} open in database`}
          tone="accent"
          icon={Layers}
        />
        <MetricTile
          label="Evidence Collected"
          value={totalEvidenceCount}
          sublabel={`${evidence.length} on active mission`}
          tone={totalEvidenceCount > 0 ? 'accent' : 'neutral'}
          icon={FolderLock}
          onClick={() => setRoute('evidence-vault')}
        />
        <MetricTile
          label="Need Verification"
          value={totalUnverifiedCount}
          sublabel="Unverified by default"
          tone={totalUnverifiedCount > 0 ? 'warning' : 'neutral'}
          icon={FileWarning}
          onClick={() => setRoute('document-intelligence')}
        />
        <MetricTile
          label="Pending Approvals"
          value={totalPendingApprovals}
          sublabel={`${decidedApprovals} decided on active`}
          tone={totalPendingApprovals > 0 ? 'warning' : 'success'}
          icon={ShieldAlert}
          onClick={() => setRoute('approval-center')}
        />
        <MetricTile
          label="Completed Tasks"
          value={completedPlanSteps + approvedCount}
          sublabel={`${completedPlanSteps}/${planSteps.length} plan · ${approvedCount} authorized`}
          tone={completedPlanSteps + approvedCount > 0 ? 'success' : 'neutral'}
          icon={CheckSquare}
          onClick={() => setRoute('recovery-timeline')}
        />
      </div>

      {/* Mission Overview Hero + Visualization */}
      {!activeMission ? (
        <EmptyState
          icon={Layers}
          title="No active recovery mission"
          description="Initialize a household recovery mission to begin evidence collection, Sarvam AI planning, and human-approved recovery tracking."
          action={
            <button
              type="button"
              onClick={() => setNewMissionModalOpen(true)}
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              Initialize First Mission
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Large mission overview card */}
          <Panel className="xl:col-span-8 p-5 sm:p-6 accent-rule grid-surface overflow-hidden">
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 mb-2">
                  <StatusBadge
                    label={formatStatusLabel(activeMission.status)}
                    tone={getStatusTone(activeMission.status)}
                    dot
                  />
                  {aiPlan && (
                    <StatusBadge label={`SARVAM · ${aiPlan.model}`} tone="ai" />
                  )}
                  <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                    ID: {activeMission.id.slice(0, 12)}…
                  </span>
                </div>
                <h2 className="font-display text-2xl font-bold text-[#F5F2ED] tracking-tight">
                  {activeMission.title}
                </h2>
                <p className="mt-2 text-sm text-[#B8B8B8] leading-relaxed max-w-2xl">
                  {activeMission.description}
                </p>
              </div>

              {/* Status transition selector */}
              <div className="shrink-0 w-full sm:w-48">
                <label
                  htmlFor="mission-status-select"
                  className="block text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92] mb-1.5"
                >
                  Mission Status
                </label>
                <select
                  id="mission-status-select"
                  value={activeMission.status}
                  onChange={(e) =>
                    void updateMissionStatus(activeMission.id, e.target.value as MissionStatus)
                  }
                  className="w-full px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs font-mono-tech text-[#F5F2ED] uppercase outline-none cursor-pointer"
                >
                  {ALL_MISSION_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {formatStatusLabel(st)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Milestones bar */}
            <div className="mt-6 pt-5 border-t border-[#45474B]">
              <div className="flex items-center justify-between mb-3">
                <span className="text-[11px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8]">
                  Recorded Pipeline Checkpoints
                </span>
                <span className="text-xs font-mono-tech font-semibold text-[#FF8A32] tabular-nums">
                  {doneMilestones} / {milestones.length} ({readinessPct}%)
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
                {milestones.map((m) => (
                  <div
                    key={m.label}
                    className={`p-2.5 rounded-[4px] border ${
                      m.done
                        ? 'bg-[#383A3F] border-[#FF8A32]/50'
                        : 'bg-[#26282B] border-[#45474B]'
                    }`}
                  >
                    <div
                      className={`h-1 w-full rounded-[1px] mb-2 ${
                        m.done ? 'bg-[#FF8A32]' : 'bg-[#45474B]'
                      }`}
                    />
                    <div
                      className={`text-[10px] font-mono-tech leading-tight ${
                        m.done ? 'text-[#F5F2ED] font-semibold' : 'text-[#8D8E92]'
                      }`}
                    >
                      {m.label}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Quick telemetry bar chart */}
            <div className="mt-6 pt-5 border-t border-[#45474B]">
              <div className="flex items-center justify-between mb-3">
                <span className="text-[11px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8]">
                  Active Mission Record Distribution
                </span>
                <span className="text-[10px] font-mono-tech text-[#8D8E92]">
                  Source: Live SQLite API
                </span>
              </div>
              <div className="h-44 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={workflowChartData} margin={{ top: 8, right: 8, left: -24, bottom: 0 }}>
                    <XAxis
                      dataKey="name"
                      tick={{ fill: '#B8B8B8', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                      axisLine={{ stroke: '#45474B' }}
                      tickLine={false}
                    />
                    <YAxis
                      allowDecimals={false}
                      tick={{ fill: '#8D8E92', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                      axisLine={{ stroke: '#45474B' }}
                      tickLine={false}
                    />
                    <Tooltip
                      cursor={{ fill: 'rgba(255, 138, 50, 0.08)' }}
                      contentStyle={{
                        backgroundColor: '#202124',
                        border: '1px solid #45474B',
                        borderRadius: '4px',
                        color: '#F5F2ED',
                        fontSize: '12px',
                        fontFamily: 'JetBrains Mono',
                      }}
                    />
                    <Bar dataKey="value" radius={[3, 3, 0, 0]} maxBarSize={52}>
                      {workflowChartData.map((entry) => (
                        <Cell key={entry.name} fill={entry.fill} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </Panel>

          {/* Right side: Readiness donut + quick links */}
          <Panel className="xl:col-span-4 p-5 flex flex-col justify-between gap-5">
            <div>
              <div className="text-[11px] font-mono-tech uppercase tracking-[0.1em] text-[#B8B8B8]">
                Checkpoint Readiness
              </div>
              <div className="relative h-48 mt-2">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={pieData}
                      dataKey="value"
                      cx="50%"
                      cy="50%"
                      innerRadius={58}
                      outerRadius={78}
                      startAngle={90}
                      endAngle={-270}
                      stroke="none"
                    >
                      {pieData.map((entry) => (
                        <Cell key={entry.name} fill={entry.fill} />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#202124',
                        border: '1px solid #45474B',
                        borderRadius: '4px',
                        color: '#F5F2ED',
                        fontSize: '11px',
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
                  <span className="font-display text-3xl font-bold text-[#F5F2ED] tabular-nums">
                    {readinessPct}%
                  </span>
                  <span className="text-[10px] font-mono-tech uppercase tracking-[0.12em] text-[#8D8E92]">
                    Recorded
                  </span>
                </div>
              </div>
              <p className="text-[11px] text-[#8D8E92] leading-relaxed text-center">
                Reflects completed system checkpoints on the active mission. No synthetic projections.
              </p>
            </div>

            <div className="space-y-2 pt-4 border-t border-[#45474B]">
              <div className="text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92] mb-2">
                Rapid Actions
              </div>
              {[
                { label: 'Upload Evidence to Vault', route: 'evidence-vault' as const, meta: `${evidence.length} files` },
                { label: 'Inspect Household Twin', route: 'household-twin' as const, meta: `${aiPlan?.evidence_categories.length ?? 0} categories` },
                { label: 'Review Approval Center', route: 'approval-center' as const, meta: `${pendingApprovalCount} pending` },
              ].map((action) => (
                <button
                  key={action.route}
                  type="button"
                  onClick={() => setRoute(action.route)}
                  className="w-full flex items-center justify-between px-3 py-2.5 bg-[#26282B] hover:bg-[#383A3F] border border-[#45474B] rounded-[4px] transition-colors cursor-pointer group"
                >
                  <span className="text-xs font-medium text-[#F5F2ED]">{action.label}</span>
                  <span className="flex items-center gap-1.5 text-[10px] font-mono-tech text-[#8D8E92] group-hover:text-[#FF8A32]">
                    {action.meta}
                    <ArrowUpRight className="w-3.5 h-3.5" />
                  </span>
                </button>
              ))}
            </div>
          </Panel>
        </div>
      )}

      {/* Bottom grid: Active Missions List + Recent Autonomous Activity */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <Panel className="xl:col-span-5 overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Layers className="w-4 h-4 text-[#FF8A32]" />
              <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                All Recovery Missions
              </h3>
            </div>
            <span className="text-[10px] font-mono-tech text-[#8D8E92]">
              {missions.length} TOTAL
            </span>
          </div>
          <div className="divide-y divide-[#45474B]/70 flex-1">
            {missions.length === 0 ? (
              <div className="p-6 text-center text-xs text-[#B8B8B8]">
                No missions recorded in the backend database.
              </div>
            ) : (
              missions.map((mission) => {
                const agg = aggregates[mission.id]
                const isSelected = activeMission?.id === mission.id
                return (
                  <button
                    key={mission.id}
                    type="button"
                    onClick={() => setActiveMissionId(mission.id)}
                    className={`w-full text-left px-5 py-3.5 transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-[#383A3F] border-l-2 border-l-[#FF8A32]'
                        : 'hover:bg-[#383A3F]/50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-sm font-semibold text-[#F5F2ED] truncate">
                        {mission.title}
                      </span>
                      <StatusBadge
                        label={formatStatusLabel(mission.status)}
                        tone={getStatusTone(mission.status)}
                      />
                    </div>
                    <p className="mt-1 text-xs text-[#B8B8B8] line-clamp-1">{mission.description}</p>
                    <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] font-mono-tech text-[#8D8E92]">
                      <span>Updated {formatShortDate(mission.updated_at || mission.created_at)}</span>
                      <span>Evidence: {agg?.evidenceCount ?? 0}</span>
                      <span>Pending approvals: {agg?.pendingApprovals ?? 0}</span>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </Panel>

        <Panel className="xl:col-span-7 overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#FF8A32]" />
              <h3 className="font-display text-sm font-semibold text-[#F5F2ED]">
                Recent Autonomous Activity
              </h3>
            </div>
            <button
              type="button"
              onClick={() => setRoute('autonomous-activity')}
              className="text-[10px] font-mono-tech uppercase tracking-[0.08em] text-[#FF8A32] hover:underline cursor-pointer"
            >
              View Full Log
            </button>
          </div>
          <div className="divide-y divide-[#45474B]/70 flex-1">
            {activities.length === 0 ? (
              <div className="p-6 text-center text-xs text-[#B8B8B8]">
                Activity will populate automatically as missions, plans, evidence, and approvals are recorded.
              </div>
            ) : (
              activities.slice(0, 6).map((evt) => (
                <div key={evt.id} className="px-5 py-3.5 flex items-start gap-3.5 hover:bg-[#383A3F]/30">
                  <div
                    className={`w-2 h-2 rounded-full mt-1.5 shrink-0 ${
                      evt.status === 'success'
                        ? 'bg-[#55B987]'
                        : evt.status === 'warning'
                          ? 'bg-[#F5B942]'
                          : evt.status === 'error'
                            ? 'bg-[#EF6461]'
                            : evt.status === 'accent'
                              ? 'bg-[#FF8A32]'
                              : 'bg-[#8D8E92]'
                    }`}
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[#F5F2ED] truncate">
                        {evt.title}
                      </span>
                      <span className="text-[10px] font-mono-tech text-[#8D8E92] shrink-0">
                        {formatShortDate(evt.timestamp)}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-[#B8B8B8] line-clamp-1">
                      {evt.description}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>
    </div>
  )
}
