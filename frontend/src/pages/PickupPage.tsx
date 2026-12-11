import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ConnectionStatus,
  LoadingState,
} from '../components/OperationalFeedback'
import { StagingCounter } from '../components/StagingCounter'
import { Button } from '../components/primitives'
import { useOperationsContext } from '../operations/context'
import { useCommands, useSnapshot } from '../operations/hooks'
import type { Snapshot } from '../api/contracts'
import { zoneLabel } from '../operations/selectors'

const configuredWindow = Number(import.meta.env.VITE_BARBUDDY_PICKUP_WINDOW_MS)
const pickupWindow =
  Number.isFinite(configuredWindow) && configuredWindow > 0
    ? configuredWindow
    : 1200

interface Selection {
  zoneId: string
  ticketId: string
  sessionId: string
  serverId: string | null
  generation: number
}

function sameSelection(a: Selection, b: Selection) {
  return (
    a.zoneId === b.zoneId &&
    a.ticketId === b.ticketId &&
    a.sessionId === b.sessionId &&
    a.serverId === b.serverId &&
    a.generation === b.generation
  )
}

function readySelection(
  snapshot: Snapshot,
  zoneId: string,
  generation: number,
): Selection | undefined {
  const zone = snapshot.zones.find(({ id }) => id === zoneId)
  if (
    zone?.state !== 'READY' ||
    !zone.ticket_id ||
    !snapshot.ready_for_pickup_ticket_ids.includes(zone.ticket_id)
  )
    return
  const ticket = snapshot.tickets.find(({ id }) => id === zone.ticket_id)
  if (!ticket || ticket.collected) return
  return {
    zoneId,
    ticketId: ticket.id,
    sessionId: snapshot.session_id,
    serverId: ticket.server_id,
    generation,
  }
}

function usePickupGesture() {
  const { store } = useOperationsContext()
  const [armedZone, setArmedZone] = useState<string>()
  const armed = useRef<{
    selection: Selection
    until: number
    timeout: number
  }>(undefined)

  function clear() {
    window.clearTimeout(armed.current?.timeout)
    armed.current = undefined
    setArmedZone(undefined)
  }

  useEffect(() => {
    const unsubscribe = store.subscribe(() => {
      if (!armed.current) return
      const { snapshot, connection, generation, pending } = store.getState()
      const { selection } = armed.current
      const current =
        snapshot &&
        connection === 'synchronized' &&
        readySelection(snapshot, selection.zoneId, generation)
      if (
        !current ||
        !sameSelection(selection, current) ||
        pending.some(
          ({ identity }) =>
            identity.resources.includes('*') ||
            identity.resources.includes(`ticket:${selection.ticketId}`) ||
            identity.resources.includes(`zone:${selection.zoneId}`),
        )
      )
        clear()
    })
    return () => {
      unsubscribe()
      window.clearTimeout(armed.current?.timeout)
      armed.current = undefined
    }
  }, [store])

  function tap(displayed: Snapshot, zoneId: string) {
    const { snapshot, connection, generation } = store.getState()
    const next = readySelection(displayed, zoneId, generation)
    const current =
      snapshot &&
      connection === 'synchronized' &&
      readySelection(snapshot, zoneId, generation)
    if (!next || !current || !sameSelection(next, current)) {
      clear()
      return
    }
    const now = performance.now()
    const collect =
      armed.current &&
      now < armed.current.until &&
      sameSelection(armed.current.selection, next)
    clear()
    if (collect) {
      void store.execute(
        { kind: 'collect', ticketId: next.ticketId },
        next.sessionId,
      )
      return
    }
    armed.current = {
      selection: next,
      until: now + pickupWindow,
      timeout: window.setTimeout(clear, pickupWindow),
    }
    setArmedZone(zoneId)
  }

  return { armedZone, tap, clear }
}

