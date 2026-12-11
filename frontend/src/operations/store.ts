import { ApiError } from '../api/client'
import type { ApiClient } from '../api/client'
import { createCommand } from '../api/commands'
import type { Command, CommandIdentity } from '../api/commands'
import type { Snapshot } from '../api/contracts'
import { createSnapshotSocket } from '../api/socket'
import { selectCurrentInstruction } from './selectors'
import { canCommand, initialState, reduceOperations } from './state'

export type CommandResult =
  | { status: 'confirmed'; key: string }
  | { status: 'rejected' | 'uncertain'; key: string; error: ApiError }
  | { status: 'blocked'; reason: string }
  | { status: 'obsolete' }

export function createOperationalStore(
  api: ApiClient,
  openSocket?: (url: string) => WebSocket,
) {
  let state = initialState
  let lifetime: AbortController | undefined
  const listeners = new Set<() => void>()

  function dispatch(event: Parameters<typeof reduceOperations>[1]) {
    const next = reduceOperations(state, event)
    if (state === next) return false
    state = next
    listeners.forEach((listener) => listener())
    return true
  }

  const socket = createSnapshotSocket(
    api.socketUrl,
    {
      connecting: (generation) => dispatch({ type: 'connecting', generation }),
      opened: (generation) => dispatch({ type: 'opened', generation }),
      lost: (generation, reason) =>
        dispatch({ type: 'lost', generation, reason }),
      snapshot: (generation, snapshot) =>
        dispatch({
          type: 'socketSnapshot',
          generation,
          snapshot,
          receivedAt: Date.now(),
        }),
    },
    openSocket,
  )

  function matchesSession(sessionId: string) {
    return lifetime !== undefined && state.snapshot?.session_id === sessionId
  }

  function ingestResponse(
    snapshot: Snapshot,
    generation: number,
    sessionId: string,
  ) {
    if (
      state.generation !== generation ||
      !matchesSession(sessionId) ||
      !canCommand(state)
    )
      return
    if (snapshot.session_id !== sessionId) {
      if (!state.retiredSessions.includes(snapshot.session_id)) {
        socket.reconnect('Synchronizing the current backend session.')
      }
      return
    }
    dispatch({
      type: 'restSnapshot',
      snapshot,
      generation,
      sessionId,
      receivedAt: Date.now(),
    })
  }

  async function send(
    identity: CommandIdentity,
    active: AbortController,
  ): Promise<CommandResult> {
    const generation = state.generation

    dispatch({ type: 'sending', identity })

    const isCurrent = () =>
      lifetime === active && matchesSession(identity.sessionId)

    try {
      const snapshot = await api.send(identity, active.signal)
      if (!isCurrent()) return { status: 'obsolete' }
      ingestResponse(snapshot, generation, identity.sessionId)
      dispatch({ type: 'settled', identity })
      return { status: 'confirmed', key: identity.key }
    } catch (cause) {
      if (!isCurrent()) return { status: 'obsolete' }

      const error =
        cause instanceof ApiError
          ? cause
          : new ApiError('Unable to confirm the command outcome.', {
              kind: 'network',
              ambiguous: true,
              cause,
            })

      // A retry or stale-session response needs a fresh authoritative snapshot.
      if (error.ambiguous || error.backend?.code === 'stale_session') {
        // Obtain a snapshot from a connection started after the failed attempt.
        socket.reconnect(
          error.ambiguous
            ? 'Command outcome uncertain. Synchronizing live state.'
            : 'The backend session changed. Synchronizing live state.',
        )
      }
      dispatch({ type: 'settled', identity, error })
      return {
        status: error.ambiguous ? 'uncertain' : 'rejected',
        key: identity.key,
        error,
      }
    }
  }

  return {
    getState: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    start() {
      if (lifetime) return
      lifetime = new AbortController()
      socket.start()
    },
    stop() {
      lifetime?.abort()
      lifetime = undefined
      socket.stop()
      dispatch({ type: 'stopped' })
    },
    async refresh() {
      const active = lifetime
      const snapshot = state.snapshot
      const generation = state.generation
      if (!active || !snapshot || !canCommand(state)) return
      const incoming = await api.read('/api/v1/state', {}, active.signal)
      if (lifetime === active)
        ingestResponse(incoming, generation, snapshot.session_id)
    },
    async execute(
      command: Command,
      displayedSessionId: string,
    ): Promise<CommandResult> {
      if (
        !lifetime ||
        !canCommand(state) ||
        !matchesSession(displayedSessionId)
      ) {
        return {
          status: 'blocked',
          reason:
            'Wait for live synchronization and review the current session.',
        }
      }
      if (
        (command.kind === 'done' || command.kind === 'skip') &&
        selectCurrentInstruction(state.snapshot, command.bartenderId)?.id !==
          command.instructionId
      ) {
        return {
          status: 'blocked',
          reason: 'The displayed instruction is no longer active.',
        }
      }
      let identity: CommandIdentity
      try {
        identity = createCommand(displayedSessionId, command)
      } catch (error) {
        return {
          status: 'blocked',
          reason: error instanceof Error ? error.message : 'Invalid command.',
        }
      }
      const conflict = state.pending.some(
        ({ identity: pending }) =>
          identity.resources.includes('*') ||
          pending.resources.includes('*') ||
          identity.resources.some((resource) =>
            pending.resources.includes(resource),
          ),
      )
      if (conflict)
        return {
          status: 'blocked',
          reason: 'A conflicting command is awaiting confirmation.',
        }
      return send(identity, lifetime)
    },
    async retry(key: string): Promise<CommandResult> {
      const pending = state.pending.find((entry) => entry.identity.key === key)
      if (
        !lifetime ||
        !pending ||
        pending.status !== 'uncertain' ||
        !canCommand(state) ||
        !matchesSession(pending.identity.sessionId)
      ) {
        return {
          status: 'blocked',
          reason:
            'This command cannot be retried in the current synchronized session.',
        }
      }
      return send(pending.identity, lifetime)
    },
  }
}

export type OperationalStore = ReturnType<typeof createOperationalStore>
