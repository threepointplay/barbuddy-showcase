// BarBuddy v1.0.0-mvp excerpt. Imports and store, context, and client implementations are omitted.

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
