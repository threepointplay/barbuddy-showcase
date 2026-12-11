import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import App from '../App'
import { createApiClient } from '../api/client'
import { mockSockets, withReadyPickup, withWork } from './fixtures'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

function pickup(initial = withReadyPickup()) {
  vi.useFakeTimers()
  const { connect, sockets } = mockSockets()
  const fetcher = vi
    .fn<typeof fetch>()
    .mockImplementation(() => new Promise(() => {}))
  render(
    <MemoryRouter initialEntries={['/pickup']}>
      <App api={createApiClient({ fetcher })} openSocket={connect} />
    </MemoryRouter>,
  )
  act(() => vi.advanceTimersByTime(0))
  act(() => {
    sockets[0].open()
    sockets[0].publish(initial)
  })
  return { socket: sockets[0], fetcher }
}

const zone = (n: number) =>
  screen.getByRole('button', { name: new RegExp(`^Zone ${n}\\b`) })

it('keeps physical order and awaits authoritative whole-ticket collection', () => {
  const { fetcher, socket } = pickup()
  const buttons = screen.getAllByRole('button', { name: /^Zone / })
  expect(buttons).toEqual([zone(1), zone(2), zone(3)])
  expect(zone(2)).toHaveTextContent('Zone 1 + Zone 2')
  fireEvent.click(zone(3))
  fireEvent.click(zone(3))
  fireEvent.click(zone(1))
  expect(zone(1)).toHaveTextContent('Tap again to collect')
  fireEvent.click(zone(2))
  expect(fetcher).not.toHaveBeenCalled()
  fireEvent.click(zone(2))
  expect(fetcher.mock.calls[0][0]).toBe('/api/v1/tickets/ticket/collect')
  for (const n of [1, 2]) {
    expect(zone(n)).toHaveAttribute('aria-disabled', 'true')
    expect(zone(n)).toHaveTextContent('#104')
    expect(zone(n)).toHaveTextContent('Confirming pickup')
  }
  const collected = withReadyPickup(3)
  collected.tickets[0].collected = true
  collected.ready_for_pickup_ticket_ids = []
  collected.zones = collected.zones.map((z) => ({
    ...z,
    state: 'AVAILABLE',
    ticket_id: null,
  }))
  act(() => socket.publish(collected))
  expect(zone(1)).toHaveTextContent('AVAILABLE')
  expect(zone(2)).toHaveTextContent('AVAILABLE')
})

it('expires the gesture and clears it on ownership, readiness, session and connection changes', () => {
  const { fetcher, socket } = pickup()
  fireEvent.click(zone(1))
  act(() => vi.advanceTimersByTime(1201))
  expect(zone(1)).not.toHaveTextContent('Tap again')
  fireEvent.click(zone(1))
  const transferred = withReadyPickup(3)
  transferred.tickets[0].server_id = 'riley'
  transferred.tickets[0].server_name = 'Riley'
  act(() => socket.publish(transferred))
  fireEvent.click(zone(1))
  expect(fetcher).not.toHaveBeenCalled()
  act(() => socket.publish(withWork(4)))
  expect(zone(1)).toHaveTextContent('NOT READY')
  fireEvent.click(zone(1))
  fireEvent.click(zone(1))
  expect(fetcher).not.toHaveBeenCalled()
  act(() => socket.publish(withReadyPickup(5)))
  fireEvent.click(zone(1))
  const reset = withReadyPickup(6)
  reset.session_id = 'new'
  act(() => socket.publish(reset))
  fireEvent.click(zone(1))
  expect(fetcher).not.toHaveBeenCalled()
  act(() => socket.disconnect())
  expect(zone(1)).not.toHaveTextContent('Tap again')
  fireEvent.click(zone(1))
  expect(fetcher).not.toHaveBeenCalled()
})

it('requests and accepts a server transfer without changing displayed ownership optimistically', () => {
  const { socket, fetcher } = pickup()
  fireEvent.click(screen.getByText('Server transfers'))
  fireEvent.change(screen.getByLabelText('Receiving server for ticket 104'), {
    target: { value: 'riley' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Request transfer' }))
  expect(fetcher.mock.calls[0][0]).toBe(
    '/api/v1/tickets/ticket/server-transfers',
  )
  expect(zone(1)).toHaveTextContent('Taylor')
  const pending = withReadyPickup(3)
  pending.tickets[0].pending_server_transfer = {
    id: 'transfer',
    receiving_server_id: 'riley',
  }
  act(() => socket.publish(pending))
  expect(screen.getByRole('button', { name: 'Accept transfer' })).toBeDisabled()
})

it('requires the receiving server to explicitly accept the matching transfer', () => {
  const pending = withReadyPickup()
  pending.tickets[0].pending_server_transfer = {
    id: 'transfer',
    receiving_server_id: 'riley',
  }
  const { fetcher } = pickup(pending)
  fireEvent.click(screen.getByText('Server transfers'))
  fireEvent.click(screen.getByRole('checkbox', { name: /Riley/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Accept transfer' }))
  expect(fetcher.mock.calls[0][0]).toBe(
    '/api/v1/tickets/ticket/server-transfers/transfer/accept',
  )
  expect(fetcher.mock.calls[0][1]?.body).toBe('{"server_id":"riley"}')
  expect(zone(1)).toHaveTextContent('Taylor')
})
