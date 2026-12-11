// @vitest-environment node
import { expect, it } from 'vitest'
import { createApiClient } from '../api/client'
import { createCommand } from '../api/commands'
import type { Snapshot } from '../api/contracts'
import { createOperationalStore } from '../operations/store'
import { selectCurrentInstruction } from '../operations/selectors'

it.runIf(import.meta.env.MODE === 'backend-smoke')(
  'reads FastAPI, synchronizes via WebSocket and observes confirmed preparation and pickup',
  async () => {
    const api = createApiClient({
      origin: import.meta.env.VITE_API_ORIGIN || 'http://127.0.0.1:8000',
    })
    const initial = await api.read('/api/v1/state', {})
    expect(initial.bartenders.find(({ id }) => id === 'a')).toMatchObject({
      clocked_in: false,
    })
    expect(initial.tickets).toHaveLength(0)
    const store = createOperationalStore(api)
    const observed: Snapshot[] = []
    const unsubscribe = store.subscribe(() => {
      const { snapshot, connection, wireRevision } = store.getState()
      if (
        snapshot &&
        connection === 'synchronized' &&
        wireRevision === snapshot.revision
      )
        observed.push(snapshot)
    })
    store.start()
    try {
      await expect
        .poll(() => store.getState().snapshot?.session_id)
        .toBe(initial.session_id)
      const session = initial.session_id
      const id = `frontend-smoke-${crypto.randomUUID()}`
      const clockIn = createCommand(session, {
        kind: 'clockIn',
        bartenderId: 'a',
      })
      const started = await api.send(clockIn)
      expect(started.revision).toBeGreaterThan(initial.revision)
      await expect
        .poll(() =>
          observed.some((state) =>
            state.bartenders.some(
              ({ id, clocked_in }) => id === 'a' && clocked_in,
            ),
          ),
        )
        .toBe(true)
      const repeated = await api.send(clockIn)
      expect(repeated.revision).toBe(started.revision)
      await expect(
        store.execute(
          {
            kind: 'submitTicket',
            body: {
              id,
              server_id: 'smoke-server',
              drinks: [{ definition_id: 'margarita', modifiers: ['no salt'] }],
            },
          },
          session,
        ),
      ).resolves.toMatchObject({ status: 'confirmed' })
      await expect
        .poll(
          () => selectCurrentInstruction(store.getState().snapshot, 'a')?.id,
        )
        .toBeTruthy()
      const instruction = await api.read(
        '/api/v1/bartenders/{bartender_id}/instruction',
        { bartender_id: 'a' },
      )
      expect(instruction.drinks[0].modifiers).toEqual(['no salt'])
      expect(instruction.instruction).not.toBeNull()
      if (!instruction.instruction)
        throw new Error('Expected a committed instruction')
      await expect(
        store.execute(
          {
            kind: 'done',
            bartenderId: 'a',
            instructionId: instruction.instruction.id,
          },
          session,
        ),
      ).resolves.toMatchObject({ status: 'confirmed' })
      await expect
        .poll(() =>
          observed.some((state) =>
            state.ready_for_pickup_ticket_ids.includes(id),
          ),
        )
        .toBe(true)
      expect(await api.read('/api/v1/pickup', {})).toEqual([
        expect.objectContaining({ id, state: 'READY' }),
      ])
      await expect(
        store.execute({ kind: 'collect', ticketId: id }, session),
      ).resolves.toMatchObject({ status: 'confirmed' })
      await expect
        .poll(() =>
          observed.some(
            (state) =>
              state.tickets.some(
                (ticket) => ticket.id === id && ticket.collected,
              ) && state.zones.every((zone) => zone.ticket_id !== id),
          ),
        )
        .toBe(true)
      await expect(
        store.execute({ kind: 'clockOut', bartenderId: 'a' }, session),
      ).resolves.toMatchObject({ status: 'confirmed' })
      await expect(api.read('/api/v1/metrics', {})).resolves.toMatchObject({
        tickets_collected: 1,
      })
      await expect(
        api.read('/api/v1/optimizer/diagnostics', {}),
      ).resolves.toMatchObject({ session_id: session })
      await expect(api.read('/api/v1/config', {})).resolves.toMatchObject({
        mode: 'unauthenticated_local_demo',
      })
      await expect(api.read('/api/v1/catalog', {})).resolves.toContainEqual(
        expect.objectContaining({ id: 'margarita' }),
      )
      await expect(api.read('/api/v1/equipment', {})).resolves.toMatchObject({
        occupied_job_ids: [],
      })
    } finally {
      unsubscribe()
      store.stop()
    }
  },
  15_000,
)
