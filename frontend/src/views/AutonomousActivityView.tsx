import { useMemo, useState } from 'react'
import { Activity, Search } from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { formatTimestamp } from '../lib/format'
import type { ActivityCategory } from '../types/restore'
import {
  EmptyState,
  Panel,
  SectionHeader,
  StatusBadge,
} from '../components/ui/Primitives'

const CATEGORIES: Array<{ id: 'all' | ActivityCategory; label: string }> = [
  { id: 'all', label: 'All Events' },
  { id: 'mission', label: 'Missions' },
  { id: 'planning', label: 'Planning' },
  { id: 'evidence', label: 'Evidence' },
  { id: 'document_ai', label: 'Document AI' },
  { id: 'approval', label: 'Approvals' },
]

export function AutonomousActivityView() {
  const { activeMission, activities } = useRestore()
  const [filter, setFilter] = useState<'all' | ActivityCategory>('all')
  const [search, setSearch] = useState('')

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return activities.filter((evt) => {
      if (filter !== 'all' && evt.category !== filter) return false
      if (
        q &&
        !evt.title.toLowerCase().includes(q) &&
        !evt.description.toLowerCase().includes(q) &&
        !evt.source.toLowerCase().includes(q)
      ) {
        return false
      }
      return true
    })
  }, [activities, filter, search])

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Traceable System Audit Log"
        title="Autonomous Activity"
        description={
          activeMission
            ? `Real chronological event feed derived strictly from backend database records for "${activeMission.title}". Zero synthetic logs.`
            : 'Real chronological event feed derived strictly from backend database records.'
        }
        actions={
          <div className="px-3 py-1.5 bg-[#26282B] border border-[#45474B] rounded-[4px] text-[11px] font-mono-tech text-[#B8B8B8] tabular-nums">
            {filtered.length} / {activities.length} EVENTS
          </div>
        }
      />

      <Panel className="overflow-hidden">
        {/* Filter bar */}
        <div className="p-4 bg-[#26282B] border-b border-[#45474B] flex flex-col lg:flex-row gap-3 lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-1.5">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                type="button"
                onClick={() => setFilter(cat.id)}
                className={`px-3 py-1.5 text-[11px] font-mono-tech rounded-[4px] border transition-colors cursor-pointer ${
                  filter === cat.id
                    ? 'bg-[#FF8A32] border-[#FF8A32] text-[#202124] font-semibold'
                    : 'bg-[#303236] border-[#45474B] text-[#B8B8B8] hover:text-[#F5F2ED]'
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <div className="relative w-full lg:w-72">
            <Search className="w-4 h-4 text-[#8D8E92] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search activity log…"
              className="w-full pl-9 pr-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
            />
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={Activity}
              title="No matching activity records"
              description="No backend events match the active filter. Events are appended strictly from persisted mission, plan, evidence, Doc AI, and approval records."
            />
          </div>
        ) : (
          <div className="divide-y divide-[#45474B]/70">
            {filtered.map((evt) => {
              const barColor =
                evt.status === 'success'
                  ? 'bg-[#55B987]'
                  : evt.status === 'warning'
                    ? 'bg-[#F5B942]'
                    : evt.status === 'error'
                      ? 'bg-[#EF6461]'
                      : evt.status === 'accent'
                        ? 'bg-[#FF8A32]'
                        : 'bg-[#5A5C61]'

              return (
                <div
                  key={evt.id}
                  className="p-4 flex items-start gap-4 hover:bg-[#383A3F]/30 transition-colors"
                >
                  <div className={`w-1 self-stretch rounded-[1px] shrink-0 ${barColor}`} />
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                      <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <span className="text-sm font-semibold text-[#F5F2ED]">{evt.title}</span>
                        {evt.badge && (
                          <StatusBadge
                            label={evt.badge}
                            tone={evt.badge === 'AI SUGGESTION' ? 'ai' : evt.status}
                          />
                        )}
                      </div>
                      <span className="text-[11px] font-mono-tech text-[#8D8E92] shrink-0">
                        {formatTimestamp(evt.timestamp)}
                      </span>
                    </div>
                    <p className="text-xs text-[#B8B8B8] leading-relaxed">{evt.description}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-3 text-[10px] font-mono-tech text-[#8D8E92]">
                      <span>TABLE: {evt.source}</span>
                      <span>CAT: {evt.category.toUpperCase()}</span>
                      {evt.metadata && <span className="text-[#FF8A32]">{evt.metadata}</span>}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Panel>
    </div>
  )
}
