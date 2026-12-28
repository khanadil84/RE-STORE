import React from 'react'
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Cpu,
  FileCheck2,
  FolderLock,
  Gauge,
  LayoutDashboard,
  Mic,
  Network,
  Settings,
  Sparkles,
  X,
} from 'lucide-react'
import { useRestore } from '../../context/RestoreContext'
import type { NavRoute } from '../../types/restore'
import { BrandMark } from '../ui/Primitives'

interface NavItem {
  id: NavRoute
  label: string
  shortLabel: string
  icon: React.ComponentType<{ className?: string }>
  badgeKey?: 'approvals' | 'evidence'
}

const NAV_ITEMS: NavItem[] = [
  { id: 'mission-control', label: 'Mission Control', shortLabel: 'Mission', icon: LayoutDashboard },
  { id: 'command-center', label: 'Command Center', shortLabel: 'Command', icon: Gauge },
  { id: 'household-twin', label: 'Household Twin', shortLabel: 'Twin', icon: Network },
  { id: 'evidence-vault', label: 'Evidence Vault', shortLabel: 'Evidence', icon: FolderLock, badgeKey: 'evidence' },
  { id: 'document-intelligence', label: 'Document Intelligence', shortLabel: 'Doc AI', icon: Cpu },
  { id: 'ai-planner', label: 'AI Recovery Planner', shortLabel: 'Planner', icon: Sparkles },
  { id: 'approval-center', label: 'Approval Center', shortLabel: 'Approvals', icon: FileCheck2, badgeKey: 'approvals' },
  { id: 'autonomous-activity', label: 'Autonomous Activity', shortLabel: 'Activity', icon: Activity },
  { id: 'recovery-timeline', label: 'Recovery Timeline', shortLabel: 'Timeline', icon: Clock3 },
  { id: 'voice-recovery', label: 'VOICE RECOVERY', shortLabel: 'Voice', icon: Mic },
  { id: 'settings', label: 'Settings', shortLabel: 'Settings', icon: Settings },
]

