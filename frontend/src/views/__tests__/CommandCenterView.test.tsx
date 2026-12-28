import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import type { MissionOrchestrator } from '../../types/restore'
import { CommandCenterContent } from '../CommandCenterView'

vi.mock('../../lib/api', () => ({
  api: {
    getOrchestrator: vi.fn(),
  },
}))

const getOrchestrator = vi.mocked(api.getOrchestrator)

function buildFixture(): MissionOrchestrator {
  return {
    success: true,
    mission_id: 'mission-1',
    generated_at: '2026-12-28T10:00:00Z',
    mission: {
      id: 'mission-1',
      title: 'Aadhaar flood recovery',
      description: 'Flood damaged household documents.',
      status: 'in_progress',
      created_at: '2026-12-27T08:00:00Z',
    },
    lifecycle: {
      current_stage: 'EVIDENCE_COLLECTION',
      label: 'Evidence Collection',
      stages: [
        { id: 'DISASTER_REPORTED', label: 'Disaster Reported', index: 0, status: 'completed' },
        { id: 'HOUSEHOLD_ASSESSMENT', label: 'Household Assessment', index: 1, status: 'completed' },
        { id: 'EVIDENCE_COLLECTION', label: 'Evidence Collection', index: 2, status: 'current' },
        { id: 'DOCUMENT_IDENTIFICATION', label: 'Document Identification', index: 3, status: 'upcoming' },
        { id: 'RECOVERY_PLANNING', label: 'Recovery Planning', index: 4, status: 'upcoming' },
        { id: 'TASK_PREPARATION', label: 'Task Preparation', index: 5, status: 'upcoming' },
        { id: 'AWAITING_APPROVAL', label: 'Awaiting Approval', index: 6, status: 'upcoming' },
        { id: 'AUTHORIZED_ACTION', label: 'Authorized Action', index: 7, status: 'upcoming' },
        { id: 'OUTCOME_VERIFICATION', label: 'Outcome Verification', index: 8, status: 'upcoming' },
        { id: 'RECOVERY_COMPLETED', label: 'Recovery Completed', index: 9, status: 'upcoming' },
      ],
      allowed_next: ['DOCUMENT_IDENTIFICATION', 'RECOVERY_PLANNING'],
    },
    progress: {
      percent: 22,
      stage_index: 2,
      stages_total: 10,
      tasks_total: 3,
      tasks_completed: 1,
      task_completion_percent: 33,
    },
    decision: {
      mission_id: 'mission-1',
      current_stage: 'EVIDENCE_COLLECTION',
      decided_at: '2026-12-28T10:00:00Z',
      emergency_mode: false,
      recommended_action: {
        type: 'collect_evidence',
        label: 'Collect evidence: aadhaar card',
        target_id: null,
        category: 'identity_documentation',
      },
      reason: 'The household reported a damaged aadhaar card and no matching evidence is stored yet.',
      supporting_facts: [
        { key: 'damaged_documents', value: 'aadhaar card', provenance: 'USER_STATED' },
      ],
      evidence_references: [
        {
          evidence_id: 'ev-1',
          filename: 'ration_card.jpg',
          verification_status: 'unverified',
        },
      ],
      confidence: 'medium',
      missing_information: ['Missing evidence: aadhaar card'],
      requires_human_approval: false,
      blocked_tasks: [
        {
          id: 't2',
          title: 'Submit replacement form',
          category: 'identity_documentation',
          depends_on: ['t1'],
        },
      ],
      pending_approvals: [
        { id: 'a1', action: 'Submit replacement request', task_id: 't1' },
      ],
      verified_outcomes_count: 0,
      notice: 'Nothing was executed without human approval.',
    },
    priorities: {
      emergency_mode: false,
      tasks: [
        {
          id: 't1',
          title: 'Gather proof of address',
          status: 'pending',
          category: 'administrative',
          score: 40,
          emergency: false,
          blocked: false,
          approval_required: false,
        },
      ],
    },
    critical_missing_evidence: [
      {
        name: 'aadhaar card',
        status: 'damaged_or_lost',
        matching_evidence_ids: [],
        evidence_status: 'missing',
      },
    ],
    blocked_tasks: [
      {
        id: 't2',
        title: 'Submit replacement form',
        category: 'identity_documentation',
        depends_on: ['t1'],
      },
    ],
    pending_approvals: [
      {
        id: 'a1',
        mission_id: 'mission-1',
        action: 'Submit replacement request',
        details: 'Documents are ready for human review.',
        status: 'pending',
        requested_at: '2026-12-27T09:00:00Z',
        task_id: 't1',
        task_title: 'Submit replacement form',
        source: 'test',
      },
    ],
    decided_approvals_count: 2,
    verified_outcomes: [],
    missing_information: ['Missing evidence: aadhaar card'],
    missing_topics: [],
    recent_events: [
      {
        id: 'e1',
        mission_id: 'mission-1',
        event_type: 'mission_created',
        source: 'api',
        created_at: '2026-12-27T08:00:00Z',
        payload: {},
      },
      {
        id: 'e2',
        mission_id: 'mission-1',
        event_type: 'evidence_uploaded',
        source: 'api',
        created_at: '2026-12-27T09:00:00Z',
        payload: {},
      },
    ],
    notice: 'Nothing in this payload has been submitted, applied for or approved.',
  }
}

