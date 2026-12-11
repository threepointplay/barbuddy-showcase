import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import App from '../App'
import { createApiClient } from '../api/client'
import { InstructionDisplay } from '../pages/BartenderPage'
import { mockSockets, withWork } from './fixtures'

afterEach(cleanup)

it('groups identical drinks by recipe and modifier, with counts by destination', () => {
  const snapshot = withWork()
  const ticket = snapshot.tickets[0]
  const instruction = snapshot.instructions[0]
  ticket.drinks.push(
    { ...ticket.drinks[0], id: 'ticket:2' },
    { ...ticket.drinks[0], id: 'ticket:3' },
    { ...ticket.drinks[0], id: 'ticket:4', modifiers: ['salted rim'] },
    { ...ticket.drinks[0], id: 'ticket:5', definition_id: 'pina-colada' },
  )
  instruction.drink_ids = ticket.drinks.map(({ id }) => id)
  instruction.staging_destinations = instruction.drink_ids.map((id, index) => [
    id,
    index === 2 ? 'Z2' : 'Z1',
  ])
  snapshot.zone_order.push('Z2')
  render(<InstructionDisplay snapshot={snapshot} instruction={instruction} />)
  const rows = screen.getAllByRole('article')
  expect(rows).toHaveLength(3)
  expect(
    within(rows[0]).getByRole('heading', { name: '3 × Margarita' }),
  ).toBeVisible()
  expect(within(rows[0]).getByText('no salt')).toBeVisible()
  expect(rows[0]).toHaveTextContent('2 → Zone 1')
  expect(rows[0]).toHaveTextContent('1 → Zone 2')
  expect(within(rows[1]).getByText('salted rim')).toBeVisible()
  expect(
    within(rows[2]).getByRole('heading', { name: '1 × Piña Colada' }),
  ).toBeVisible()
})

it('shows the equipment ID and distinct start and retrieval actions', () => {
  const snapshot = withWork()
  const instruction = snapshot.instructions[0]
  instruction.kind = 'START_EQUIPMENT'
  instruction.equipment_job_id = 'job'
  snapshot.equipment.jobs.push({
    id: 'job',
    equipment_id: 'blender',
    drink_ids: instruction.drink_ids,
    estimated_duration: 'PT40S',
    state: 'NOT_STARTED',
    started_at: null,
    estimated_finish_at: null,
  })
  instruction.staging_destinations = []
  const view = render(
    <InstructionDisplay snapshot={snapshot} instruction={instruction} />,
  )
  expect(screen.getByLabelText('Current instruction')).toHaveTextContent(
    'Start blender',
  )
  expect(screen.queryByText('Zone 1')).not.toBeInTheDocument()
  instruction.kind = 'RETRIEVE_AND_STAGE'
  instruction.staging_destinations = [['ticket:1', 'Z1']]
  view.rerender(
    <InstructionDisplay snapshot={snapshot} instruction={instruction} />,
  )
  expect(screen.getByLabelText('Current instruction')).toHaveTextContent(
    'Retrieve and stage blender',
  )
  expect(screen.getByText('Zone 1')).toBeVisible()
})

it('targets the visible instruction and requires key release before the next acknowledgement', async () => {
  vi.useFakeTimers()
  const { connect, sockets } = mockSockets()
  const first = withWork()
  const next = withWork(2)
  next.instructions[0].id = 'work-2'
  next.bartenders[0].active_instruction_id = 'work-2'
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json(next))
    .mockImplementation(() => new Promise(() => {}))
  const view = render(
    <MemoryRouter initialEntries={['/bartender/a']}>
      <App api={createApiClient({ fetcher })} openSocket={connect} />
    </MemoryRouter>,
  )
  try {
    act(() => vi.advanceTimersByTime(0))
    act(() => {
      sockets[0].open()
      sockets[0].publish(first)
    })
    expect(screen.getByRole('heading', { name: '1 × Margarita' })).toBeVisible()
    const skip = screen.getByRole('button', { name: 'Skip' })
    fireEvent.keyDown(skip, { code: 'Space' })
    fireEvent.keyUp(skip, { code: 'Space' })
    expect(fetcher).not.toHaveBeenCalled()
    await act(async () => {
      fireEvent.keyDown(document.body, { code: 'Space' })
    })
    expect(fetcher.mock.calls[0][0]).toContain('/work-1/done')
    fireEvent.keyDown(document.body, { code: 'Space', repeat: true })
    fireEvent.keyDown(document.body, { code: 'Space' })
    expect(fetcher).toHaveBeenCalledTimes(1)
    fireEvent.keyUp(document.body, { code: 'Space' })
    fireEvent.keyDown(document.body, { code: 'Space' })
    expect(fetcher.mock.calls[1][0]).toContain('/work-2/done')
    expect(screen.getByRole('button', { name: /Done/ })).toBeDisabled()
    act(() => sockets[0].disconnect())
    expect(screen.getByRole('heading', { name: '1 × Margarita' })).toBeVisible()
    expect(screen.getByText(/Showing last known state/)).toBeVisible()
  } finally {
    view.unmount()
    vi.useRealTimers()
  }
})

it('requires deliberate skip and physical clearance confirmations for an equipment start', async () => {
  vi.useFakeTimers()
  const { connect, sockets } = mockSockets()
  const active = withWork()
  const instruction = active.instructions[0]
  instruction.kind = 'START_EQUIPMENT'
  instruction.equipment_job_id = 'job'
  instruction.final_drink_ids = []
  active.equipment.jobs.push({
    id: 'job',
    equipment_id: 'blender',
    drink_ids: instruction.drink_ids,
    estimated_duration: 'PT40S',
    state: 'NOT_STARTED',
    started_at: null,
    estimated_finish_at: null,
  })
  active.equipment.occupied_job_ids = ['job']
  const skipped = structuredClone(active)
  skipped.revision += 1
  skipped.instructions[0].state = 'SKIPPED'
  skipped.bartenders[0].active_instruction_id = null
  skipped.equipment.uncertain_job_ids = ['job']
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(skipped))
    .mockImplementation(() => new Promise(() => {}))
  try {
    render(
      <MemoryRouter initialEntries={['/bartender/a']}>
        <App api={createApiClient({ fetcher })} openSocket={connect} />
      </MemoryRouter>,
    )
    act(() => vi.advanceTimersByTime(0))
    act(() => {
      sockets[0].open()
      sockets[0].publish(active)
    })
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }))
    expect(fetcher).not.toHaveBeenCalled()
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'Confirm skip' })),
    )
    expect(fetcher.mock.calls[0][0]).toContain('/work-1/skip')
    fireEvent.click(screen.getByText('Equipment clearance required (1)'))
    fireEvent.click(
      screen.getByRole('button', { name: 'Reconcile skipped start' }),
    )
    expect(fetcher).toHaveBeenCalledTimes(1)
    fireEvent.click(
      screen.getByRole('button', { name: 'Confirm physically clear' }),
    )
    expect(fetcher.mock.calls[1][0]).toBe(
      '/api/v1/equipment/skipped-starts/work-1/reconcile',
    )
    expect(screen.getByText('Equipment clearance required (1)')).toBeVisible()
  } finally {
    cleanup()
    vi.useRealTimers()
  }
})
