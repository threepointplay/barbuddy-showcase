import type { ApiError } from '../api/client'
import type { CommandIdentity } from '../api/commands'
import type { Snapshot } from '../api/contracts'

export interface PendingCommand {
  identity: CommandIdentity
  status: 'sending' | 'uncertain'
  error?: ApiError
}

export interface OperationalState {
  snapshot: Snapshot | null
  connection: 'connecting' | 'synchronizing' | 'synchronized' | 'reconnecting'
  generation: number
  wireRevision: number | null
  retiredSessions: readonly string[]
  lastSynchronizedAt: number | null
  syncError: string | null
  pending: readonly PendingCommand[]
  commandError: ApiError | null
}

export const initialState: OperationalState = {
  snapshot: null,
  connection: 'connecting',
  generation: 0,
  wireRevision: null,
  retiredSessions: [],
  lastSynchronizedAt: null,
  syncError: null,
  pending: [],
  commandError: null,
}

type Event =
  | { type: 'connecting' | 'opened'; generation: number }
  | { type: 'lost'; generation: number; reason: string }
  | {
      type: 'socketSnapshot'
      generation: number
      snapshot: Snapshot
      receivedAt: number
    }
  | {
      type: 'restSnapshot'
      generation: number
      sessionId: string
      snapshot: Snapshot
      receivedAt: number
    }
  | { type: 'sending'; identity: CommandIdentity }
  | { type: 'settled'; identity: CommandIdentity; error?: ApiError }
  | { type: 'stopped' }

export function canCommand(state: OperationalState): boolean {
  return state.connection === 'synchronized' && state.snapshot !== null
}

export function reduceOperations(
  state: OperationalState,
  event: Event,
): OperationalState {
  switch (event.type) {
    case 'connecting':
      if (event.generation <= state.generation) return state
      return {
        ...state,
        generation: event.generation,
        wireRevision: null,
        connection: 'connecting',
      }
    case 'opened':
      if (
        event.generation !== state.generation ||
        state.connection !== 'connecting'
      )
        return state
      return { ...state, connection: 'synchronizing' }
    case 'lost':
      if (event.generation !== state.generation) return state
      return {
        ...state,
        connection: 'reconnecting',
        wireRevision: null,
        syncError: event.reason,
      }
    case 'socketSnapshot': {
      if (
        event.generation !== state.generation ||
        (state.connection !== 'synchronizing' &&
          state.connection !== 'synchronized')
      )
        return state

      const incoming = event.snapshot
      const current = state.snapshot

      const newSession =
        current !== null && current.session_id !== incoming.session_id

      if (state.retiredSessions.includes(incoming.session_id)) return state

      // Revisions are monotonic for one established socket session.
      if (state.wireRevision !== null && incoming.revision < state.wireRevision)
        return state
      // The backend's revision is process-wide on an already established socket.
      if (
        newSession &&
        state.wireRevision !== null &&
        incoming.revision <= current.revision
      )
        return state
      if (!newSession && current && incoming.revision < current.revision)
        return state

      return {
        ...state,
        snapshot:
          !newSession && current?.revision === incoming.revision
            ? current
            : incoming,
        retiredSessions: newSession
          ? [...state.retiredSessions, current.session_id]
          : state.retiredSessions,
        wireRevision: incoming.revision,
        connection: 'synchronized',
        lastSynchronizedAt: event.receivedAt,
        syncError: null,
        pending: newSession ? [] : state.pending,
        commandError: newSession ? null : state.commandError,
      }
    }
    case 'restSnapshot': {
      const current = state.snapshot
      if (
        !current ||
        !canCommand(state) ||
        event.generation !== state.generation ||
        event.sessionId !== current.session_id ||
        event.snapshot.session_id !== current.session_id ||
        event.snapshot.revision < current.revision
      )
        return state
      return {
        ...state,
        snapshot:
          event.snapshot.revision === current.revision
            ? current
            : event.snapshot,
        lastSynchronizedAt: event.receivedAt,
      }
    }
    case 'sending':
      return {
        ...state,
        commandError: null,
        pending: [
          ...state.pending.filter(
            ({ identity }) => identity.key !== event.identity.key,
          ),
          {
            identity: event.identity,
            status: 'sending',
          },
        ],
      }
    case 'settled':
      if (!state.pending.some(({ identity }) => identity === event.identity))
        return state
      return {
        ...state,
        commandError: event.error ?? state.commandError,
        pending: state.pending.flatMap((pending) =>
          pending.identity !== event.identity
            ? [pending]
            : event.error?.ambiguous
              ? [
                  {
                    identity: event.identity,
                    status: 'uncertain',
                    error: event.error,
                  },
                ]
              : [],
        ),
      }
    case 'stopped':
      return {
        ...state,
        connection: 'connecting',
        wireRevision: null,
        pending: [],
        commandError: null,
      }
  }
}
