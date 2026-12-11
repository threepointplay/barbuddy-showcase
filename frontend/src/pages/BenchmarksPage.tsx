import { useState } from 'react'
import { Table } from '../components/Analysis'
import { Panel } from '../components/primitives'
import { benchmarks, policies, scenarios } from '../data/benchmarks'
import type { BenchmarkRecord, Budget, Scenario } from '../data/benchmarks'

const num = (value: number | null | undefined) =>
  value == null
    ? '—'
    : value.toLocaleString(undefined, { maximumFractionDigits: 2 })
const percent = (fraction: number) => `${num(fraction * 100)}%`
const label = (name: string) => name.replaceAll('_', ' ')
const budgets: Record<Budget, string> = {
  deterministic: 'Deterministic budget',
  elapsed: 'Elapsed-time budget',
}
const metrics = {
  mean: {
    name: 'Mean wait · seconds',
    value: (r: BenchmarkRecord) => r.completed_wait_seconds?.mean ?? null,
  },
  p95: {
    name: 'p95 wait · seconds',
    value: (r: BenchmarkRecord) => r.completed_wait_seconds?.p95 ?? null,
  },
  throughput: {
    name: 'Drink throughput · per hour',
    value: (r: BenchmarkRecord) => r.drinks_per_hour,
  },
  latency: {
    name: 'p95 decision latency · ms',
    value: (r: BenchmarkRecord) => r.p95_decision_latency_ms,
  },
}

