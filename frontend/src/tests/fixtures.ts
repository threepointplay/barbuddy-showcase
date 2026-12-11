import { vi } from 'vitest'
import type { Snapshot } from '../api/contracts'

export function snapshot(revision = 0, session_id = 'session-a'): Snapshot {
  return {
    session_id,
    revision,
    published_at: '2026-01-01T00:00:00Z',
    bartenders: [
      {
        id: 'a',
        clocked_in: false,
        active_instruction_id: null,
        display_name: null,
      },
    ],
    tickets: [],
    ready_for_pickup_ticket_ids: [],
    instructions: [],
    batches: [],
    zones: [],
    zone_order: [],
    servers: { server: 'Taylor', riley: 'Riley' },
    recipe_names: { margarita: 'Margarita', 'pina-colada': 'Piña Colada' },
    equipment: {
      units: [],
      jobs: [],
      occupied_job_ids: [],
      uncertain_job_ids: [],
      free_slots_by_equipment_id: {},
    },
    reconciled_equipment_starts: [],
  }
}

export function withWork(revision = 1): Snapshot {
  const state = snapshot(revision)
  state.bartenders = [
    {
      id: 'a',
      clocked_in: true,
      active_instruction_id: 'work-1',
      display_name: 'Alex',
    },
  ]
  state.instructions = [
    {
      id: 'work-1',
      kind: 'PREPARE_AND_STAGE',
      bartender_id: 'a',
      state: 'STARTED',
      drink_ids: ['ticket:1'],
      final_drink_ids: ['ticket:1'],
      staging_destinations: [['ticket:1', 'Z1']],
      predecessor_instruction_ids: [],
      description: 'Make one Margarita',
      batch_id: null,
      equipment_job_id: null,
      displayed_at: state.published_at,
      resolved_at: null,
    },
  ]
  state.tickets = [
    {
      id: 'ticket',
      arrived_at: state.published_at,
      ready_at: null,
      collected_at: null,
      completed_drinks: 0,
      display_number: '104',
      pos_reference: null,
      state: 'STARTED',
      collected: false,
      zone_ids: ['Z1'],
      server_id: 'server',
      server_name: 'Taylor',
      pending_server_transfer: null,
      drinks: [
        {
          id: 'ticket:1',
          ticket_id: 'ticket',
          definition_id: 'margarita',
          modifiers: ['no salt'],
          state: 'STARTED',
        },
      ],
    },
  ]
  state.zones = [
    {
      id: 'Z1',
      capacity: 3,
      state: 'ASSIGNED',
      ticket_id: 'ticket',
      drink_ids: [],
    },
  ]
  state.zone_order = ['Z1']
  return state
}

export function mockSockets() {
  const sockets: MockSocket[] = []
  class MockSocket extends EventTarget {
    onopen?: () => void
    onclose?: () => void
    onerror?: () => void
    onmessage?: (event: MessageEvent<unknown>) => void
    close = vi.fn()

    open() {
      this.onopen?.()
    }
    disconnect() {
      this.onclose?.()
    }
    publish(value: unknown) {
      this.onmessage?.(
        new MessageEvent('message', { data: JSON.stringify(value) }),
      )
    }
  }
  const connect = vi.fn(() => {
    const socket = new MockSocket()
    sockets.push(socket)
    // The fixture supplies only the native WebSocket surface used by the client.
    return socket as unknown as WebSocket
  })
  return { connect, sockets }
}

export function withReadyPickup(revision = 2) {
  const state = withWork(revision)
  const [ticket] = state.tickets
  ticket.state = 'READY'
  ticket.ready_at = state.published_at
  ticket.completed_drinks = 1
  ticket.drinks[0].state = 'READY'
  ticket.zone_ids = ['Z1', 'Z2']
  state.ready_for_pickup_ticket_ids = [ticket.id]
  state.zone_order = ['Z1', 'Z2', 'Z3']
  state.zones = [
    {
      id: 'Z3',
      state: 'AVAILABLE',
      ticket_id: null,
      capacity: 3,
      drink_ids: [],
    },
    { ...state.zones[0], id: 'Z2', state: 'READY' },
    { ...state.zones[0], id: 'Z1', state: 'READY' },
  ]
  return state
}
