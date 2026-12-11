import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApiClient } from '../api/client'
import { canCommand } from '../operations/state'
import { createOperationalStore } from '../operations/store'
import type { OperationalStore } from '../operations/store'
import {
  selectCurrentInstruction,
  selectPickupTickets,
} from '../operations/selectors'
import { mockSockets, snapshot, withWork } from './fixtures'

describe('operational synchronization and commands', () => {
  let store: OperationalStore
  let fetcher: ReturnType<typeof vi.fn<typeof fetch>>
  let live: ReturnType<typeof mockSockets>

  beforeEach(() => {
    vi.useFakeTimers()
    fetcher = vi.fn<typeof fetch>()
    live = mockSockets()
    store = createOperationalStore(createApiClient({ fetcher }), live.connect)
    store.start()
    vi.advanceTimersByTime(0)
  })

  afterEach(() => {
    store.stop()
    vi.useRealTimers()
  })

  function sync(index = 0, state = snapshot()) {
    live.sockets[index].open()
    live.sockets[index].publish(state)
  }

  it('waits for a validated first snapshot and reconnects after a malformed message or disconnect', async () => {
    expect(live.sockets).toHaveLength(1)
    live.sockets[0].open()
    expect(store.getState().connection).toBe('synchronizing')
    await expect(
      store.execute({ kind: 'clockIn', bartenderId: 'a' }, 'session-a'),
    ).resolves.toMatchObject({ status: 'blocked' })
    live.sockets[0].publish({ type: 'unsupported' })
    expect(store.getState().connection).toBe('reconnecting')
    expect(live.sockets[0].close).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(499)
    expect(live.sockets).toHaveLength(1)
    vi.advanceTimersByTime(1)
    sync(1, snapshot(2))
    expect(canCommand(store.getState())).toBe(true)
    live.sockets[1].disconnect()
    expect(store.getState().snapshot?.revision).toBe(2)
    expect(canCommand(store.getState())).toBe(false)
    await expect(
      store.execute({ kind: 'clockIn', bartenderId: 'a' }, 'session-a'),
    ).resolves.toMatchObject({ status: 'blocked' })
    expect(fetcher).not.toHaveBeenCalled()
    vi.advanceTimersByTime(500)
    sync(2, snapshot(3))
    live.sockets[1].publish(snapshot(99, 'obsolete'))
    live.sockets[1].disconnect()
    expect(store.getState()).toMatchObject({
      connection: 'synchronized',
      snapshot: { revision: 3 },
    })
  })

  it('applies backoff if opening fails or the server sends no initial snapshot and cancels retries on stop', () => {
    live.connect.mockImplementationOnce(() => {
      throw new Error('unavailable')
    })
    vi.advanceTimersByTime(5000)
    expect(store.getState().syncError).toMatch(/Timed out/)
    vi.advanceTimersByTime(500)
    expect(live.connect).toHaveBeenCalledTimes(2)
    vi.advanceTimersByTime(500)
    expect(live.connect).toHaveBeenCalledTimes(2)
    vi.advanceTimersByTime(500)
    expect(live.connect).toHaveBeenCalledTimes(3)
    live.sockets[1].disconnect()
    store.stop()
    vi.advanceTimersByTime(60_000)
    expect(live.connect).toHaveBeenCalledTimes(3)
  })

  it('locks conflicting interactions and never projects DONE, readiness, or released staging locally', async () => {
    const working = withWork()
    sync(0, working)
    let respond!: (response: Response) => void
    fetcher.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          respond = resolve
        }),
    )
    const pending = store.execute(
      { kind: 'done', bartenderId: 'a', instructionId: 'work-1' },
      'session-a',
    )
    expect(store.getState().pending[0].status).toBe('sending')
    await expect(
      store.execute(
        { kind: 'skip', bartenderId: 'a', instructionId: 'work-1' },
        'session-a',
      ),
    ).resolves.toMatchObject({ status: 'blocked' })
    await expect(
      store.execute(
        { kind: 'done', bartenderId: 'a', instructionId: 'future' },
        'session-a',
      ),
    ).resolves.toMatchObject({ status: 'blocked' })
    const retained = store.getState().snapshot
    expect(selectCurrentInstruction(retained, 'a')?.id).toBe('work-1')
    expect(selectPickupTickets(retained)).toEqual([])
    expect(retained?.zones[0].ticket_id).toBe('ticket')
    live.sockets[0].publish(withWork(5))
    respond(Response.json(withWork(3)))
    await expect(pending).resolves.toMatchObject({ status: 'confirmed' })
    expect(store.getState().snapshot?.revision).toBe(5)
    expect(fetcher).toHaveBeenCalledOnce()
  })

  it('reconciles uncertain commands before enabling an explicit retry with the original identity', async () => {
    sync(0, withWork())
    fetcher
      .mockRejectedValueOnce(new TypeError('lost response'))
      .mockResolvedValueOnce(Response.json(withWork(2)))
    const action = {
      kind: 'done',
      bartenderId: 'a',
      instructionId: 'work-1',
    } as const
    const result = await store.execute(action, 'session-a')
    expect(result.status).toBe('uncertain')
    const { key } = store.getState().pending[0].identity
    await expect(store.retry(key)).resolves.toMatchObject({ status: 'blocked' })
    vi.advanceTimersByTime(0)
    sync(1, withWork(2))
    expect(fetcher).toHaveBeenCalledOnce()
    await expect(store.execute(action, 'session-a')).resolves.toMatchObject({
      status: 'blocked',
    })
    await expect(store.retry(key)).resolves.toEqual({
      status: 'confirmed',
      key,
    })
    expect(fetcher.mock.calls[1][0]).toBe(fetcher.mock.calls[0][0])
    expect(fetcher.mock.calls[1][1]?.headers).toEqual(
      fetcher.mock.calls[0][1]?.headers,
    )
  })

  it('drops pending commands and delayed REST results when the live session changes', async () => {
    sync(0, snapshot(4))
    let respond!: (response: Response) => void
    let respondRead!: (response: Response) => void
    fetcher.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          respond = resolve
        }),
    )
    fetcher.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          respondRead = resolve
        }),
    )
    const command = store.execute(
      { kind: 'clockIn', bartenderId: 'a' },
      'session-a',
    )
    const refresh = store.refresh()
    live.sockets[0].publish(snapshot(5, 'session-b'))
    respond(Response.json(snapshot(12)))
    respondRead(Response.json(snapshot(13)))
    await expect(command).resolves.toEqual({ status: 'obsolete' })
    await refresh
    expect(store.getState()).toMatchObject({
      snapshot: { session_id: 'session-b', revision: 5 },
      pending: [],
    })
    await expect(
      store.execute({ kind: 'clockOut', bartenderId: 'a' }, 'session-a'),
    ).resolves.toMatchObject({ status: 'blocked' })
  })

  it('establishes a reset returned by REST only after a fresh socket confirms the session', async () => {
    sync(0, snapshot(4))
    fetcher.mockResolvedValueOnce(Response.json(snapshot(5, 'session-b')))
    await expect(
      store.execute({ kind: 'reset' }, 'session-a'),
    ).resolves.toMatchObject({ status: 'confirmed' })
    expect(store.getState()).toMatchObject({
      connection: 'reconnecting',
      snapshot: { session_id: 'session-a' },
    })
    vi.advanceTimersByTime(0)
    sync(1, snapshot(5, 'session-b'))
    expect(store.getState()).toMatchObject({
      connection: 'synchronized',
      snapshot: { session_id: 'session-b' },
    })
  })
})
