import type { ApiError } from '../api/client'
import { useCommands, useConnection } from '../operations/hooks'
import { Button, StatusLabel } from './primitives'

export function ConnectionStatus() {
  const { status } = useConnection()
  const labels = {
    connecting: 'Connecting',
    synchronizing: 'Synchronizing',
    synchronized: 'Live',
    reconnecting: 'Reconnecting',
  }
  return (
    <span role="status">
      <StatusLabel tone={status === 'synchronized' ? 'positive' : 'warning'}>
        {labels[status]}
      </StatusLabel>
    </span>
  )
}

export function StaleNotice() {
  const { error, stale, lastSynchronizedAt } = useConnection()
  if (!stale && !error) return null
  return (
    <p className="notice" role="status">
      {stale && 'Showing last known state. Operational controls are paused. '}
      {error}
      {lastSynchronizedAt !== null &&
        ` Last synchronized at ${new Date(lastSynchronizedAt).toLocaleTimeString()}.`}
    </p>
  )
}

export function LoadingState({
  children = 'Waiting for live state.',
}: {
  children?: string
}) {
  return (
    <p className="muted" role="status">
      {children}
    </p>
  )
}

export function CommandError({ error }: { error: ApiError }) {
  return (
    <div className="notice notice--error" role="alert">
      <strong>{error.ambiguous ? 'Command outcome uncertain. ' : ''}</strong>
      {error.message}
      {error.backend && <small>{error.backend.code}</small>}
      {error.backend?.issues?.some(
        (issue) => typeof issue.message === 'string',
      ) && (
        <ul>
          {error.backend.issues.map((issue, index) =>
            typeof issue.message === 'string' ? (
              <li key={index}>{issue.message}</li>
            ) : null,
          )}
        </ul>
      )}
    </div>
  )
}

export function CommandFeedback() {
  const { enabled, pending, error, retry } = useCommands()
  return (
    <>
      {error && <CommandError error={error} />}
      {pending.map(({ identity, status, error: pendingError }) => (
        <div className="command-feedback" key={identity.key}>
          <span role="status">
            <StatusLabel tone="warning">
              {status === 'sending'
                ? 'Command pending'
                : 'Command outcome uncertain'}
            </StatusLabel>
          </span>
          {status === 'uncertain' && (
            <>
              {pendingError && pendingError !== error && (
                <span>{pendingError.message}</span>
              )}
              <Button
                disabled={!enabled}
                onClick={() => void retry(identity.key)}
              >
                Retry original command
              </Button>
            </>
          )}
        </div>
      ))}
    </>
  )
}
