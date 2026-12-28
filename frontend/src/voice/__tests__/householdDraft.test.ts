import { beforeEach, describe, expect, it } from 'vitest'
import type { HouseholdInfoData } from '../../components/modals/HouseholdInfoModal'
import {
  buildVoiceHouseholdContext,
  clearHouseholdInfo,
  loadHouseholdInfo,
  saveHouseholdInfo,
} from '../householdDraft'

beforeEach(() => {
  localStorage.clear()
})

describe('voice household draft', () => {
  it('saves and loads a local draft for a mission', () => {
    saveHouseholdInfo('mission-a', {
      disasterEvent: 'Flood',
      locationArea: 'Riverbend Colony',
      householdSize: '4',
    })

    const loaded = loadHouseholdInfo('mission-a')
    expect(loaded.disasterEvent).toBe('Flood')
    expect(loaded.locationArea).toBe('Riverbend Colony')
    expect(loaded.householdSize).toBe('4')
    expect(loaded.updatedAt).toBeTruthy()

    expect(loadHouseholdInfo('mission-b')).toEqual({})
  })

  it('clears only the requested mission draft', () => {
    saveHouseholdInfo('mission-a', { disasterEvent: 'Flood' })
    saveHouseholdInfo('mission-b', { disasterEvent: 'Earthquake' })

    clearHouseholdInfo('mission-a')

    expect(loadHouseholdInfo('mission-a')).toEqual({})
    expect(loadHouseholdInfo('mission-b').disasterEvent).toBe('Earthquake')
  })

  it('builds context from whitelisted fields only and drops sensitive values', () => {
    const draft = {
      disasterEvent: 'Flood',
      notes: 'Older adult in the household',
      otp: '481902',
      password: 'hunter2',
      cardNumber: '4111111111111111',
      transcript: 'spoken words must never be stored',
    } as unknown as HouseholdInfoData

    const context = buildVoiceHouseholdContext(draft)

    expect(context).toEqual({
      disasterEvent: 'Flood',
      notes: 'Older adult in the household',
    })
    expect(context).not.toHaveProperty('otp')
    expect(context).not.toHaveProperty('password')
    expect(context).not.toHaveProperty('cardNumber')
    expect(context).not.toHaveProperty('transcript')
    expect(JSON.stringify(context)).not.toContain('481902')
    expect(JSON.stringify(context)).not.toContain('hunter2')
  })

  it('returns null when nothing usable is present', () => {
    expect(buildVoiceHouseholdContext({})).toBeNull()
    expect(buildVoiceHouseholdContext({ notes: '   ', disasterEvent: '' })).toBeNull()
  })
})
