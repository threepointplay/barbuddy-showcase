import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import App from '../App'
import { createApiClient } from '../api/client'
import type { Diagnostics, Metrics } from '../api/contracts'
import { mockSockets, withWork } from './fixtures'

afterEach(cleanup)

const measured: Metrics = {
  session_id: 'session-a',
  revision: 1,
  started_at: '2026-01-01T00:00:00Z',
  measured_at: '2026-01-01T01:00:00Z',
  tickets_received: 3,
  tickets_ready: 2,
  tickets_ready_for_pickup: 1,
  tickets_collected: 1,
  drinks_ready: 4,
  instructions_done: 3,
  instructions_skipped: 0,
  total_ready_wait_seconds: 35,
  ready_wait_seconds: {
    mean: 17.5,
    median: 17.5,
    p90: 19.5,
    p95: 20,
    maximum: 21,
  },
  ready_to_pickup_seconds: { mean: 5, median: 5, p90: 5, p95: 5, maximum: 5 },
  recorded_ready_waits: 2,
  recorded_pickup_waits: 1,
  reserved_zones: 1,
  reserved_drink_positions: 2,
  occupied_equipment_slots: 0,
  backlog: [
    { at: '2026-01-01T00:00:00Z', tickets: 0, drinks: 0 },
    { at: '2026-01-01T00:30:00Z', tickets: 1, drinks: 2 },
  ],
  bartender_utilization: { occupied_seconds: 10, capacity_seconds: 40 },
  equipment_utilization: { occupied_seconds: 0, capacity_seconds: 0 },
  staging_utilization: { occupied_seconds: 10, capacity_seconds: 20 },
}
const action = {
  instruction_id: 'prepare/ticket:1',
  kind: 'PREPARE_AND_STAGE',
  bartender_id: 'a',
  drink_ids: ['ticket:1'],
  final_drink_ids: ['ticket:1'],
  predecessor_ids: [],
  equipment_job_id: null,
  batch_id: null,
  staging_destinations: { 'ticket:1': 'Z1' },
} as const
const proposed = {
  ...action,
  drink_ids: [...action.drink_ids],
  final_drink_ids: [...action.final_drink_ids],
  predecessor_ids: [],
}
const report: NonNullable<Diagnostics['last_issued']> = {
  planning_pass_id: 'session-a:1',
  sequence: 1,
  session_id: 'session-a',
  planned_from_revision: 0,
  planned_at: '2026-01-01T00:00:00Z',
  outcome: 'issued',
  planning_failed: false,
  scored_ticket_count: 2,
  objective_weights: { time_weight: 0.5, quality_weight: 0.5 },
  selected_source: 'heuristic',
  committed_source: 'live_fifo',
  planning: null,
  milp: null,
  milp_improved_incumbent: false,
  solver_termination: null,
  predicted_score: 2,
  predicted_time_cost: 80,
  predicted_quality_cost: 0,
  error: null,
  fallback_used: true,
  commitment_rejections: 0,
  elapsed_seconds: 0.03,
  heuristic_improvements: 1,
  dispatch: {
    reason: 'selected_action_ineligible',
    checked_revision: 0,
    selected_objective: 2,
    fifo_objective: 3,
    selected_wait_cost: 80,
    fifo_wait_cost: 100,
    selected_action: { ...proposed, instruction_id: 'prepare/later:1' },
    predicted_start_seconds: 12,
    immediate_status: 'future_start',
    selected_commitment: null,
    baseline_equivalence: 'unknown',
    fifo_fallbacks: [
      {
        trigger: 'selected_action_ineligible',
        proposed,
        commitment: { revision: 0, rejection_reason: null },
        committed: proposed,
        equivalence: 'unknown',
        planning_error: null,
      },
    ],
    issued_action: proposed,
    planning_error: null,
  },
  comparison: {
    ticket_count: 2,
    fifo_wait_cost: 100,
    selected_wait_cost: 80,
    fifo_prep_seconds: 65,
    selected_prep_seconds: 55,
    wait_cost_difference: 20,
    wait_cost_improvement_percent: 20,
  },
}
const emptySummary: Diagnostics['session_planning'] = {
  completed_passes: 0,
  comparable_passes: 0,
  improved_passes: 0,
  improved_pass_percent: null,
  percentage_passes: 0,
  peak_improvement_percent: null,
  mean_improvement_percent: null,
  selected_continuations: {},
  committed_instructions: {},
  latency: null,
  heuristic_improvements: 0,
  milp_improvements: 0,
  fallback_passes: 0,
  commitment_rejections: 0,
  rejected_passes: 0,
  failed_planning_passes: 0,
  dispatch: {
    optimized_selections: {},
    optimized_commitment_attempts: 0,
    optimized_commitments: 0,
    committed_instructions: {},
    optimized_passes_with_fallback: 0,
    optimized_fallback_percent: null,
    fallback_invocations_after_optimized_selection: 0,
    successful_fallbacks: 0,
    unsuccessful_fallbacks: 0,
    superseded_fallbacks: 0,
    fallback_triggers: {},
    controller_rejections: {},
    fifo_equivalence: {},
    optimized_selections_without_immediate_work: 0,
    superseded_passes: 0,
  },
}
const negative = {
  ...report,
  planning_pass_id: 'session-a:2',
  sequence: 2,
  comparison: {
    ...report.comparison!,
    selected_wait_cost: 105,
    wait_cost_difference: -5,
    wait_cost_improvement_percent: -5,
  },
}
const fifo = {
  ...report,
  planning_pass_id: 'session-a:3',
  sequence: 3,
  planned_from_revision: 1,
  selected_source: 'initial',
  committed_source: 'initial',
  fallback_used: false,
  dispatch: null,
  comparison: {
    ...report.comparison!,
    selected_wait_cost: 100,
    wait_cost_difference: 0,
    wait_cost_improvement_percent: 0,
  },
}
const diagnostics: Diagnostics = {
  status: 'ok',
  session_id: 'session-a',
  revision: 1,
  solver_unavailable_reason: null,
  counters: {},
  latest: fifo,
  last_issued: fifo,
  session_planning: {
    ...emptySummary,
    completed_passes: 3,
    comparable_passes: 3,
    percentage_passes: 3,
    improved_passes: 1,
    improved_pass_percent: 100 / 3,
    peak_improvement_percent: 20,
    mean_improvement_percent: 5,
    selected_continuations: { fifo: 1, heuristic: 2, milp: 0 },
    committed_instructions: { fifo: 3, heuristic: 0, milp: 0 },
    dispatch: {
      ...emptySummary.dispatch,
      optimized_selections: { heuristic: 2, milp: 0 },
      committed_instructions: { live_fifo: 2, initial: 1 },
      optimized_passes_with_fallback: 2,
      optimized_fallback_percent: 100,
      fallback_invocations_after_optimized_selection: 2,
      successful_fallbacks: 2,
      fallback_triggers: { selected_action_ineligible: 2 },
      fifo_equivalence: { unknown: 2 },
      optimized_selections_without_immediate_work: 2,
    },
  },
  planning_history: [report, negative, fifo],
}