describe('CommandCenterContent', () => {
  afterEach(cleanup)

  beforeEach(() => {
    getOrchestrator.mockReset()
  })

  it('renders lifecycle, next action, gaps, approvals, outcomes and events', async () => {
    getOrchestrator.mockResolvedValue(buildFixture())

    render(<CommandCenterContent missionId="mission-1" />)

    const metrics = await screen.findByTestId('cc-metrics')
    expect(metrics.textContent).toContain('22%')
    expect(metrics.textContent).toContain('Evidence Collection')

    const lifecycle = screen.getByTestId('cc-lifecycle')
    expect(lifecycle.textContent).toContain('Disaster Reported')
    expect(lifecycle.textContent).toContain('Evidence Collection')
    expect(lifecycle.textContent).toContain('Recovery Completed')

    const nextAction = screen.getByTestId('cc-next-action')
    expect(nextAction.textContent).toContain('COLLECT EVIDENCE')
    expect(nextAction.textContent).toContain('Collect evidence: aadhaar card')
    expect(nextAction.textContent).toContain('damaged_documents')
    expect(nextAction.textContent).toContain('aadhaar card')
    expect(nextAction.textContent).toContain('MEDIUM')

    const gaps = screen.getByTestId('cc-missing-evidence')
    expect(gaps.textContent).toContain('aadhaar card')

    const blocked = screen.getByTestId('cc-blocked')
    expect(blocked.textContent).toContain('Submit replacement form')
    expect(blocked.textContent).toContain('DEPENDS ON: t1')

    const approvals = screen.getByTestId('cc-approvals')
    expect(approvals.textContent).toContain('Submit replacement request')
    expect(approvals.textContent).toContain('PENDING')

    const outcomes = screen.getByTestId('cc-outcomes')
    expect(outcomes.textContent).toContain('Completed tasks alone never count')

    const timeline = screen.getByTestId('cc-timeline')
    expect(timeline.textContent).toContain('EVIDENCE UPLOADED')
    expect(timeline.textContent).toContain('MISSION CREATED')

    expect(
      screen.getByText(/Nothing in this payload has been submitted/i),
    ).toBeTruthy()
  })

  it('shows an error state with retry when the API call fails', async () => {
    getOrchestrator.mockRejectedValue(new Error('boom'))

    render(<CommandCenterContent missionId="mission-1" />)

    const errorBox = await screen.findByTestId('cc-error')
    expect(errorBox.textContent).toContain('boom')

    getOrchestrator.mockResolvedValue(buildFixture())
    fireEvent.click(screen.getByRole('button', { name: /retry/i }))

    await waitFor(() => expect(getOrchestrator).toHaveBeenCalledTimes(2))
    expect(await screen.findByTestId('cc-metrics')).toBeTruthy()
  })

  it('asks for a mission when none is selected and never calls the API', () => {
    render(<CommandCenterContent missionId={null} />)

    expect(screen.getByText(/No active mission selected/i)).toBeTruthy()
    expect(getOrchestrator).not.toHaveBeenCalled()
  })

  it('reloads the orchestrator when refresh is clicked', async () => {
    getOrchestrator.mockResolvedValue(buildFixture())

    render(<CommandCenterContent missionId="mission-1" />)
    await waitFor(() => expect(getOrchestrator).toHaveBeenCalledTimes(1))

    fireEvent.click(await screen.findByTestId('cc-refresh'))

    await waitFor(() => expect(getOrchestrator).toHaveBeenCalledTimes(2))
  })
})
