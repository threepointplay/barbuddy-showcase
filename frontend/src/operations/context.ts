import { createContext, useContext, useSyncExternalStore } from 'react'
import type { ApiClient } from '../api/client'
import type { OperationalStore } from './store'

export const OperationsContext = createContext<{
  store: OperationalStore
  api: ApiClient
} | null>(null)

export function useOperationsContext() {
  const context = useContext(OperationsContext)
  if (!context) throw new Error('OperationsProvider is required.')
  return context
}

export function useOperationalState() {
  const { store } = useOperationsContext()
  return useSyncExternalStore(store.subscribe, store.getState)
}
