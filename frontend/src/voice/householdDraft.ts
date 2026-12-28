import {
  HOUSEHOLD_INFO_FIELDS,
  getHouseholdInfoStorageKey,
  loadHouseholdInfo,
  saveHouseholdInfo,
  type HouseholdInfoData,
} from '../components/modals/HouseholdInfoModal'

export { loadHouseholdInfo, saveHouseholdInfo }

export function clearHouseholdInfo(missionId: string): void {
  try {
    localStorage.removeItem(getHouseholdInfoStorageKey(missionId))
  } catch {
    // ignore storage errors
  }
}

const MAX_CONTEXT_VALUE_CHARS = 500

export function buildVoiceHouseholdContext(
  data: HouseholdInfoData,
): Record<string, string> | null {
  const context: Record<string, string> = {}
  for (const field of HOUSEHOLD_INFO_FIELDS) {
    const value = (data[field.key] || '').trim()
    if (value) {
      context[field.key] = value.slice(0, MAX_CONTEXT_VALUE_CHARS)
    }
  }
  return Object.keys(context).length > 0 ? context : null
}
