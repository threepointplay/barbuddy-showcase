import { useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import type { ApiClient } from '../api/client'
import { useOperationalState, useOperationsContext } from './context'
import {
  selectCurrentInstruction,
  selectPickupTickets,
  selectTicket,
} from './selectors'
import { canCommand } from './state'

export const useSnapshot = () => useOperationalState().snapshot
export const useCurrentInstruction = (bartenderId: string) =>
  selectCurrentInstruction(useSnapshot(), bartenderId)
export const useTicket = (ticketId: string) =>
  selectTicket(useSnapshot(), ticketId)
export const useTickets = () => useSnapshot()?.tickets ?? []
export const useReadyForPickup = () => selectPickupTickets(useSnapshot())
export const useZones = () => useSnapshot()?.zones ?? []
export const useEquipment = () => useSnapshot()?.equipment ?? null

export function useConnection() {
  const { connection, snapshot, lastSynchronizedAt, syncError } =
    useOperationalState()
  return {
    status: connection,
    stale: Boolean(snapshot && connection !== 'synchronized'),
    lastSynchronizedAt,
    error: syncError,
  }
}

export function useCommands() {
  const state = useOperationalState()
  const { store } = useOperationsContext()
  return {
    execute: store.execute,
    retry: store.retry,
    enabled: canCommand(state),
    sessionId: state.snapshot?.session_id,
    pending: state.pending,
    blocked: (...resources: string[]) =>
      !canCommand(state) ||
      state.pending.some(
        ({ identity }) =>
          identity.resources.includes('*') ||
          (resources.includes('*') && identity.resources.length > 0) ||
          resources.some((resource) => identity.resources.includes(resource)),
      ),
    error: state.commandError,
  }
}

function useReport<T extends { session_id: string; revision: number }>(
  load: (api: ApiClient, signal: AbortSignal) => Promise<T>,
  pollMs?: number,
) {
  const { api, store } = useOperationsContext()
  const { snapshot, connection, generation } = useOperationalState()
  const session = snapshot?.session_id
  const revision = snapshot?.revision
  const [report, setReport] = useState<{
    generation: number
    session: string
    revision: number
    data?: T
    error?: ApiError
  }>()

  useEffect(() => {
    if (
      connection !== 'synchronized' ||
      session === undefined ||
      revision === undefined
    )
      return
    const abort = new AbortController()
    const scope = { generation, session, revision }
    const isCurrent = () => {
      const current = store.getState()
      return (
        !abort.signal.aborted &&
        current.connection === 'synchronized' &&
        current.generation === generation &&
        current.snapshot?.session_id === session &&
        current.snapshot.revision === revision
      )
    }
    let timer: number | undefined
    const refresh = () =>
      void load(api, abort.signal)
        .then((data) => {
          if (!isCurrent()) return
          if (data.session_id !== session || data.revision < revision) {
            setReport({
              ...scope,
              error: new ApiError('Report is out of date.', {
                kind: 'malformed',
              }),
            })
            return
          }
          setReport({ ...scope, data })
        })
        .catch((cause: unknown) => {
          if (isCurrent())
            setReport({
              ...scope,
              error:
                cause instanceof ApiError
                  ? cause
                  : new ApiError('Unable to load the report.', {
                      kind: 'network',
                      cause,
                    }),
            })
        })
        .finally(() => {
          if (pollMs && isCurrent()) timer = window.setTimeout(refresh, pollMs)
        })
    refresh()
    return () => {
      abort.abort()
      window.clearTimeout(timer)
    }
  }, [api, connection, generation, load, pollMs, revision, session, store])

  const current =
    connection === 'synchronized' &&
    report?.generation === generation &&
    report.session === session &&
    report.revision === revision
      ? report
      : undefined
  return {
    data: current?.data,
    error: current?.error,
    loading: connection === 'synchronized' && !current,
  }
}

const loadMetrics = (api: ApiClient, signal: AbortSignal) =>
  api.read('/api/v1/metrics', {}, signal)
const loadDiagnostics = (api: ApiClient, signal: AbortSignal) =>
  api.read('/api/v1/optimizer/diagnostics', {}, signal)
export const useMetrics = (pollMs?: number) => useReport(loadMetrics, pollMs)
export const useDiagnostics = () => useReport(loadDiagnostics, 5000)

const loadCatalog = (api: ApiClient, signal: AbortSignal) =>
  api.read('/api/v1/catalog', {}, signal)
const loadConfiguration = (api: ApiClient, signal: AbortSignal) =>
  api.read('/api/v1/config', {}, signal)

function useConfigured<T>(
  load: (api: ApiClient, signal: AbortSignal) => Promise<T>,
) {
  const { api } = useOperationsContext()
  const { snapshot, generation, connection } = useOperationalState()
  const session = snapshot?.session_id
  const [report, setReport] = useState<{
    session: string
    generation: number
    data?: T
    error?: string
  }>()
  useEffect(() => {
    if (!session || connection !== 'synchronized') return
    const controller = new AbortController()
    const scope = { session, generation }
    void load(api, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setReport({ ...scope, data })
      },
      (error: unknown) => {
        if (!controller.signal.aborted)
          setReport({
            ...scope,
            error:
              error instanceof Error
                ? error.message
                : 'Configuration unavailable.',
          })
      },
    )
    return () => controller.abort()
  }, [api, connection, generation, load, session])
  return report?.session === session && report?.generation === generation
    ? report
    : undefined
}

export const useCatalog = () => useConfigured(loadCatalog)
export const useConfiguration = () => useConfigured(loadConfiguration)
