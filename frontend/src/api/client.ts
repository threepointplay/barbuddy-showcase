import { fillPath } from './commands'
import type { CommandIdentity } from './commands'
import { isErrorResponse, isReadResponse, isSnapshot } from './contracts'
import type {
  BackendError,
  ReadParams,
  ReadPath,
  ReadResponse,
} from './contracts'
import { loopbackOrigin } from './origin'

export class ApiError extends Error {
  readonly name = 'ApiError'
  readonly kind: 'http' | 'network' | 'unavailable' | 'malformed' | 'cancelled'
  readonly status?: number
  readonly backend?: BackendError
  readonly ambiguous: boolean

  constructor(
    message: string,
    options: {
      kind: ApiError['kind']
      status?: number
      backend?: BackendError
      ambiguous?: boolean
      cause?: unknown
    },
  ) {
    super(message, { cause: options.cause })
    this.kind = options.kind
    this.status = options.status
    this.backend = options.backend
    this.ambiguous = options.ambiguous ?? false
  }
}

export function createApiClient({
  origin = import.meta.env.VITE_API_ORIGIN ?? '',
  fetcher = globalThis.fetch,
  timeoutMs = 10_000,
} = {}) {
  const base = origin ? loopbackOrigin(origin) : ''

  async function request<T>(
    path: string,
    validate: (value: unknown) => value is T,
    signal?: AbortSignal,
    command?: CommandIdentity,
  ): Promise<T> {
    if (signal?.aborted) {
      throw new ApiError('Request cancelled before sending.', {
        kind: 'cancelled',
      })
    }
    const timeout = AbortSignal.timeout(timeoutMs)
    const requestSignal = signal ? AbortSignal.any([timeout, signal]) : timeout
    const headers = new Headers({ Accept: 'application/json' })
    if (command) {
      headers.set('X-BarBuddy-Session', command.sessionId)
      headers.set('Idempotency-Key', command.key)
      if (command.body !== undefined)
        headers.set('Content-Type', 'application/json')
    }
    const transportError = (cause: unknown) =>
      new ApiError(
        timeout.aborted
          ? 'The BarBuddy API request timed out.'
          : signal?.aborted
            ? 'Request cancelled.'
            : 'Unable to reach the BarBuddy API.',
        {
          kind: timeout.aborted
            ? 'unavailable'
            : signal?.aborted
              ? 'cancelled'
              : 'network',
          ambiguous: Boolean(command),
          cause,
        },
      )
    let response: Response
    try {
      response = await fetcher(base + path, {
        method: command ? 'POST' : 'GET',
        headers,
        body: command?.body,
        signal: requestSignal,
        cache: 'no-store',
        redirect: 'error',
      })
    } catch (cause) {
      throw transportError(cause)
    }

    let raw: string
    try {
      raw = await response.text()
    } catch (cause) {
      throw transportError(cause)
    }
    let data: unknown
    try {
      data = JSON.parse(raw)
    } catch {
      // A proxy or failed upstream may return a non-JSON HTTP error.
    }
    if (!response.ok) {
      const backend = isErrorResponse(data) ? data.error : undefined
      const unavailable = response.status === 408 || response.status >= 500
      throw new ApiError(
        backend?.message ?? `BarBuddy API returned HTTP ${response.status}.`,
        {
          kind: unavailable ? 'unavailable' : 'http',
          status: response.status,
          backend,
          ambiguous: Boolean(command && (unavailable || !backend)),
        },
      )
    }
    if (!validate(data)) {
      throw new ApiError('The BarBuddy API returned an invalid response.', {
        kind: 'malformed',
        status: response.status,
        ambiguous: Boolean(command),
      })
    }
    return data
  }

  return {
    read<P extends ReadPath>(
      path: P,
      params: ReadParams<NoInfer<P>>,
      signal?: AbortSignal,
    ): Promise<ReadResponse<P>> {
      return request(
        fillPath(path, params),
        (data): data is ReadResponse<P> => isReadResponse(path, data),
        signal,
      )
    },
    send(command: CommandIdentity, signal?: AbortSignal) {
      return request(command.path, isSnapshot, signal, command)
    },
    socketUrl(location?: string) {
      const url = new URL(
        '/api/v1/ws',
        base || location || window.location.href,
      )
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      return url.href
    },
  }
}

export type ApiClient = ReturnType<typeof createApiClient>