function TransferRow({
  snapshot,
  ticket,
}: {
  snapshot: Snapshot
  ticket: Snapshot['tickets'][number]
}) {
  const [recipient, setRecipient] = useState('')
  const commands = useCommands()
  const [accept, setAccept] = useState('')
  const pending = ticket.pending_server_transfer
  const blocked = commands.blocked(`ticket:${ticket.id}`)
  const recipientName =
    pending &&
    (snapshot.servers[pending.receiving_server_id] ??
      pending.receiving_server_id)
  return (
    <li>
      <span>
        <strong>#{ticket.display_number}</strong> · {ticket.server_name}
      </span>
      {pending ? (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            if (accept !== pending.id || blocked) return
            void commands.execute(
              {
                kind: 'acceptTransfer',
                ticketId: ticket.id,
                transferId: pending.id,
                body: { server_id: pending.receiving_server_id },
              },
              snapshot.session_id,
            )
          }}
        >
          <label className="actions">
            <input
              type="checkbox"
              checked={accept === pending.id}
              disabled={blocked}
              onChange={(event) =>
                setAccept(event.target.checked ? pending.id : '')
              }
            />
            I’m {recipientName}
          </label>
          <Button type="submit" disabled={blocked || accept !== pending.id}>
            Accept transfer
          </Button>
        </form>
      ) : (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            if (
              !ticket.server_id ||
              !recipient ||
              recipient === ticket.server_id ||
              blocked
            )
              return
            void commands.execute(
              {
                kind: 'requestTransfer',
                ticketId: ticket.id,
                body: {
                  server_id: ticket.server_id,
                  receiving_server_id: recipient,
                },
              },
              snapshot.session_id,
            )
          }}
        >
          <select
            aria-label={`Receiving server for ticket ${ticket.display_number}`}
            value={recipient === ticket.server_id ? '' : recipient}
            onChange={(event) => setRecipient(event.target.value)}
            disabled={blocked}
          >
            <option value="">Receiving server</option>
            {Object.entries(snapshot.servers)
              .filter(([id]) => id !== ticket.server_id)
              .map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
          </select>
          <Button
            type="submit"
            className="button--secondary"
            disabled={blocked || !recipient || recipient === ticket.server_id}
          >
            Request transfer
          </Button>
        </form>
      )}
    </li>
  )
}

export default function PickupPage() {
  const snapshot = useSnapshot()
  const commands = useCommands()
  const { armedZone, tap, clear } = usePickupGesture()
  const transferable =
    snapshot?.tickets.filter(
      (ticket) => !ticket.collected && ticket.server_id,
    ) ?? []
  return (
    <div className="pickup-screen">
      <header className="pickup-header">
        <h1>Pickup counter</h1>
        <ConnectionStatus />
      </header>
      {snapshot ? (
        <>
          <StagingCounter
            snapshot={snapshot}
            controls={(zone, content) => {
              const pending =
                zone.ticket_id &&
                commands.pending.some(
                  ({ identity }) =>
                    identity.kind === 'collect' &&
                    identity.resources.includes(`ticket:${zone.ticket_id}`),
                )
              const blocked =
                zone.state !== 'READY' ||
                commands.blocked(`ticket:${zone.ticket_id}`, `zone:${zone.id}`)
              return (
                <button
                  type="button"
                  className="zone-face"
                  aria-disabled={blocked}
                  data-armed={zone.id === armedZone}
                  onBlur={() => {
                    if (armedZone === zone.id) clear()
                  }}
                  onKeyDown={(event) => {
                    if (
                      event.repeat &&
                      (event.key === 'Enter' || event.code === 'Space')
                    )
                      event.preventDefault()
                  }}
                  onClick={() => {
                    if (blocked) clear()
                    else tap(snapshot, zone.id)
                  }}
                >
                  {content}
                  <span className="zone-gesture">
                    {pending
                      ? 'Confirming pickup…'
                      : zone.id === armedZone
                        ? 'Tap again to collect'
                        : ''}
                  </span>
                </button>
              )
            }}
          />
          <p className="pickup-hint" role="status">
            {armedZone
              ? `Activate ${zoneLabel(snapshot, armedZone)} again to collect the whole ticket.`
              : 'Tap a READY zone twice, or press Enter twice, to collect the whole ticket.'}
          </p>
          {transferable.length > 0 && (
            <details className="exception-controls">
              <summary>Server transfers</summary>
              <ul className="station-list">
                {transferable.map((ticket) => (
                  <TransferRow
                    key={ticket.id}
                    ticket={ticket}
                    snapshot={snapshot}
                  />
                ))}
              </ul>
            </details>
          )}
        </>
      ) : (
        <LoadingState />
      )}
      <footer className="operation-footer">
        <Link to="/" className="station-home" aria-label="Select a station">
          BarBuddy
        </Link>
        <span className="muted">
          {snapshot
            ? `${snapshot.ready_for_pickup_ticket_ids.length} ready for pickup`
            : ''}
        </span>
      </footer>
    </div>
  )
}
