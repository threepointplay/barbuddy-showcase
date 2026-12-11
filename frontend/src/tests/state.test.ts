import { describe, expect, it } from 'vitest'
import { initialState, reduceOperations } from '../operations/state'
import type { OperationalState } from '../operations/state'
import { snapshot } from './fixtures'

function open(state = initialState, generation = 1) {
  return reduceOperations(
    reduceOperations(state, { type: 'connecting', generation }),
    { type: 'opened', generation },
  )
}

function publish(
  state: OperationalState,
  revision: number,
  session = 'session-a',
  generation = state.generation,
) {
  return reduceOperations(state, {
    type: 'socketSnapshot',
    generation,
    snapshot: snapshot(revision, session),
    receivedAt: 42,
  })
}

describe('authoritative revision reducer', () => {
  it('rejects older revisions, preserves repeated snapshots and skips intermediate revisions', () => {
    const opened = open()
    expect(opened.connection).toBe('synchronizing')
    const applied = publish(opened, 4)
    expect(applied.connection).toBe('synchronized')
    expect(publish(applied, 2)).toBe(applied)
    const repeated = publish(applied, 4)
    expect(repeated.snapshot).toBe(applied.snapshot)
    expect(publish(repeated, 10).snapshot?.revision).toBe(10)
  })

  it('requires process-wide progression on a live socket and allows revision restart on a fresh connection', () => {
    const live = publish(open(), 8)
    expect(publish(live, 8, 'unexpected')).toBe(live)
    const reset = publish(live, 10, 'session-b')
    expect(reset.snapshot?.session_id).toBe('session-b')
    expect(publish(reset, 30)).toBe(reset)
    const reconnecting = open(reset, 2)
    expect(publish(reconnecting, 30, 'session-b', 1)).toBe(reconnecting)
    expect(publish(reconnecting, 0, 'session-c').snapshot?.revision).toBe(0)
  })

  it('guards REST updates by revision, session, sync and connection generation', () => {
    const live = publish(open(), 4)
    const update = (
      state: OperationalState,
      revision: number,
      generation = 1,
      sessionId = 'session-a',
      responseSession = sessionId,
    ) =>
      reduceOperations(state, {
        type: 'restSnapshot',
        generation,
        sessionId,
        snapshot: snapshot(revision, responseSession),
        receivedAt: 50,
      })
    expect(update(live, 3)).toBe(live)
    expect(update(live, 4).snapshot).toBe(live.snapshot)
    expect(update(live, 7, 0)).toBe(live)
    expect(update(live, 7, 1, 'session-a', 'session-b')).toBe(live)
    expect(update(live, 7).snapshot?.revision).toBe(7)
    const fresh = publish(open(live, 2), 0, 'session-b')
    expect(update(fresh, 100, 2)).toBe(fresh)
  })
})
