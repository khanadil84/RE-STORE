import React, { useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react'
import { Modal, Spinner, StatusBadge } from '../ui/Primitives'

export interface HouseholdInfoField {
  key:
    | 'disasterEvent'
    | 'incidentTiming'
    | 'locationArea'
    | 'householdSize'
    | 'damagedRecords'
    | 'digitalBackups'
    | 'authorityContacted'
    | 'notes'
  label: string
  placeholder: string
  multiline?: boolean
}

export const HOUSEHOLD_INFO_FIELDS: HouseholdInfoField[] = [
  {
    key: 'disasterEvent',
    label: 'Disaster / Incident Type',
    placeholder: 'e.g., Flood, fire, cyclone, landslide (leave blank if unknown)',
  },
  {
    key: 'incidentTiming',
    label: 'Approximate Date / Timeframe',
    placeholder: 'e.g., December 2026 (leave blank if unknown)',
  },
  {
    key: 'locationArea',
    label: 'Affected Locality / Ward / District',
    placeholder: 'e.g., Ward 14, District name (optional)',
  },
  {
    key: 'householdSize',
    label: 'Number of Affected Household Members',
    placeholder: 'e.g., 4 members (leave blank if unconfirmed)',
  },
  {
    key: 'damagedRecords',
    label: 'Affected or Lost Records',
    placeholder: 'List specific ID, property, bank, medical, or education records affected',
    multiline: true,
  },
  {
    key: 'digitalBackups',
    label: 'Available Digital Copies or Backups',
    placeholder: 'e.g., Scanned PDFs on phone, email attachments, cloud folder, or none confirmed',
    multiline: true,
  },
  {
    key: 'authorityContacted',
    label: 'Local Authorities / Offices Contacted',
    placeholder: 'e.g., None yet, or specific municipal/relief office contacted',
  },
  {
    key: 'notes',
    label: 'Additional Verified Household Notes',
    placeholder: 'Any additional confirmed details or urgent constraints',
    multiline: true,
  },
]

export type HouseholdInfoData = Partial<Record<HouseholdInfoField['key'], string>> & {
  updatedAt?: string
  missingResponses?: Record<string, string>
}

export function getHouseholdInfoStorageKey(missionId: string) {
  return `restore_household_info_${missionId}`
}

export function loadHouseholdInfo(missionId: string): HouseholdInfoData {
  try {
    const raw = localStorage.getItem(getHouseholdInfoStorageKey(missionId))
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? (parsed as HouseholdInfoData) : {}
  } catch {
    return {}
  }
}

export function saveHouseholdInfo(missionId: string, data: HouseholdInfoData): HouseholdInfoData {
  const withTimestamp: HouseholdInfoData = {
    ...data,
    updatedAt: new Date().toISOString(),
  }
  try {
    localStorage.setItem(getHouseholdInfoStorageKey(missionId), JSON.stringify(withTimestamp))
  } catch {
    // ignore storage errors
  }
  return withTimestamp
}

export function formatHouseholdInfoForMission(
  baseDescription: string,
  info: HouseholdInfoData,
  missingItems: string[],
): string {
  const confirmedLines: string[] = []
  for (const field of HOUSEHOLD_INFO_FIELDS) {
    const value = (info[field.key] || '').trim()
    if (value) {
      confirmedLines.push(`- ${field.label}: ${value}`)
    }
  }

  for (const item of missingItems) {
    const answer = (info.missingResponses?.[item] || '').trim()
    if (answer) {
      confirmedLines.push(`- ${item}: ${answer}`)
    }
  }

  const unknownLabels = HOUSEHOLD_INFO_FIELDS.filter((f) => !(info[f.key] || '').trim()).map(
    (f) => f.label,
  )

  const sections = [baseDescription.trim()]
  if (confirmedLines.length > 0) {
    sections.push(`\nConfirmed household facts:\n${confirmedLines.join('\n')}`)
  }
  if (unknownLabels.length > 0) {
    sections.push(`\nUnconfirmed / unknown fields (needs verification): ${unknownLabels.join(', ')}`)
  }
  return sections.join('\n').slice(0, 5000)
}

export function HouseholdInfoModal({
  open,
  onClose,
  missionTitle,
  missionDescription,
  missingItems,
  initialData,
  onSaveLocal,
  onCreateUpdatedMission,
}: {
  open: boolean
  onClose: () => void
  missionTitle: string
  missionDescription: string
  missingItems: string[]
  initialData: HouseholdInfoData
  onSaveLocal: (data: HouseholdInfoData) => void
  onCreateUpdatedMission: (title: string, description: string, savedData: HouseholdInfoData) => Promise<boolean>
}) {
  const [draft, setDraft] = useState<HouseholdInfoData>(initialData)
  const [missingAnswers, setMissingAnswers] = useState<Record<string, string>>(
    initialData.missingResponses ?? {},
  )
  const [submittingMission, setSubmittingMission] = useState(false)

  const counts = useMemo(() => {
    const filledFields = HOUSEHOLD_INFO_FIELDS.filter((f) => (draft[f.key] || '').trim().length > 0).length
    const filledMissing = missingItems.filter((item) => (missingAnswers[item] || '').trim().length > 0).length
    return {
      confirmed: filledFields + filledMissing,
      unknown: HOUSEHOLD_INFO_FIELDS.length - filledFields + (missingItems.length - filledMissing),
    }
  }, [draft, missingAnswers, missingItems])

  const buildPayload = (): HouseholdInfoData => ({
    ...draft,
    missingResponses: { ...missingAnswers },
  })

  const handleSaveLocal = (e: React.FormEvent) => {
    e.preventDefault()
    onSaveLocal(buildPayload())
    onClose()
  }

  const handleCreateMission = async () => {
    const payload = buildPayload()
    onSaveLocal(payload)
    setSubmittingMission(true)
    const composedTitle = `${missionTitle} (Updated Profile)`.slice(0, 150)
    const composedDesc = formatHouseholdInfoForMission(missionDescription, payload, missingItems)
    const ok = await onCreateUpdatedMission(composedTitle, composedDesc, payload)
    setSubmittingMission(false)
    if (ok) {
      onClose()
    }
  }

  return (
    <Modal
      open={open}
      onClose={() => !submittingMission && onClose()}
      title="Collect Household Information"
      subtitle="Leave any field blank if unknown — RE:STORE never assumes or fills missing facts."
      maxWidth="max-w-2xl"
    >
      <form onSubmit={handleSaveLocal} className="space-y-4">
        {/* Provenance & Safety banner */}
        <div className="flex items-start gap-3 p-3 bg-[#F5B942]/10 border border-[#F5B942]/40 rounded-[4px] text-xs">
          <ShieldAlert className="w-4 h-4 text-[#F5B942] shrink-0 mt-0.5" />
          <div className="text-[#F5F2ED]/90 leading-relaxed">
            <span className="font-mono-tech font-semibold uppercase text-[#F5B942] text-[10px]">
              Privacy &amp; Persistence Notice:{' '}
            </span>
            Do not enter passwords, OTPs, or banking PINs. Saving stores a{' '}
            <span className="font-semibold">local draft</span> for this mission (no backend PATCH
            profile endpoint exists yet). To persist facts into the database and re-run Sarvam AI
            planning, use <span className="font-semibold">Save &amp; Create Updated Mission</span>.
          </div>
        </div>

        {/* Live confirmed vs unknown counts */}
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono-tech">
          <StatusBadge label={`${counts.confirmed} CONFIRMED`} tone={counts.confirmed > 0 ? 'success' : 'neutral'} dot />
          <StatusBadge label={`${counts.unknown} UNKNOWN / BLANK`} tone={counts.unknown > 0 ? 'warning' : 'success'} dot />
        </div>

        {/* Specific missing_information items returned by AI plan */}
        {missingItems.length > 0 && (
          <div className="p-3.5 bg-[#202124] border border-[#F5B942]/40 rounded-[4px] space-y-3">
            <div className="flex items-center gap-2 text-[11px] font-mono-tech uppercase tracking-[0.08em] text-[#F5B942]">
              <AlertTriangle className="w-3.5 h-3.5" />
              AI Plan Missing Information ({missingItems.length})
            </div>
            {missingItems.map((item) => {
              const val = missingAnswers[item] || ''
              const hasVal = val.trim().length > 0
              return (
                <div key={item} className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label className="text-xs font-medium text-[#F5F2ED]">{item}</label>
                    <span className="text-[9px] font-mono-tech uppercase">
                      {hasVal ? (
                        <span className="text-[#55B987] inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" /> Confirmed
                        </span>
                      ) : (
                        <span className="text-[#F5B942]">Unknown</span>
                      )}
                    </span>
                  </div>
                  <input
                    type="text"
                    value={val}
                    onChange={(e) =>
                      setMissingAnswers((prev) => ({ ...prev, [item]: e.target.value }))
                    }
                    placeholder="Enter confirmed fact, or leave blank if still unknown"
                    className="w-full px-3 py-2 bg-[#26282B] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
                  />
                </div>
              )
            })}
          </div>
        )}

        {/* Structured household fields */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          {HOUSEHOLD_INFO_FIELDS.map((field) => {
            const value = draft[field.key] || ''
            const confirmed = value.trim().length > 0
            return (
              <div
                key={field.key}
                className={field.multiline ? 'sm:col-span-2' : ''}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <label
                    htmlFor={`hh-${field.key}`}
                    className="text-[11px] font-mono-tech uppercase tracking-[0.06em] text-[#B8B8B8]"
                  >
                    {field.label}
                  </label>
                  <span
                    className={`text-[9px] font-mono-tech uppercase ${
                      confirmed ? 'text-[#55B987]' : 'text-[#8D8E92]'
                    }`}
                  >
                    {confirmed ? 'CONFIRMED' : 'UNKNOWN'}
                  </span>
                </div>
                {field.multiline ? (
                  <textarea
                    id={`hh-${field.key}`}
                    value={value}
                    onChange={(e) =>
                      setDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                    }
                    placeholder={field.placeholder}
                    rows={2}
                    className="w-full px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none resize-y"
                  />
                ) : (
                  <input
                    id={`hh-${field.key}`}
                    type="text"
                    value={value}
                    onChange={(e) =>
                      setDraft((prev) => ({ ...prev, [field.key]: e.target.value }))
                    }
                    placeholder={field.placeholder}
                    className="w-full px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
                  />
                )}
              </div>
            )
          })}
        </div>

        <div className="flex items-start gap-2 text-[11px] text-[#8D8E92] pt-1">
          <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#FF8A32]" />
          <span>
            Blank fields remain tagged as <span className="font-mono-tech text-[#F5B942]">UNKNOWN</span>.
            No domain, record, or eligibility data is ever invented.
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-3 border-t border-[#45474B]">
          <button
            type="button"
            onClick={onClose}
            disabled={submittingMission}
            className="px-3.5 py-2 text-xs font-medium text-[#B8B8B8] hover:text-[#F5F2ED] bg-[#303236] border border-[#45474B] rounded-[4px] cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submittingMission}
            className="px-3.5 py-2 text-xs font-semibold bg-[#383A3F] hover:bg-[#45474B] border border-[#5A5C61] text-[#F5F2ED] rounded-[4px] cursor-pointer"
          >
            Save Local Draft
          </button>
          <button
            type="button"
            disabled={submittingMission || counts.confirmed === 0}
            onClick={handleCreateMission}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] disabled:opacity-40 disabled:cursor-not-allowed text-[#202124] rounded-[4px] cursor-pointer"
          >
            {submittingMission ? (
              <Spinner label="Creating mission…" />
            ) : (
              'Save & Create Updated Mission'
            )}
          </button>
        </div>
      </form>
    </Modal>
  )
}
