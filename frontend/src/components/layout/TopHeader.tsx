import { useEffect, useRef, useState } from 'react'
import {
  Bell,
  ChevronDown,
  FileWarning,
  Menu,
  Plus,
  RefreshCw,
  ShieldCheck,
  User,
} from 'lucide-react'
import { useRestore } from '../../context/RestoreContext'
import { formatStatusLabel, getStatusTone } from '../../lib/format'
import { StatusBadge } from '../ui/Primitives'

export function TopHeader({ onOpenMobileMenu }: { onOpenMobileMenu: () => void }) {
  const {
    missions,
    activeMission,
    setActiveMissionId,
    setNewMissionModalOpen,
    connectionState,
    health,
    refreshAll,
    totalPendingApprovals,
    totalUnverifiedCount,
    setRoute,
  } = useRestore()

  const [missionMenuOpen, setMissionMenuOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  const missionRef = useRef<HTMLDivElement>(null)
  const notifRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (missionRef.current && !missionRef.current.contains(e.target as Node)) {
        setMissionMenuOpen(false)
      }
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  const totalAlerts = totalPendingApprovals + totalUnverifiedCount

  const handleRefresh = async () => {
    setRefreshing(true)
    await refreshAll()
    window.setTimeout(() => setRefreshing(false), 300)
  }

  return (
    <header className="sticky top-0 z-30 h-16 bg-[#26282B] border-b border-[#45474B] px-4 lg:px-6 flex items-center justify-between gap-3">
      {/* Left: mobile trigger + identity + mission selector */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="lg:hidden p-2 rounded-[4px] bg-[#303236] border border-[#45474B] text-[#F5F2ED] hover:bg-[#383A3F] cursor-pointer"
          aria-label="Open navigation menu"
        >
          <Menu className="w-4 h-4" />
        </button>

        {/* Mission Selector */}
        <div ref={missionRef} className="relative min-w-0">
          <button
            type="button"
            onClick={() => setMissionMenuOpen((prev) => !prev)}
            className="flex items-center gap-3 px-3 py-1.5 bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] rounded-[4px] transition-colors cursor-pointer max-w-[260px] sm:max-w-[340px]"
          >
            <div className="min-w-0 text-left">
              <div className="text-[9px] font-mono-tech uppercase tracking-[0.12em] text-[#8D8E92] leading-none">
                Active Mission
              </div>
              <div className="mt-1 text-xs font-semibold text-[#F5F2ED] truncate">
                {activeMission ? activeMission.title : 'No mission selected'}
              </div>
            </div>
            {activeMission && (
              <span className="hidden sm:inline-flex shrink-0">
                <StatusBadge
                  label={formatStatusLabel(activeMission.status)}
                  tone={getStatusTone(activeMission.status)}
                />
              </span>
            )}
            <ChevronDown className="w-3.5 h-3.5 text-[#B8B8B8] shrink-0" />
          </button>

          {missionMenuOpen && (
            <div className="absolute left-0 mt-1.5 w-[320px] max-w-[90vw] bg-[#303236] border border-[#5A5C61] rounded-[6px] shadow-2xl overflow-hidden z-40">
              <div className="px-3.5 py-2.5 border-b border-[#45474B] flex items-center justify-between bg-[#26282B]">
                <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.12em] text-[#B8B8B8]">
                  Recovery Missions ({missions.length})
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setMissionMenuOpen(false)
                    setNewMissionModalOpen(true)
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 text-[10px] font-mono-tech font-semibold uppercase bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[3px] cursor-pointer"
                >
                  <Plus className="w-3 h-3" />
                  New
                </button>
              </div>
              <div className="max-h-64 overflow-y-auto divide-y divide-[#45474B]/70">
                {missions.length === 0 ? (
                  <div className="px-4 py-6 text-center text-xs text-[#B8B8B8]">
                    No missions yet. Create your first recovery mission.
                  </div>
                ) : (
                  missions.map((mission) => {
                    const selected = activeMission?.id === mission.id
                    return (
                      <button
                        key={mission.id}
                        type="button"
                        onClick={() => {
                          setActiveMissionId(mission.id)
                          setMissionMenuOpen(false)
                        }}
                        className={`w-full text-left px-3.5 py-2.5 transition-colors cursor-pointer ${
                          selected ? 'bg-[#383A3F] border-l-2 border-l-[#FF8A32]' : 'hover:bg-[#383A3F]/60'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-[#F5F2ED] truncate">
                            {mission.title}
                          </span>
                          <StatusBadge
                            label={formatStatusLabel(mission.status)}
                            tone={getStatusTone(mission.status)}
                          />
                        </div>
                        <p className="mt-1 text-[11px] text-[#B8B8B8] line-clamp-1">
                          {mission.description}
                        </p>
                      </button>
                    )
                  })
                )}
              </div>
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => setNewMissionModalOpen(true)}
          className="hidden md:inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] transition-colors cursor-pointer shrink-0"
        >
          <Plus className="w-3.5 h-3.5" />
          New Mission
        </button>
      </div>

      {/* Right: status + refresh + notifications + user profile */}
      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        {/* System connection indicator */}
        <button
          type="button"
          onClick={() => setRoute('settings')}
          className="hidden sm:flex items-center gap-2 px-2.5 py-1.5 rounded-[4px] bg-[#202124] border border-[#45474B] hover:border-[#5A5C61] transition-colors cursor-pointer"
          title={health ? `Service: ${health.service}` : 'Check backend connection in Settings'}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              connectionState === 'connected'
                ? 'bg-[#55B987]'
                : connectionState === 'checking'
                  ? 'bg-[#F5B942] animate-pulse'
                  : 'bg-[#EF6461]'
            }`}
          />
          <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.08em] text-[#F5F2ED]">
            {connectionState === 'connected'
              ? 'API Live'
              : connectionState === 'checking'
                ? 'Checking'
                : 'API Offline'}
          </span>
        </button>

        {/* Sync button */}
        <button
          type="button"
          onClick={handleRefresh}
          className="p-2 rounded-[4px] bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED] transition-colors cursor-pointer"
          title="Refresh data from backend API"
          aria-label="Refresh data"
        >
          <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin text-[#FF8A32]' : ''}`} />
        </button>

        {/* Notification popover */}
        <div ref={notifRef} className="relative">
          <button
            type="button"
            onClick={() => setNotifOpen((prev) => !prev)}
            className="relative p-2 rounded-[4px] bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED] transition-colors cursor-pointer"
            aria-label="Open notifications"
          >
            <Bell className="w-4 h-4" />
            {totalAlerts > 0 && (
              <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-[3px] bg-[#FF8A32] text-[#202124] text-[9px] font-mono-tech font-bold flex items-center justify-center tabular-nums">
                {totalAlerts}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-1.5 w-[300px] bg-[#303236] border border-[#5A5C61] rounded-[6px] shadow-2xl overflow-hidden z-40">
              <div className="px-3.5 py-2.5 bg-[#26282B] border-b border-[#45474B] flex items-center justify-between">
                <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.12em] text-[#B8B8B8]">
                  Human Attention Queue
                </span>
                <span className="text-[10px] font-mono-tech text-[#FF8A32] tabular-nums">
                  {totalAlerts} OPEN
                </span>
              </div>
              <div className="divide-y divide-[#45474B]/70">
                {totalAlerts === 0 ? (
                  <div className="px-4 py-6 text-center text-xs text-[#B8B8B8]">
                    <ShieldCheck className="w-5 h-5 text-[#55B987] mx-auto mb-2" />
                    No pending approvals or unverified evidence records.
                  </div>
                ) : (
                  <>
                    {totalPendingApprovals > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          setNotifOpen(false)
                          setRoute('approval-center')
                        }}
                        className="w-full text-left px-3.5 py-3 hover:bg-[#383A3F] transition-colors cursor-pointer flex items-start gap-3"
                      >
                        <ShieldCheck className="w-4 h-4 text-[#F5B942] shrink-0 mt-0.5" />
                        <div>
                          <div className="text-xs font-semibold text-[#F5F2ED]">
                            {totalPendingApprovals} pending approval
                            {totalPendingApprovals > 1 ? 's' : ''}
                          </div>
                          <div className="text-[11px] text-[#B8B8B8]">
                            Requires explicit human authorization before action.
                          </div>
                        </div>
                      </button>
                    )}
                    {totalUnverifiedCount > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          setNotifOpen(false)
                          setRoute('evidence-vault')
                        }}
                        className="w-full text-left px-3.5 py-3 hover:bg-[#383A3F] transition-colors cursor-pointer flex items-start gap-3"
                      >
                        <FileWarning className="w-4 h-4 text-[#FF8A32] shrink-0 mt-0.5" />
                        <div>
                          <div className="text-xs font-semibold text-[#F5F2ED]">
                            {totalUnverifiedCount} unverified document
                            {totalUnverifiedCount > 1 ? 's' : ''}
                          </div>
                          <div className="text-[11px] text-[#B8B8B8]">
                            Stored evidence awaits human verification review.
                          </div>
                        </div>
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </div>

        {/* User profile pill */}
        <div className="flex items-center gap-2.5 pl-2 border-l border-[#45474B]">
          <div className="w-8 h-8 rounded-[4px] bg-[#383A3F] border border-[#5A5C61] flex items-center justify-center shrink-0">
            <User className="w-4 h-4 text-[#FF8A32]" />
          </div>
          <div className="hidden xl:block leading-tight">
            <div className="text-xs font-semibold text-[#F5F2ED]">Recovery Operator</div>
            <div className="text-[10px] font-mono-tech text-[#8D8E92]">Local Session</div>
          </div>
        </div>
      </div>
    </header>
  )
}