export function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: {
  collapsed: boolean
  onToggleCollapse: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
}) {
  const { route, setRoute, approvals, evidence, connectionState } = useRestore()

  const pendingApprovals = approvals.filter((a) => a.status === 'pending').length
  const unverifiedEvidence = evidence.filter((e) => e.verification_status === 'unverified').length

  const handleNav = (id: NavRoute) => {
    setRoute(id)
    onCloseMobile()
  }

  const sidebarContent = (isMobile = false) => {
    const isNarrow = collapsed && !isMobile

    return (
      <div className="flex flex-col h-full bg-[#26282B] border-r border-[#45474B] select-none">
        {/* Brand lockup */}
        <div
          className={`flex items-center ${
            isNarrow ? 'justify-center px-2' : 'justify-between px-4'
          } h-16 border-b border-[#45474B] shrink-0`}
        >
          <button
            type="button"
            onClick={() => handleNav('mission-control')}
            className="flex items-center gap-3 text-left cursor-pointer min-w-0"
          >
            <BrandMark size={30} />
            {!isNarrow && (
              <div className="min-w-0">
                <div className="font-display font-bold text-base tracking-[0.06em] text-[#F5F2ED] leading-none">
                  RE<span className="text-[#FF8A32]">:</span>STORE
                </div>
                <div className="mt-1 text-[9px] font-mono-tech uppercase tracking-[0.14em] text-[#B8B8B8] truncate">
                  Recover. Rebuild. Restore.
                </div>
              </div>
            )}
          </button>

          {isMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="p-1.5 text-[#B8B8B8] hover:text-[#F5F2ED] hover:bg-[#383A3F] rounded-[4px] cursor-pointer"
              aria-label="Close navigation menu"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Section indicator */}
        {!isNarrow && (
          <div className="px-4 pt-5 pb-2 flex items-center justify-between">
            <span className="text-[10px] font-mono-tech font-semibold uppercase tracking-[0.14em] text-[#8D8E92]">
              Command Modules
            </span>
            <span className="text-[10px] font-mono-tech text-[#5A5C61]">11</span>
          </div>
        )}

        {/* Navigation links */}
        <nav
          className={`flex-1 overflow-y-auto py-2 ${isNarrow ? 'px-2' : 'px-2.5'} space-y-1`}
          aria-label="Primary navigation"
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = route === item.id
            const badgeCount =
              item.badgeKey === 'approvals'
                ? pendingApprovals
                : item.badgeKey === 'evidence'
                  ? unverifiedEvidence
                  : 0

            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNav(item.id)}
                title={isNarrow ? item.label : undefined}
                aria-current={active ? 'page' : undefined}
                className={`group relative w-full flex items-center ${
                  isNarrow ? 'justify-center px-0 py-2.5' : 'justify-between px-3 py-2.5'
                } rounded-[4px] text-sm font-medium transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#383A3F] text-[#F5F2ED]'
                    : 'text-[#B8B8B8] hover:bg-[#303236] hover:text-[#F5F2ED]'
                }`}
              >
                {active && (
                  <span
                    className="absolute left-0 top-1.5 bottom-1.5 w-[3px] bg-[#FF8A32] rounded-r-[2px]"
                    aria-hidden="true"
                  />
                )}

                <span className={`flex items-center ${isNarrow ? '' : 'gap-3'} min-w-0`}>
                  <Icon
                    className={`w-[17px] h-[17px] shrink-0 transition-colors ${
                      active ? 'text-[#FF8A32]' : 'text-[#8D8E92] group-hover:text-[#F5F2ED]'
                    }`}
                  />
                  {!isNarrow && <span className="truncate text-[13px]">{item.label}</span>}
                </span>

                {!isNarrow && badgeCount > 0 && (
                  <span
                    className={`ml-2 px-1.5 py-0.5 text-[10px] font-mono-tech font-semibold rounded-[3px] border tabular-nums ${
                      item.badgeKey === 'approvals'
                        ? 'bg-[#F5B942]/15 text-[#F5B942] border-[#F5B942]/40'
                        : 'bg-[#FF8A32]/15 text-[#FF8A32] border-[#FF8A32]/40'
                    }`}
                  >
                    {badgeCount}
                  </span>
                )}

                {isNarrow && badgeCount > 0 && (
                  <span
                    className={`absolute top-1.5 right-1.5 w-2 h-2 rounded-full ${
                      item.badgeKey === 'approvals' ? 'bg-[#F5B942]' : 'bg-[#FF8A32]'
                    }`}
                  />
                )}
              </button>
            )
          })}
        </nav>

        {/* Bottom system strip & collapse toggle */}
        <div className="border-t border-[#45474B] p-2.5 shrink-0 space-y-2">
          {!isNarrow && (
            <div className="px-2.5 py-2 rounded-[4px] bg-[#202124] border border-[#45474B]">
              <div className="flex items-center justify-between text-[10px] font-mono-tech uppercase tracking-[0.08em]">
                <span className="text-[#8D8E92]">API Link</span>
                <span
                  className={
                    connectionState === 'connected'
                      ? 'text-[#55B987]'
                      : connectionState === 'checking'
                        ? 'text-[#F5B942]'
                        : 'text-[#EF6461]'
                  }
                >
                  {connectionState === 'connected'
                    ? 'ONLINE'
                    : connectionState === 'checking'
                      ? 'SYNCING'
                      : 'OFFLINE'}
                </span>
              </div>
              <div className="mt-1 text-[10px] text-[#8D8E92] font-mono-tech truncate">
                Sarvam Hackathon · v0.2.0
              </div>
            </div>
          )}

          {!isMobile && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-[4px] text-xs text-[#B8B8B8] hover:text-[#F5F2ED] hover:bg-[#303236] border border-transparent hover:border-[#45474B] transition-colors cursor-pointer"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {collapsed ? (
                <ChevronRight className="w-4 h-4" />
              ) : (
                <>
                  <ChevronLeft className="w-4 h-4" />
                  <span className="font-mono-tech text-[11px] uppercase tracking-[0.08em]">
                    Collapse Rail
                  </span>
                </>
              )}
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <>
      {/* Desktop rail */}
      <aside
        className={`hidden lg:block shrink-0 transition-[width] duration-200 ease-out sticky top-0 h-screen ${
          collapsed ? 'w-[68px]' : 'w-[252px]'
        }`}
      >
        {sidebarContent(false)}
      </aside>

      {/* Mobile overlay drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-[#18191B]/80"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative w-[264px] max-w-[82vw] h-full z-10 shadow-2xl">
            {sidebarContent(true)}
          </aside>
        </div>
      )}
    </>
  )
}
