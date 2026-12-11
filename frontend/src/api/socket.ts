import { parseSocketMessage } from './contracts'
import type { WebSocketMessage } from './contracts'

export interface SocketEvents {
  connecting(generation: number): void
  opened(generation: number): void
  snapshot(generation: number, snapshot: WebSocketMessage): boolean
  lost(generation: number, reason: string): void
}

export function createSnapshotSocket(
  url: () => string,
  events: SocketEvents,
  openSocket: (url: string) => WebSocket = (address) => new WebSocket(address),
) {
  let running = false
  let generation = 0
  let failures = 0
  let socket: WebSocket | undefined
  let retry: ReturnType<typeof setTimeout> | undefined
  let handshake: ReturnType<typeof setTimeout> | undefined

  function clearConnection() {
    clearTimeout(handshake)
    const previous = socket
    socket = undefined
    previous?.close()
  }

  function schedule(delay: number) {
    clearTimeout(retry)
    if (!running) return
    retry = setTimeout(connect, delay)
  }

  function lose(reason: string) {
    clearConnection()
    events.lost(generation, reason)
    schedule(Math.min(500 * 2 ** Math.min(failures++, 5), 10_000))
  }

  function connect() {
    if (!running || socket) return

    // The generation makes late callbacks from an older connection ineffective.
    const attempt = ++generation
    events.connecting(attempt)
    let current: WebSocket
    try {
      current = openSocket(url())
    } catch {
      lose('Unable to open the live connection.')
      return
    }
    socket = current
    const isCurrent = () =>
      running && socket === current && generation === attempt

    handshake = setTimeout(() => {
      if (isCurrent()) lose('Timed out waiting for the live snapshot.')
    }, 5000)
    current.onopen = () => {
      if (isCurrent()) events.opened(attempt)
    }
    current.onmessage = (event: MessageEvent<unknown>) => {
      if (!isCurrent()) return
      const snapshot = parseSocketMessage(event.data)
      if (!snapshot) {
        lose('Received an invalid live snapshot.')
        return
      }
      if (events.snapshot(attempt, snapshot)) {
        clearTimeout(handshake)
        failures = 0
      }
    }
    current.onerror = () => {
      if (isCurrent()) lose('The live connection failed.')
    }
    current.onclose = () => {
      if (isCurrent()) lose('The live connection closed.')
    }
  }

  function reconnect(reason: string) {
    if (!running) return
    clearConnection()
    events.lost(generation, reason)
    schedule(0)
  }

  const online = () =>
    reconnect('Network access resumed. Synchronizing live state.')
  function offline() {
    clearConnection()
    clearTimeout(retry)
    events.lost(generation, 'The browser is offline.')
  }

  return {
    start() {
      if (running) return
      running = true
      failures = 0
      globalThis.addEventListener?.('online', online)
      globalThis.addEventListener?.('offline', offline)
      // React Strict Mode can set up, clean up, and set up again in the same turn.
      schedule(0)
    },
    stop() {
      if (!running) return
      running = false
      clearTimeout(retry)
      clearConnection()
      globalThis.removeEventListener?.('online', online)
      globalThis.removeEventListener?.('offline', offline)
    },
    reconnect,
  }
}