async function view(route: string, state = withWork(), impact = diagnostics) {
  const { connect, sockets } = mockSockets()
  const fetcher = vi.fn<typeof fetch>((input) => {
    if (String(input).endsWith('/metrics'))
      return Promise.resolve(Response.json(measured))
    if (String(input).endsWith('/optimizer/diagnostics'))
      return Promise.resolve(Response.json(impact))
    return Promise.resolve(new Response(null, { status: 503 }))
  })
  render(
    <MemoryRouter initialEntries={[route]}>
      <App api={createApiClient({ fetcher })} openSocket={connect} />
    </MemoryRouter>,
  )
  await waitFor(() => expect(connect).toHaveBeenCalledOnce())
  act(() => {
    sockets[0].open()
    sockets[0].publish(state)
  })
  return { fetcher }
}

it('reports authoritative queue progress and same-snapshot optimizer differences', async () => {
  const state = withWork()
  const ticket = state.tickets[0]
  ticket.drinks.push({ ...ticket.drinks[0], id: 'ticket:2', state: 'READY' })
  ticket.completed_drinks = 1
  await view('/manager', state)
  const table = screen.getByRole('table', { name: 'Active tickets' })
  const row = within(table).getByRole('row', { name: /#104/ })
  expect(row).toHaveTextContent('Taylor')
  expect(row).toHaveTextContent('In preparation')
  expect(within(row).getByRole('progressbar')).toHaveAttribute('value', '1')
  expect(within(row).getByRole('progressbar')).toHaveAttribute('max', '2')
  expect(await screen.findByText('17.5 s')).toBeVisible()
  expect(
    await screen.findByText('Peak predicted wait cost improvement'),
  ).toBeVisible()
  for (const [label, value] of [
    ['Peak predicted wait cost improvement', '+20%'],
    ['Mean predicted improvement per pass', '+5%'],
    ['Improved planning passes', '1 / 3'],
    ['Instructions committed from heuristic or MILP', '0'],
  ]) {
    expect(screen.getByText(label).parentElement).toHaveTextContent(value)
  }
  const chart = screen.getByRole('img', {
    name: 'Predicted wait cost improvement by planning pass',
  })
  const earlier = within(chart).getByTitle('Pass 1 · +20%')
  const lower = within(chart).getByTitle('Pass 2 · -5%')
  const even = within(chart).getByTitle('Pass 3 · 0%')
  expect(earlier.style.bottom).toBe('100%')
  expect(lower.style.bottom).toBe('0%')
  expect(even.style.bottom).toBe('20%')
  const sourceTable = screen.getByRole('table', {
    name: 'Planning and dispatch sources',
  })
  expect(
    within(within(sourceTable).getByRole('row', { name: /Weighted heuristic/ }))
      .getAllByRole('cell')
      .map((cell) => cell.textContent),
  ).toEqual(['2', '0'])
  fireEvent.click(screen.getByText('Latest planning decision'))
  expect(
    screen.getByText(/Model-estimated comparison for snapshot r1/),
  ).toBeVisible()
  expect(screen.getByText('0% vs FIFO')).toBeVisible()
  expect(screen.getByText('FIFO 65 s · Selected 55 s')).toBeVisible()
})

it('shows recorded dispatch reasons and expands the actual fallback decision', async () => {
  await view('/manager')
  expect(
    await screen.findByText('Optimized selections with FIFO fallback'),
  ).toBeVisible()
  expect(screen.getByText('100% of optimized selections')).toBeVisible()
  fireEvent.click(screen.getByText('Recent planning decisions (3)'))
  const table = screen.getByRole('table', { name: 'Recent planning decisions' })
  expect(
    within(table).getByRole('columnheader', { name: 'Dispatch reason' }),
  ).toBeVisible()
  const row = within(table).getAllByRole('row')[1]
  fireEvent.click(
    within(row).getByText('No eligible action in selected continuation', {
      selector: 'summary',
    }),
  )
  expect(within(row).getByText('Future predicted start')).toBeVisible()
  expect(within(row).getByText('12 s')).toBeVisible()
  expect(within(row).getByText('No commitment attempt')).toBeVisible()
  expect(
    within(row).getByText(/Committed FIFO work.*prepare\/ticket:1/),
  ).toBeVisible()
  expect(
    within(row).getByText('Operational equivalence · unknown'),
  ).toBeVisible()
})

it('shows recorded rates, waits and capacity time over the current session', async () => {
  await view('/manager/performance', withWork(), {
    ...diagnostics,
    latest: null,
    last_issued: null,
    session_planning: emptySummary,
    planning_history: [],
  })
  expect(await screen.findByText('2.0 / h')).toBeVisible()
  expect(screen.getByText('4.0 / h')).toBeVisible()
  expect(screen.getByText('1 ready for pickup')).toBeVisible()
  expect(
    screen.getByRole('row', { name: /READY to confirmed pickup/ }),
  ).toHaveTextContent('1 / 1')
  expect(screen.getByText('25.0%')).toBeVisible()
  expect(screen.getByText('50.0%')).toBeVisible()
  fireEvent.click(screen.getByText('Recorded backlog changes (2)'))
  expect(
    screen.getByRole('table', { name: 'Recorded backlog changes' }),
  ).toBeVisible()
  expect(
    await screen.findByText(
      'No recent completed passes with a defined improvement percentage.',
    ),
  ).toBeVisible()
  expect(
    screen.getByText('No planning decision has been recorded in this session.'),
  ).toBeVisible()
})
