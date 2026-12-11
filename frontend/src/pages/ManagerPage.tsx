import { useEffect, useState } from 'react'
import type { Snapshot } from '../api/contracts'
import { Metric, Table } from '../components/Analysis'
import { LoadingState } from '../components/OperationalFeedback'
import { OptimizerImpact } from '../components/OptimizerImpact'
import { StagingCounter } from '../components/StagingCounter'
import { TicketIntake } from '../components/TicketIntake'
import { Button, Panel, StatusLabel } from '../components/primitives'
import {
  useCommands,
  useConfiguration,
  useConnection,
  useMetrics,
  useSnapshot,
} from '../operations/hooks'
import { duration, elapsedSeconds } from '../operations/measurements'
import {
  instructionAction,
  instructionDrinks,
  selectCurrentInstruction,
} from '../operations/selectors'
import { ReconcileStarts } from './BartenderPage'

type Ticket = Snapshot['tickets'][number]

function TicketTable({
  tickets,
  now,
  name,
}: {
  tickets: Ticket[]
  now: number
  name: string
}) {
  return (
    <Table
      name={name}
      headings={[
        'Ticket',
        'Assigned server',
        'Age',
        'Confirmed drinks',
        'Status',
      ]}
    >
      {tickets.map((ticket) => (
        <tr key={ticket.id}>
          <th scope="row">
            #{ticket.display_number}
            {ticket.pos_reference && (
              <small className="muted secondary-line">
                {ticket.pos_reference}
              </small>
            )}
          </th>
          <td>{ticket.server_name ?? 'Unassigned'}</td>
          <td>
            {duration(
              elapsedSeconds(ticket.arrived_at, ticket.collected_at ?? now),
            )}
          </td>
          <td>
            <div className="progress-cell">
              <progress
                aria-label={`Confirmed drinks for ticket ${ticket.display_number}`}
                value={ticket.completed_drinks}
                max={ticket.drinks.length}
              />
              {ticket.completed_drinks} / {ticket.drinks.length}
            </div>
          </td>
          <td>
            <StatusLabel
              tone={
                ticket.collected
                  ? 'neutral'
                  : ticket.state === 'READY'
                    ? 'positive'
                    : 'warning'
              }
            >
              {ticket.collected
                ? 'Collected'
                : ticket.state === 'READY'
                  ? 'READY'
                  : ticket.state === 'STARTED'
                    ? 'In preparation'
                    : 'Waiting'}
            </StatusLabel>
          </td>
        </tr>
      ))}
    </Table>
  )
}

