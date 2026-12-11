import type { Metrics } from '../api/contracts'
import { Metric, Table } from '../components/Analysis'
import { LoadingState } from '../components/OperationalFeedback'
import { OptimizerImpact } from '../components/OptimizerImpact'
import { Panel } from '../components/primitives'
import { useMetrics } from '../operations/hooks'
import { duration, elapsedSeconds } from '../operations/measurements'

const localTime = (value: string) => new Date(value).toLocaleTimeString()

function WaitSummary({ data }: { data: Metrics }) {
  const rows = [
    {
      name: 'Arrival to READY',
      stats: data.ready_wait_seconds,
      count: data.recorded_ready_waits,
      total: data.tickets_ready,
    },
    {
      name: 'READY to confirmed pickup',
      stats: data.ready_to_pickup_seconds,
      count: data.recorded_pickup_waits,
      total: data.tickets_collected,
    },
  ]
  return (
    <Panel title="Confirmed ticket timing">
      <Table
        name="Confirmed ticket timing"
        headings={['Window', 'Measured tickets', 'Mean', 'p95', 'Maximum']}
      >
        {rows.map(({ name, stats, count, total }) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            <td>
              {count} / {total}
            </td>
            <td>{duration(stats?.mean)}</td>
            <td>{duration(stats?.p95)}</td>
            <td>{duration(stats?.maximum)}</td>
          </tr>
        ))}
      </Table>
      {!data.recorded_ready_waits && (
        <p className="muted">Waiting for the first confirmed READY time.</p>
      )}
      {data.recorded_ready_waits > 0 && !data.recorded_pickup_waits && (
        <p className="muted">Waiting for the first confirmed pickup time.</p>
      )}
    </Panel>
  )
}

function BacklogChart({ data }: { data: Metrics }) {
  const points = data.backlog
  if (points.length < 2 || elapsedSeconds(points[0].at, data.measured_at) === 0)
    return (
      <Panel title="Backlog over time">
        <p className="muted">
          Waiting for a recorded change in outstanding work.
        </p>
      </Panel>
    )
  const windowSeconds = elapsedSeconds(points[0].at, data.measured_at)
  const maximum = Math.max(
    1,
    ...points.map((point) => Math.max(point.drinks, point.tickets)),
  )
  return (
    <Panel title="Backlog over time">
      <div className="chart-legend">
        <span data-series="drinks">Outstanding drinks</span>
        <span data-series="tickets">Outstanding tickets</span>
      </div>
      <div className="backlog-chart" aria-hidden="true">
        <div className="chart-scale">
          <span>{maximum}</span>
          <span>0</span>
        </div>
        <div className="chart-plot">
          {(['drinks', 'tickets'] as const).map((series) =>
            points.map((point, index) => {
              const next = points[index + 1]
              const left =
                (elapsedSeconds(points[0].at, point.at) / windowSeconds) * 100
              const width =
                (elapsedSeconds(point.at, next?.at ?? data.measured_at) /
                  windowSeconds) *
                100
              const bottom = (point[series] / maximum) * 100
              const nextBottom = next ? (next[series] / maximum) * 100 : bottom
              return (
                <div data-series={series} key={`${series}-${index}`}>
                  <span
                    className="chart-horizontal"
                    style={{
                      left: `${left}%`,
                      width: `${width}%`,
                      bottom: `${bottom}%`,
                    }}
                  />
                  {nextBottom !== bottom && (
                    <span
                      className="chart-vertical"
                      style={{
                        left: `${left + width}%`,
                        bottom: `${Math.min(bottom, nextBottom)}%`,
                        height: `${Math.abs(bottom - nextBottom)}%`,
                      }}
                    />
                  )}
                </div>
              )
            }),
          )}
        </div>
      </div>
      <div className="chart-dates muted">
        <span>{localTime(points[0].at)}</span>
        <span>{localTime(data.measured_at)}</span>
      </div>
      <details>
        <summary>Recorded backlog changes ({points.length})</summary>
        <Table
          name="Recorded backlog changes"
          headings={['Time', 'Outstanding tickets', 'Outstanding drinks']}
        >
          {points.map((point, index) => (
            <tr key={index}>
              <td>{localTime(point.at)}</td>
              <td>{point.tickets}</td>
              <td>{point.drinks}</td>
            </tr>
          ))}
        </Table>
      </details>
    </Panel>
  )
}

function Utilization({ data }: { data: Metrics }) {
  const rows = [
    [
      'Bartenders',
      data.bartender_utilization,
      'Committed-instruction time / clocked-in bartender time',
    ],
    [
      'Equipment',
      data.equipment_utilization,
      'Occupied slot time / configured slot time',
    ],
    [
      'Staging',
      data.staging_utilization,
      'Reserved zone time / configured zone time',
    ],
  ] as const
  return (
    <Panel title="Session utilization">
      <div className="metric-grid compact">
        {rows.map(([label, value, detail]) => (
          <Metric
            key={label}
            label={label}
            value={
              value.capacity_seconds > 0
                ? `${((value.occupied_seconds / value.capacity_seconds) * 100).toFixed(1)}%`
                : '—'
            }
            detail={detail}
          />
        ))}
      </div>
    </Panel>
  )
}

export default function PerformancePage() {
  const { data, error, loading } = useMetrics(10_000)
  const seconds = data ? elapsedSeconds(data.started_at, data.measured_at) : 0
  const rate = (count: number) =>
    seconds > 0 ? `${((count * 3600) / seconds).toFixed(1)} / h` : '—'
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Manager console</p>
          <h1>Service performance</h1>
        </div>
      </header>
      {loading && <LoadingState>Loading session measurements.</LoadingState>}
      {error && <p role="alert">{error.message}</p>}
      {!data && !loading && !error && (
        <p className="muted">
          Session measurements are unavailable while disconnected.
        </p>
      )}
      {data && (
        <>
          <p className="muted">
            Confirmed events in the current demo session ·{' '}
            {localTime(data.started_at)} to {localTime(data.measured_at)} ·{' '}
            {duration(seconds)} elapsed
          </p>
          <div className="metric-grid">
            <Metric
              label="Tickets completed"
              value={data.tickets_ready}
              detail={rate(data.tickets_ready)}
            />
            <Metric
              label="Drinks completed"
              value={data.drinks_ready}
              detail={rate(data.drinks_ready)}
            />
            <Metric
              label="Tickets collected"
              value={data.tickets_collected}
              detail={`${data.tickets_ready_for_pickup} ready for pickup`}
            />
            <Metric
              label="Outstanding tickets"
              value={data.tickets_received - data.tickets_ready}
            />
          </div>
          <p className="muted">
            Completion is counted at READY. Production rates use the full
            elapsed session, including idle time.
          </p>
          <WaitSummary data={data} />
          <BacklogChart data={data} />
          <Utilization data={data} />
        </>
      )}
      <OptimizerImpact />
    </>
  )
}
