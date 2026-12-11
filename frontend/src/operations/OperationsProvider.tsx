import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { createApiClient } from '../api/client'
import type { ApiClient } from '../api/client'
import { OperationsContext } from './context'
import { createOperationalStore } from './store'

export function OperationsProvider({
  children,
  api,
  openSocket,
}: {
  children: ReactNode
  api?: ApiClient
  openSocket?: (url: string) => WebSocket
}) {
  const [context] = useState(() => {
    const client = api ?? createApiClient()
    return { api: client, store: createOperationalStore(client, openSocket) }
  })
  useEffect(() => {
    context.store.start()
    return context.store.stop
  }, [context])

  return (
    <OperationsContext.Provider value={context}>
      {children}
    </OperationsContext.Provider>
  )
}