function Staff({ snapshot }: { snapshot: Snapshot }) {
  const commands = useCommands()
  return (
    <Panel title="Bartenders">
      {!snapshot.bartenders.length && (
        <p className="muted">No bartender stations configured.</p>
      )}
      <ul className="station-list">
        {snapshot.bartenders.map((person) => {
          const work = selectCurrentInstruction(snapshot, person.id)
          return (
            <li key={person.id}>
              <div>
                <strong>{person.display_name ?? person.id}</strong>
                <span className="muted secondary-line">
                  {work
                    ? `${instructionAction(work)} · ${instructionDrinks(
                        snapshot,
                        work,
                      )
                        .map(
                          (group) =>
                            `${group.quantity} × ${group.name}${group.modifiers.length ? ` (${group.modifiers.join(', ')})` : ''}`,
                        )
                        .join(' · ')}`
                    : person.clocked_in
                      ? 'Available'
                      : 'Clocked out'}
                </span>
              </div>
              <Button
                className="button--secondary"
                disabled={
                  Boolean(work) || commands.blocked(`bartender:${person.id}`)
                }
                aria-label={`Clock ${person.clocked_in ? 'out' : 'in'} ${person.display_name ?? person.id}`}
                onClick={() =>
                  void commands.execute(
                    {
                      kind: person.clocked_in ? 'clockOut' : 'clockIn',
                      bartenderId: person.id,
                    },
                    snapshot.session_id,
                  )
                }
              >
                {person.clocked_in ? 'Clock out' : 'Clock in'}
              </Button>
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}

function Equipment({ snapshot }: { snapshot: Snapshot }) {
  const {
    units,
    jobs,
    occupied_job_ids,
    uncertain_job_ids,
    free_slots_by_equipment_id,
  } = snapshot.equipment
  return (
    <Panel title="Equipment">
      {!units.length && (
        <p className="muted">No shared equipment configured.</p>
      )}
      <ul className="station-list">
        {units.map((unit) => (
          <li key={unit.id}>
            <div>
              <strong className="equipment-name">{unit.id}</strong>
              {jobs
                .filter(
                  (job) =>
                    job.equipment_id === unit.id &&
                    occupied_job_ids.includes(job.id),
                )
                .map((job) => {
                  const retrieving = snapshot.instructions.some(
                    (i) =>
                      i.state === 'STARTED' &&
                      i.kind === 'RETRIEVE_AND_STAGE' &&
                      i.equipment_job_id === job.id,
                  )
                  const status = uncertain_job_ids.includes(job.id)
                    ? 'Clearance required'
                    : retrieving
                      ? 'Retrieval in progress'
                      : job.state === 'DONE'
                        ? 'Eligible for retrieval (estimated)'
                        : job.state === 'STARTED'
                          ? 'Processing'
                          : 'Start assigned'
                  return (
                    <div className="muted" key={job.id}>
                      {status}
                      {job.state === 'STARTED' &&
                        job.estimated_finish_at &&
                        ` · Estimated milestone ${new Date(job.estimated_finish_at).toLocaleTimeString()}`}
                    </div>
                  )
                })}
            </div>
            <StatusLabel
              tone={
                free_slots_by_equipment_id[unit.id] ? 'positive' : 'warning'
              }
            >
              {free_slots_by_equipment_id[unit.id]} / {unit.capacity} slots
              available
            </StatusLabel>
          </li>
        ))}
      </ul>
      <ReconcileStarts />
    </Panel>
  )
}

function DemoSettings({ snapshot }: { snapshot: Snapshot }) {
  const config = useConfiguration()
  const commands = useCommands()
  const [confirm, setConfirm] = useState(false)
  const inUse =
    snapshot.equipment.occupied_job_ids.length > 0 ||
    snapshot.bartenders.some((b) => b.active_instruction_id) ||
    snapshot.zones.some((zone) => zone.state !== 'AVAILABLE')
  const blocked = inUse || commands.blocked('*')
  return (
    <details className="panel settings">
      <summary>Demo configuration</summary>
      {config?.error && <p role="alert">{config.error}</p>}
      {!config && <p className="muted">Configuration unavailable.</p>}
      {config?.data && (
        <>
          <dl className="details">
            <div>
              <dt>Staging</dt>
              <dd>
                {snapshot.zones.length} zones ·{' '}
                {snapshot.zones.reduce((sum, zone) => sum + zone.capacity, 0)}{' '}
                drink positions
              </dd>
            </div>
            <div>
              <dt>Estimated pickup delay for planning</dt>
              <dd>{duration(config.data.estimated_pickup_seconds)}</dd>
            </div>
            <div>
              <dt>Objective weights</dt>
              <dd>
                Wait {config.data.objective.time_weight} · Quality{' '}
                {config.data.objective.quality_weight}
              </dd>
            </div>
          </dl>
          {config.data.demo_reset_enabled && (
            <div className="actions">
              {confirm ? (
                <>
                  <Button
                    disabled={blocked}
                    onClick={() => {
                      setConfirm(false)
                      void commands.execute(
                        { kind: 'reset' },
                        snapshot.session_id,
                      )
                    }}
                  >
                    Clear demo session
                  </Button>
                  <Button
                    className="button--secondary"
                    onClick={() => setConfirm(false)}
                  >
                    Cancel
                  </Button>
                </>
              ) : (
                <Button
                  className="button--secondary"
                  disabled={blocked}
                  onClick={() => setConfirm(true)}
                >
                  Reset demo
                </Button>
              )}
              {inUse && (
                <p className="muted">
                  Complete active work and clear reserved equipment and zones to
                  reset.
                </p>
              )}
              {confirm && <p>Clear ticket history and session metrics?</p>}
            </div>
          )}
        </>
      )}
    </details>
  )
}

export default function ManagerPage() {
  const snapshot = useSnapshot()
  const { stale } = useConnection()
  const { data: metrics, loading, error } = useMetrics()
  const [now, setNow] = useState(Date.now)
  const [intake, setIntake] = useState(false)
  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(interval)
  }, [])
  const active =
    snapshot?.tickets
      .filter((ticket) => !ticket.collected)
      .sort((a, b) => Date.parse(a.arrived_at) - Date.parse(b.arrived_at)) ?? []
  const backlog = active.filter((ticket) => ticket.state !== 'READY')
  const collected =
    snapshot?.tickets
      .filter((ticket) => ticket.collected)
      .sort(
        (a, b) =>
          Date.parse(b.collected_at ?? b.arrived_at) -
          Date.parse(a.collected_at ?? a.arrived_at),
      ) ?? []
  const ageAt = snapshot
    ? stale
      ? Date.parse(snapshot.published_at)
      : Math.max(now, Date.parse(snapshot.published_at))
    : now
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Manager console</p>
          <h1>Live operations</h1>
        </div>
        <Button
          onClick={() => setIntake((open) => !open)}
          disabled={!snapshot || stale}
          aria-expanded={intake}
        >
          {intake ? 'Hide ticket form' : 'Add ticket'}
        </Button>
      </header>
      {snapshot ? (
        <>
          <div className="metric-grid">
            <Metric
              label="Ticket backlog"
              value={backlog.length}
              detail={
                backlog[0]
                  ? `Oldest #${backlog[0].display_number} · ${duration(elapsedSeconds(backlog[0].arrived_at, ageAt))}`
                  : 'All tickets up to date'
              }
            />
            <Metric
              label="Outstanding drinks"
              value={backlog.reduce(
                (count, t) => count + t.drinks.length - t.completed_drinks,
                0,
              )}
            />
            <Metric
              label="Ready for pickup"
              value={snapshot.ready_for_pickup_ticket_ids.length}
            />
            <Metric
              label="Mean ticket wait"
              value={duration(metrics?.ready_wait_seconds?.mean)}
              detail={
                loading
                  ? 'Updating'
                  : error
                    ? 'Metrics unavailable'
                    : metrics?.ready_wait_seconds
                      ? 'Confirmed arrival to READY'
                      : 'No confirmed waits available'
              }
            />
          </div>
          {intake && (
            <TicketIntake snapshot={snapshot} close={() => setIntake(false)} />
          )}
          <Panel title="Ticket queue">
            {active.length ? (
              <TicketTable name="Active tickets" tickets={active} now={ageAt} />
            ) : (
              <p className="muted">
                No tickets in preparation or awaiting pickup.
              </p>
            )}
            {collected.length > 0 && (
              <details>
                <summary>Collected tickets ({collected.length})</summary>
                <TicketTable
                  name="Collected tickets"
                  tickets={collected}
                  now={ageAt}
                />
              </details>
            )}
          </Panel>
          <div className="panel-grid">
            <Staff snapshot={snapshot} />
            <Equipment snapshot={snapshot} />
          </div>
          <Panel title="Staging counter">
            <StagingCounter snapshot={snapshot} />
          </Panel>
          <OptimizerImpact />
          <DemoSettings snapshot={snapshot} />
        </>
      ) : (
        <LoadingState />
      )}
    </>
  )
}
