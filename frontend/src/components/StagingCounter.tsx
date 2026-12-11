import type { ReactNode } from 'react'
import type { Snapshot } from '../api/contracts'
import { orderedZones, zoneLabel } from '../operations/selectors'

export function StagingCounter({
  snapshot,
  controls,
}: {
  snapshot: Snapshot
  controls?: (zone: Snapshot['zones'][number], content: ReactNode) => ReactNode
}) {
  const zones = orderedZones(snapshot)
  const tickets = new Map(snapshot.tickets.map((ticket) => [ticket.id, ticket]))
  if (!zones.length)
    return <p className="muted">No staging zones configured.</p>
  return (
    <ol aria-label="Physical staging zones" className="zone-strip">
      {zones.map((zone) => {
        const ticket = zone.ticket_id ? tickets.get(zone.ticket_id) : undefined
        const status = {
          AVAILABLE: 'AVAILABLE',
          ASSIGNED: 'NOT READY',
          READY: 'READY',
        }[zone.state]
        const content = (
          <>
            <span className="zone-name">{zoneLabel(snapshot, zone.id)}</span>
            <strong className="zone-ticket">
              {ticket ? `#${ticket.display_number}` : '—'}
            </strong>
            <span className="zone-server">
              {ticket
                ? (ticket.server_name ?? 'Unassigned server')
                : 'Open zone'}
            </span>
            {ticket && ticket.zone_ids.length > 1 && (
              <span className="zone-group">
                {ticket.zone_ids
                  .map((id) => zoneLabel(snapshot, id))
                  .join(' + ')}
              </span>
            )}
            <span className="zone-status">{status}</span>
          </>
        )
        return (
          <li
            className="zone"
            data-state={zone.state}
            key={zone.id}
            data-zone={zone.id}
          >
            {controls ? (
              controls(zone, content)
            ) : (
              <div className="zone-face">{content}</div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
