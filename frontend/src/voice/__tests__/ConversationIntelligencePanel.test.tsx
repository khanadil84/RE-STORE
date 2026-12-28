import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import type { ConversationIntelligence } from '../../types/restore'
import { ConversationIntelligencePanel } from '../ConversationIntelligencePanel'

vi.mock('../../lib/api', () => ({
  api: {
    getConversationIntelligence: vi.fn(),
  },
}))

const getIntel = vi.mocked(api.getConversationIntelligence)

function buildFixture(): ConversationIntelligence {
  return {
    success: true,
    mission_id: 'mission-1',
    mission_title: 'Aadhaar flood recovery',
    generated_at: '2026-12-27T10:00:00Z',
    memory: {
      summary: '3 fact(s) recorded: 2 USER_STATED, 1 AI_INFERRED',
      fact_count: 3,
      by_provenance: { USER_STATED: 2, AI_INFERRED: 1, EVIDENCE_SUPPORTED: 0, UNKNOWN: 0 },
      facts: [
        {
          fact_key: 'disaster_type',
          fact_value: 'flood',
          provenance: 'USER_STATED',
          source: 'user',
        },
        {
          fact_key: 'damaged_documents',
          fact_value: 'aadhaar card, ration card',
          provenance: 'USER_STATED',
          source: 'user',
        },
        {
          fact_key: 'household_location',
          fact_value: 'patna',
          provenance: 'AI_INFERRED',
          source: 'assistant',
        },
      ],
      provenance_legend: {
        USER_STATED: 'Stated directly by the household.',
        AI_INFERRED: 'Inferred by the model — not verified.',
        EVIDENCE_SUPPORTED: 'Corroborated by an evidence file.',
        UNKNOWN: 'No provenance established.',
      },
    },
    questions: {
      answered: [{ topic: 'disaster_type', status: 'answered', answer_summary: 'flood' }],
      open: [{ topic: 'household_safety', status: 'asked' }],
      missing_topics: [
        { topic: 'household_safety', label: 'Household safety' },
        { topic: 'recovery_priority', label: 'Recovery priority' },
      ],
    },
    recovery_tasks: {
      total: 1,
      by_status: { pending: 1 },
      approval_required: 1,
      tasks: [
        {
          id: 'task-human-authorization',
          title: 'Human authorization gate',
          status: 'pending',
          approval_required: true,
          source: 'autonomous_plan',
        },
      ],
    },
    evidence: {
      available: [
        {
          id: 'ev-1',
          original_filename: 'ration_card.pdf',
          verification_status: 'unverified',
        },
      ],
      required: [
        {
          name: 'aadhaar card',
          status: 'damaged_or_lost',
          evidence_status: 'missing',
          matching_evidence_ids: [],
        },
      ],
      missing: [
        {
          name: 'aadhaar card',
          status: 'damaged_or_lost',
          evidence_status: 'missing',
          matching_evidence_ids: [],
        },
      ],
      available_count: 1,
      missing_count: 1,
    },
    approvals: {
      pending: [
        {
          id: 'apr-1',
          mission_id: 'mission-1',
          action: 'Authorize document replacement request',
          details: 'Household authorizes preparing replacement paperwork.',
          status: 'pending',
          requested_at: '2026-12-27T09:00:00Z',
          task_id: 'task-human-authorization',
          task_title: 'Human authorization gate',
          source: 'voice',
        },
      ],
      decided: [],
      pending_count: 1,
      decided_count: 0,
    },
    language: {
      session_language: 'hi-IN',
      detected_language: 'hinglish',
      recent_sessions: [],
    },
    recovery_plan: {
      exists: true,
      plan_version: '2.0',
      planning_mode: 'autonomous_rule_based',
      created_at: '2026-12-27T09:30:00Z',
      recovery_objective: 'Recover flood-damaged identity documents.',
      counts: { tasks: 7 },
      tasks: [
        {
          id: 'task_confirm_safety',
          order: 1,
          title: 'Confirm household safety and shelter',
          status: 'pending',
          approval_required: false,
          depends_on: [],
          execution: 'NOT_EXECUTED',
        },
        {
          id: 'task_human_authorization',
          order: 6,
          title: 'Obtain human authorization before any submission',
          status: 'pending',
          approval_required: true,
          depends_on: ['task_prepare_application_drafts'],
          execution: 'NOT_EXECUTED',
        },
      ],
      official_procedures_to_verify: [
        {
          document: 'aadhaar card',
          verification_step: 'Verify with the issuing authority.',
          status: 'TO_VERIFY',
          submitted: false,
          note: 'RE:STORE does not invent procedure details.',
        },
      ],
      safety_guarantees: ['Nothing is submitted without human authorization.'],
    },
    notice:
      'AI-inferred facts are not verified. Nothing in this payload has been submitted, applied for or approved.',
  }
}

describe('ConversationIntelligencePanel', () => {
  afterEach(cleanup)

  beforeEach(() => {
    getIntel.mockReset()
  })

  it('renders memory, tasks, evidence, approvals and language from the API', async () => {
    getIntel.mockResolvedValue(buildFixture())

    render(<ConversationIntelligencePanel missionId="mission-1" />)

    const memory = await screen.findByTestId('intel-memory')
    expect(memory).toBeTruthy()

    // Household facts with provenance badges
    expect(memory.textContent).toContain('flood')
    expect(memory.textContent).toContain('patna')
    expect(memory.textContent).toContain('User stated')
    expect(memory.textContent).toContain('AI inferred')
    expect(memory.textContent).toContain('Questions answered')

    // Recovery task progress + autonomous plan
    const tasks = screen.getByTestId('intel-tasks')
    expect(tasks.textContent).toContain('Human authorization gate')
    expect(tasks.textContent).toContain('NOT_EXECUTED')
    expect(tasks.textContent).toContain('human approval')
    expect(tasks.textContent).toContain('Confirm household safety and shelter')
    expect(tasks.textContent).toContain('TO_VERIFY')

    // Evidence
    const evidence = screen.getByTestId('intel-evidence')
    expect(evidence.textContent).toContain('ration_card.pdf')
    expect(evidence.textContent).toContain('aadhaar card')

    // Approvals + language
    const approvals = screen.getByTestId('intel-approvals')
    expect(approvals.textContent).toContain('Authorize document replacement request')
    expect(approvals.textContent).toContain('Human authorization gate')
    expect(approvals.textContent).toContain('session: hi-IN')
    expect(approvals.textContent).toContain('heard: hinglish')

    // Safety notice
    expect(screen.getByText(/Nothing in this payload has been submitted/i)).toBeTruthy()
  })

  it('shows an error state when the API call fails', async () => {
    getIntel.mockRejectedValue(new Error('boom'))

    render(<ConversationIntelligencePanel missionId="mission-1" />)

    const errorBox = await screen.findByTestId('intel-error')
    expect(errorBox.textContent).toContain('boom')
  })

  it('asks for a mission when none is selected and never calls the API', () => {
    render(<ConversationIntelligencePanel missionId={null} />)

    expect(screen.getByText(/Select a mission to view conversation memory/i)).toBeTruthy()
    expect(getIntel).not.toHaveBeenCalled()
  })

  it('reloads intelligence when the refresh button is clicked', async () => {
    getIntel.mockResolvedValue(buildFixture())

    render(<ConversationIntelligencePanel missionId="mission-1" />)
    await waitFor(() => expect(getIntel).toHaveBeenCalledTimes(1))

    const button = await screen.findByTestId('intel-refresh')
    fireEvent.click(button)

    await waitFor(() => expect(getIntel).toHaveBeenCalledTimes(2))
  })
})
