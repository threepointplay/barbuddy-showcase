import { describe, expect, it, vi } from 'vitest'
import { createApiClient } from '../api/client'
import { createCommand } from '../api/commands'
import { isSnapshot, parseSocketMessage } from '../api/contracts'
import { snapshot, withWork } from './fixtures'

describe('REST client', () => {
  it('builds typed reads, encodes identifiers and uses the relative default', async () => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValue(Response.json(withWork().tickets[0]))
    const api = createApiClient({ fetcher })
    const abort = new AbortController()
    await expect(
      api.read(
        '/api/v1/tickets/{ticket_id}',
        { ticket_id: 'order:42' },
        abort.signal,
      ),
    ).resolves.toEqual(withWork().tickets[0])
    expect(fetcher).toHaveBeenCalledWith(
      '/api/v1/tickets/order%3A42',
      expect.objectContaining({
        method: 'GET',
        cache: 'no-store',
        signal: expect.any(AbortSignal),
      }),
    )
    expect(
      new Headers(fetcher.mock.calls[0][1]?.headers).get('X-BarBuddy-Session'),
    ).toBeNull()
    expect(() =>
      api.read('/api/v1/tickets/{ticket_id}', { ticket_id: '..' }),
    ).toThrow('Invalid ticket_id')
    expect(() =>
      createApiClient({ origin: 'http://192.168.1.2:8000' }),
    ).toThrow('loopback')
    expect(
      createApiClient({ origin: 'http://127.0.0.1:8123' }).socketUrl(),
    ).toBe('ws://127.0.0.1:8123/api/v1/ws')
  })

  it('preserves session, target, payload and idempotency key on retry', async () => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError('disconnect'))
      .mockResolvedValueOnce(Response.json(snapshot(1)))
    const api = createApiClient({ fetcher })
    const body = {
      id: 'order',
      drinks: [{ definition_id: 'margarita', quantity: 2 }],
    }
    const identity = createCommand('session-a', { kind: 'submitTicket', body })
    body.drinks[0].quantity = 3
    await expect(api.send(identity)).rejects.toMatchObject({
      kind: 'network',
      ambiguous: true,
    })
    await expect(api.send(identity)).resolves.toEqual(snapshot(1))
    for (const [url, request] of fetcher.mock.calls) {
      expect(url).toBe('/api/v1/tickets')
      const headers = new Headers(request?.headers)
      expect(headers.get('X-BarBuddy-Session')).toBe('session-a')
      expect(headers.get('Idempotency-Key')).toBe(identity.key)
      expect(headers.get('Content-Type')).toBe('application/json')
      expect(request?.body).toBe(
        '{"id":"order","drinks":[{"definition_id":"margarita","quantity":2}]}',
      )
    }
    expect(
      createCommand('session-a', { kind: 'submitTicket', body }).key,
    ).not.toBe(identity.key)
  })

  it('preserves structured rejections and identifies malformed and unavailable outcomes', async () => {
    const error = {
      code: 'invalid_request',
      message: 'Request validation failed',
      issues: [{ message: 'Invalid input' }],
    }
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ error }, { status: 422 }))
      .mockResolvedValueOnce(new Response('<html>', { status: 503 }))
      .mockResolvedValueOnce(
        Response.json({ session_id: 'session-a', revision: 99 }),
      )
      .mockResolvedValueOnce(new Response('<html>', { status: 404 }))
    const api = createApiClient({ fetcher })
    const command = createCommand('session-a', {
      kind: 'done',
      bartenderId: 'a',
      instructionId: 'work-1',
    })
    await expect(api.send(command)).rejects.toMatchObject({
      kind: 'http',
      status: 422,
      backend: error,
      ambiguous: false,
    })
    expect(fetcher.mock.calls[0][0]).toBe(
      '/api/v1/bartenders/a/instructions/work-1/done',
    )
    await expect(api.send(command)).rejects.toMatchObject({
      kind: 'unavailable',
      status: 503,
      ambiguous: true,
    })
    await expect(api.send(command)).rejects.toMatchObject({
      kind: 'malformed',
      ambiguous: true,
    })
    await expect(api.read('/api/v1/health', {})).rejects.toMatchObject({
      kind: 'http',
      status: 404,
      ambiguous: false,
    })
  })

  it('distinguishes cancellation before sending from cancellation after dispatch', async () => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockImplementation(
        (_url, { signal } = {}) =>
          new Promise((_resolve, reject) =>
            signal?.addEventListener('abort', () => reject(signal.reason)),
          ),
      )
    const api = createApiClient({ fetcher })
    const command = createCommand('session-a', {
      kind: 'clockIn',
      bartenderId: 'a',
    })
    await expect(api.send(command, AbortSignal.abort())).rejects.toMatchObject({
      kind: 'cancelled',
      ambiguous: false,
    })
    expect(fetcher).not.toHaveBeenCalled()
    const abort = new AbortController()
    const pending = api.send(command, abort.signal)
    abort.abort()
    await expect(pending).rejects.toMatchObject({
      kind: 'cancelled',
      ambiguous: true,
    })
  })
})

describe('snapshot contract', () => {
  it('validates nested operational states, timestamps, and safe revisions', () => {
    expect(isSnapshot(withWork())).toBe(true)
    expect(isSnapshot({ ...snapshot(), revision: -1 })).toBe(false)
    expect(
      isSnapshot({ ...snapshot(), revision: Number.MAX_SAFE_INTEGER + 1 }),
    ).toBe(false)
    expect(isSnapshot({ ...snapshot(), session_id: '' })).toBe(false)
    expect(isSnapshot({ ...snapshot(), published_at: 'yesterday' })).toBe(false)
    expect(
      isSnapshot({
        ...withWork(),
        bartenders: [{ id: 'a', clocked_in: true }],
      }),
    ).toBe(false)
    expect(
      isSnapshot({
        ...withWork(),
        zones: [{ ...withWork().zones[0], state: 'FORECAST_READY' }],
      }),
    ).toBe(false)
    expect(parseSocketMessage('{"type":"heartbeat"}')).toBeNull()
    expect(parseSocketMessage('{')).toBeNull()
    expect(parseSocketMessage(new Blob())).toBeNull()
  })
})
