import { useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { RestoreProvider, useRestore } from './context/RestoreContext'
import { Sidebar } from './components/layout/Sidebar'
import { TopHeader } from './components/layout/TopHeader'
import { NewMissionModal } from './components/modals/NewMissionModal'
import { ToastStack } from './components/ui/Primitives'
import { MissionControlView } from './views/MissionControlView'
import { CommandCenterView } from './views/CommandCenterView'
import { HouseholdTwinView } from './views/HouseholdTwinView'
import { EvidenceVaultView } from './views/EvidenceVaultView'
import { DocumentIntelligenceView } from './views/DocumentIntelligenceView'
import { AiRecoveryPlannerView } from './views/AiRecoveryPlannerView'
import { ApprovalCenterView } from './views/ApprovalCenterView'
import { AutonomousActivityView } from './views/AutonomousActivityView'
import { RecoveryTimelineView } from './views/RecoveryTimelineView'
import { VoiceRecoveryView } from './views/VoiceRecoveryView'
import { SettingsView } from './views/SettingsView'

function DashboardShell() {
  const { route, toasts, dismissToast, connectionState, missionError, setRoute } = useRestore()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const renderView = () => {
    switch (route) {
      case 'mission-control':
        return <MissionControlView />
      case 'command-center':
        return <CommandCenterView />
      case 'household-twin':
        return <HouseholdTwinView />
      case 'evidence-vault':
        return <EvidenceVaultView />
      case 'document-intelligence':
        return <DocumentIntelligenceView />
      case 'ai-planner':
        return <AiRecoveryPlannerView />
      case 'approval-center':
        return <ApprovalCenterView />
      case 'autonomous-activity':
        return <AutonomousActivityView />
      case 'recovery-timeline':
        return <RecoveryTimelineView />
      case 'voice-recovery':
        return <VoiceRecoveryView />
      case 'settings':
        return <SettingsView />
      default:
        return <MissionControlView />
    }
  }

  return (
    <div className="min-h-screen bg-[#202124] text-[#F5F2ED] flex">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <TopHeader onOpenMobileMenu={() => setMobileMenuOpen(true)} />

        {connectionState === 'offline' && (
          <div className="bg-[#EF6461]/15 border-b border-[#EF6461]/40 px-4 lg:px-6 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 text-[#F5F2ED]">
              <AlertTriangle className="w-4 h-4 text-[#EF6461] shrink-0" />
              <span>
                Backend API is currently unreachable
                {missionError ? ` (${missionError})` : ''}. Start FastAPI on port 8000 or update the endpoint in Settings.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setRoute('settings')}
              className="text-[11px] font-mono-tech font-semibold uppercase text-[#FF8A32] hover:underline cursor-pointer"
            >
              Open Settings →
            </button>
          </div>
        )}

        <main className="flex-1 w-full max-w-[1480px] mx-auto px-4 sm:px-6 lg:px-8 py-6 lg:py-8">
          {renderView()}
        </main>

        <footer className="border-t border-[#45474B] bg-[#26282B] px-4 lg:px-8 py-3 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92]">
          <span>RE:STORE · Recover. Rebuild. Restore.</span>
          <span>Autonomous Household Recovery Intelligence · Sarvam Hackathon</span>
        </footer>
      </div>

      <NewMissionModal />
      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  )
}

export default function App() {
  return (
    <RestoreProvider>
      <DashboardShell />
    </RestoreProvider>
  )
}