function TechnicalDetails({ row }: { row: BenchmarkRecord }) {
  const stats = [
    ['Candidate evaluations', row.candidate_evaluations],
    ['Heuristic incumbent improvements', row.incumbent_improvements],
    ['FIFO fallbacks', row.fallback_calls],
    ['Native MILP solves', row.milp_invocations],
    ['Selected MILP improvements', row.milp_improvements],
    ['Planning deadline overruns', row.planning_deadline_overruns],
  ] as const
  const groups = [
    ['Selected candidates', row.technical.selected_sources],
    ['Solver terminations', row.milp_termination],
    ['Budget exhaustion', row.budget_exhaustion],
  ] as const
  return (
    <details className="technical-policy">
      <summary>{policies[row.policy]}</summary>
      <dl className="details">
        {stats.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{num(value)}</dd>
          </div>
        ))}
      </dl>
      <div className="panel-grid">
        {groups
          .filter(
            ([, contents]) => contents && Object.keys(contents).length > 0,
          )
          .map(([name, contents]) => (
            <div className="technical-group" key={name}>
              <h3>{name}</h3>
              <dl className="details">
                {Object.entries(contents ?? {}).map(([key, value]) => (
                  <div key={key}>
                    <dt>{label(key)}</dt>
                    <dd>{value === null ? 'Unlimited' : num(value)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
      </div>
    </details>
  )
}

export default function BenchmarksPage() {
  const [scenario, setScenario] = useState<Scenario>('busy')
  const [budget, setBudget] = useState<Budget>('deterministic')
  const [metric, setMetric] = useState<keyof typeof metrics>('mean')
  const rows = benchmarks[budget].filter((row) => row.scenario === scenario)
  const selected = metrics[metric]
  const maximum = Math.max(1, ...rows.map((row) => selected.value(row) ?? 0))
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Policy benchmarks</p>
          <h1>Optimization lab</h1>
        </div>
      </header>
      <p className="muted">
        Synthetic simulations with uncalibrated duration and quality
        assumptions. Each policy uses the same seeded workload within a
        scenario. Host timings and elapsed-budget decisions can vary between
        runs.
      </p>
      <div className="actions lab-filters">
        <label>
          Workload
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value as Scenario)}
          >
            {Object.entries(scenarios).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Budget mode
          <select
            value={budget}
            onChange={(e) => setBudget(e.target.value as Budget)}
          >
            {Object.entries(budgets).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Chart metric
          <select
            value={metric}
            onChange={(e) => setMetric(e.target.value as keyof typeof metrics)}
          >
            {Object.entries(metrics).map(([key, value]) => (
              <option key={key} value={key}>
                {value.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Panel title={selected.name}>
        <ul className="benchmark-bars" aria-label={selected.name}>
          {rows.map((row) => {
            const value = selected.value(row)
            return (
              <li key={row.policy} data-policy={row.policy}>
                <span>{policies[row.policy]}</span>
                <div className="bar-track" aria-hidden="true">
                  <div
                    style={{ width: `${((value ?? 0) / maximum) * 100}%` }}
                  />
                </div>
                <strong>{num(value)}</strong>
              </li>
            )
          })}
        </ul>
      </Panel>
      <Panel title="Waiting time and production">
        <Table
          name="Policy outcomes"
          headings={[
            'Policy',
            'Mean wait (s)',
            'p95 (s)',
            'Max (s)',
            'Total wait (ticket-s)',
            'Tickets / h',
            'Drinks / h',
            'Estimated quality loss',
          ]}
        >
          {rows.map((r) => (
            <tr key={r.policy}>
              <th scope="row">{policies[r.policy]}</th>
              <td>{num(r.completed_wait_seconds?.mean)}</td>
              <td>{num(r.completed_wait_seconds?.p95)}</td>
              <td>{num(r.completed_wait_seconds?.maximum)}</td>
              <td>{num(r.ticket_wait_T_seconds)}</td>
              <td>{num(r.tickets_per_hour)}</td>
              <td>{num(r.drinks_per_hour)}</td>
              <td>{num(r.estimated_quality_loss)}</td>
            </tr>
          ))}
        </Table>
        <p className="muted">
          Waits cover completed tickets. Throughput uses virtual elapsed time
          through pickup drain. Quality loss is in synthetic units.
        </p>
      </Panel>
      <Panel title="Resource use and planning latency">
        <Table
          name="Policy resource use and planning latency"
          headings={[
            'Policy',
            'Bartender utilization',
            'Equipment utilization',
            'Staging reserved / filled',
            'Prep (s)',
            'Total host (ms)',
            'Decision p95 / max (ms)',
          ]}
        >
          {rows.map((r) => (
            <tr key={r.policy}>
              <th scope="row">{policies[r.policy]}</th>
              <td>
                {r.bartender_utilization
                  .map(([id, value]) => `${id.toUpperCase()} ${percent(value)}`)
                  .join(' · ') || '—'}
              </td>
              <td>
                {r.equipment_utilization
                  .map(([id, value]) => `${id} ${percent(value)}`)
                  .join(' · ') || '—'}
              </td>
              <td>
                {percent(r.staging_reserved_position_utilization)} /{' '}
                {percent(r.staging_physical_position_utilization)}
              </td>
              <td>{num(r.bartender_preparation_seconds)}</td>
              <td>{num(r.scheduling_ms)}</td>
              <td>
                {num(r.p95_decision_latency_ms)} /{' '}
                {num(r.max_decision_latency_ms)}
              </td>
            </tr>
          ))}
        </Table>
      </Panel>
      <Panel title="Benchmark details">
        <p className="muted">
          {budgets[budget]} · Arrival seed {rows[0]?.arrival_seed} · Duration
          seed {rows[0]?.duration_seed} · Archived simulation export
        </p>
        <Table
          name="Benchmark coverage"
          headings={[
            'Policy',
            'Termination',
            'Completed tickets',
            'Completed drinks',
            'Unfinished tickets / drinks',
            'Quality sample',
          ]}
        >
          {rows.map((r) => (
            <tr key={r.policy}>
              <th scope="row">{policies[r.policy]}</th>
              <td>{r.termination}</td>
              <td>{r.completed_tickets}</td>
              <td>{r.completed_drinks}</td>
              <td>
                {r.unfinished_tickets} / {r.unfinished_drinks}
              </td>
              <td>{r.quality_evaluated_drinks} drinks</td>
            </tr>
          ))}
        </Table>
        {rows.map((row) => (
          <TechnicalDetails
            key={`${scenario}-${budget}-${row.policy}`}
            row={row}
          />
        ))}
      </Panel>
    </>
  )
}
