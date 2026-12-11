import type { Diagnostics } from '../api/contracts'
import { useDiagnostics } from '../operations/hooks'
import { Metric, Table } from './Analysis'
import { LoadingState } from './OperationalFeedback'
import { Panel } from './primitives'

type Decision = Diagnostics['planning_history'][number]
type Summary = Diagnostics['session_planning']
type Report = NonNullable<Diagnostics['latest']>

const sources: Record<string, string> = {
  fifo: 'FIFO',
  initial: 'FIFO continuation',
  heuristic: 'Weighted heuristic',
  milp: 'Hybrid MILP',
  live_fifo: 'Live FIFO',
  unknown: 'Unknown',
}
const outcomes: Record<Decision['outcome'], string> = {
  issued: 'Instruction issued',
  idle: 'No work issued',
  rejected: 'Commitment rejected',
  superseded: 'Superseded',
}
const outcome = (decision: Decision) => outcomes[decision.outcome]
const reasons: Record<string, string> = {
  selected_continuation_committed: 'Selected action committed',
  selected_action_ineligible: 'No eligible action in selected continuation',
  no_feasible_continuation: 'No feasible continuation evaluated',
  planning_exception: 'Planning raised an error',
  commitment_rejected: 'Atomic commitment rejected',
  superseded: 'Source snapshot superseded',
  no_work_available: 'No immediate work available',
}
const eligibility: Record<string, string> = {
  eligible: 'Eligible at planning snapshot',
  future_start: 'Future predicted start',
  bartender_unavailable: 'Assigned bartender unavailable',
  predecessor_incomplete: 'Prerequisite incomplete',
  equipment_capacity: 'Equipment capacity occupied',
  equipment_finish_pending: 'Estimated equipment finish pending',
  staging_reservation_rejected: 'Proposed staging reservation unavailable',
}
const units = (value: number) =>
  value.toLocaleString(undefined, { maximumFractionDigits: 2 })
const signed = (value: number) =>
  value > 0 ? `+${units(value)}` : units(value)
const percent = (value: number | null) =>
  value === null ? '—' : `${signed(value)}%`
const latency = (seconds: number) => `${units(seconds * 1000)} ms`

function SessionSummary({ summary }: { summary: Summary }) {
  const selected = summary.selected_continuations
  const committed = summary.committed_instructions
  const timing = summary.latency
  return (
    <>
      <p className="muted">
        Each estimate compares FIFO and the selected continuation on the same
        remaining workload. Selection uses the configured wait and quality
        weights. Workloads can overlap across passes. Confirmed service timing
        is measured separately.
      </p>
      <div className="metric-grid compact">
        <Metric
          label="Peak predicted wait cost improvement"
          value={percent(summary.peak_improvement_percent)}
        />
        <Metric
          label="Mean predicted improvement per pass"
          value={percent(summary.mean_improvement_percent)}
          detail={`${summary.percentage_passes} passes with a defined percentage`}
        />
        <Metric
          label="Improved planning passes"
          value={`${summary.improved_passes} / ${summary.comparable_passes}`}
          detail={
            summary.improved_pass_percent === null
              ? 'No comparable passes'
              : `${units(summary.improved_pass_percent)}% of comparable passes`
          }
        />
        <Metric
          label="Instructions committed from heuristic or MILP"
          value={(committed.heuristic ?? 0) + (committed.milp ?? 0)}
        />
      </div>
      <Table
        name="Planning and dispatch sources"
        headings={[
          'Source',
          'Selected continuations',
          'Committed instructions',
        ]}
      >
        {['fifo', 'heuristic', 'milp'].map((source) => (
          <tr key={source}>
            <th scope="row">{sources[source]}</th>
            <td>{selected[source] ?? 0}</td>
            <td>{committed[source] ?? 0}</td>
          </tr>
        ))}
        {Boolean(committed.unknown) && (
          <tr>
            <th scope="row">Unknown</th>
            <td>—</td>
            <td>{committed.unknown}</td>
          </tr>
        )}
      </Table>
      <DispatchSummary dispatch={summary.dispatch} />
      <details>
        <summary>Session planning diagnostics</summary>
        <dl className="details">
          <div>
            <dt>Completed planning passes</dt>
            <dd>{summary.completed_passes}</dd>
          </div>
          <div>
            <dt>Planning latency</dt>
            <dd>
              {timing
                ? `Mean ${latency(timing.mean_seconds)} · Min ${latency(timing.min_seconds)} · Max ${latency(timing.max_seconds)}`
                : 'Unavailable'}
            </dd>
          </div>
          <div>
            <dt>Accepted heuristic improvements</dt>
            <dd>{summary.heuristic_improvements}</dd>
          </div>
          <div>
            <dt>MILP incumbent improvements</dt>
            <dd>{summary.milp_improvements}</dd>
          </div>
          <div>
            <dt>Passes using or attempting FIFO fallback</dt>
            <dd>{summary.fallback_passes}</dd>
          </div>
          <div>
            <dt>Rejected commitment attempts</dt>
            <dd>{summary.commitment_rejections}</dd>
          </div>
          <div>
            <dt>Passes ending in rejection</dt>
            <dd>{summary.rejected_passes}</dd>
          </div>
          <div>
            <dt>Failed planning calls</dt>
            <dd>{summary.failed_planning_passes}</dd>
          </div>
        </dl>
      </details>
    </>
  )
}

function DispatchSummary({ dispatch }: { dispatch: Summary['dispatch'] }) {
  if (!dispatch) return null
  const selected = Object.values(dispatch.optimized_selections).reduce(
    (total, count) => total + (count ?? 0),
    0,
  )
  const rate = dispatch.optimized_fallback_percent
  const equivalent = dispatch.fifo_equivalence.equivalent ?? 0
  const different = dispatch.fifo_equivalence.different ?? 0
  return (
    <section aria-label="Session dispatch summary">
      <div className="metric-grid compact">
        <Metric label="Optimized continuations selected" value={selected} />
        <Metric
          label="Optimized instructions committed"
          value={dispatch.optimized_commitments}
          detail={`${dispatch.optimized_commitment_attempts} commitment attempts`}
        />
        <Metric
          label="Optimized selections with FIFO fallback"
          value={`${dispatch.optimized_passes_with_fallback} / ${selected}`}
          detail={
            rate === null
              ? 'No optimized selections'
              : `${units(rate)}% of optimized selections`
          }
        />
        <Metric
          label="FIFO fallback outcomes"
          value={`${dispatch.successful_fallbacks} committed · ${dispatch.unsuccessful_fallbacks} unsuccessful`}
          detail={`${dispatch.superseded_fallbacks} superseded · All fallback invocations`}
        />
        <Metric
          label="Equivalent FIFO dispatches after optimized selection"
          value={`${equivalent} / ${equivalent + different}`}
          detail={`${dispatch.fifo_equivalence.unknown ?? 0} with unknown equivalence`}
        />
      </div>
      {Object.keys(dispatch.fallback_triggers).length > 0 && (
        <Table
          name="FIFO fallback reasons"
          headings={['Reason', 'Invocations']}
        >
          {Object.entries(dispatch.fallback_triggers).map(
            ([trigger, count]) => (
              <tr key={trigger}>
                <th scope="row">{reasons[trigger] ?? 'Reason unavailable'}</th>
                <td>{count}</td>
              </tr>
            ),
          )}
        </Table>
      )}
    </section>
  )
}

type DispatchDetail = NonNullable<Decision['dispatch']>

function actionText(action: DispatchDetail['selected_action']) {
  if (!action) return 'Unavailable'
  const kind = action.kind.toLowerCase().replaceAll('_', ' ')
  return `${action.instruction_id} · ${kind} · Bartender ${action.bartender_id} · ${action.drink_ids.join(', ')}`
}

function commitmentText(commitment: DispatchDetail['selected_commitment']) {
  if (!commitment) return 'No commitment attempt'
  return commitment.rejection_reason !== null
    ? `Rejected at r${commitment.revision} · ${commitment.rejection_reason || 'Reason unavailable'}`
    : `Committed at r${commitment.revision}`
}

function DecisionDetails({ dispatch }: { dispatch: DispatchDetail }) {
  return (
    <details>
      <summary>{reasons[dispatch.reason] ?? 'Reason unavailable'}</summary>
      <dl className="details">
        <div>
          <dt>
            {dispatch.immediate_status &&
            dispatch.immediate_status !== 'eligible'
              ? 'First evaluated action'
              : 'Selected continuation action'}
          </dt>
          <dd>{actionText(dispatch.selected_action)}</dd>
        </div>
        <div>
          <dt>Immediate eligibility</dt>
          <dd>
            {eligibility[dispatch.immediate_status ?? ''] ?? 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>Predicted start after planning snapshot</dt>
          <dd>
            {dispatch.predicted_start_seconds === null
              ? 'Unavailable'
              : `${units(dispatch.predicted_start_seconds)} s`}
          </dd>
        </div>
        <div>
          <dt>Selected action commitment</dt>
          <dd>{commitmentText(dispatch.selected_commitment)}</dd>
        </div>
        {dispatch.reason === 'superseded' && (
          <div>
            <dt>Authoritative revision checked</dt>
            <dd>r{dispatch.checked_revision}</dd>
          </div>
        )}
        {dispatch.baseline_equivalence !== 'unknown' && (
          <div>
            <dt>Comparison with prefetched FIFO action</dt>
            <dd>{dispatch.baseline_equivalence}</dd>
          </div>
        )}
        {dispatch.planning_error && (
          <div>
            <dt>Planning error</dt>
            <dd>{dispatch.planning_error}</dd>
          </div>
        )}
        {dispatch.fifo_fallbacks.map((fallback, index) => (
          <div key={index}>
            <dt>FIFO fallback {index + 1}</dt>
            <dd>{reasons[fallback.trigger] ?? 'Reason unavailable'}</dd>
            <dd>Proposed FIFO work · {actionText(fallback.proposed)}</dd>
            <dd>{commitmentText(fallback.commitment)}</dd>
            {fallback.planning_error && <dd>{fallback.planning_error}</dd>}
            <dd>
              Committed FIFO work ·{' '}
              {fallback.committed ? actionText(fallback.committed) : 'None'}
            </dd>
            <dd>Operational equivalence · {fallback.equivalence}</dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

function PlanningHistory({ history }: { history: Decision[] }) {
  const points = history.flatMap((decision) => {
    const value = decision.comparison?.wait_cost_improvement_percent
    return value == null ||
      decision.planning_failed ||
      decision.outcome === 'rejected' ||
      decision.outcome === 'superseded'
      ? []
      : [{ decision, value }]
  })
  const first = history[0]?.sequence ?? 0
  const last = history.at(-1)?.sequence ?? 0
  const values = points.map(({ value }) => value)
  const high = Math.max(1, ...values)
  const low = Math.min(-1, ...values)
  const vertical = (value: number) => `${((value - low) / (high - low)) * 100}%`
  return (
    <section aria-label="Planning decision history">
      <h3>Planning decision history</h3>
      {points.length ? (
        <>
          <p className="muted">
            Predicted wait cost improvement over FIFO by planning pass
          </p>
          <div
            className="backlog-chart planning-chart"
            role="img"
            aria-label="Predicted wait cost improvement by planning pass"
          >
            <div className="chart-scale">
              <span>{percent(high)}</span>
              <span>{percent(low)}</span>
            </div>
            <div className="chart-plot">
              <span
                className="planning-chart-zero"
                style={{ bottom: vertical(0) }}
              >
                0%
              </span>
              {points.map(({ decision, value }) => (
                <span
                  key={decision.planning_pass_id}
                  className="planning-chart-point"
                  title={`Pass ${decision.sequence} · ${percent(value)}`}
                  style={{
                    left: `${last === first ? 50 : ((decision.sequence - first) / (last - first)) * 100}%`,
                    bottom: vertical(value),
                  }}
                />
              ))}
            </div>
          </div>
          <div className="chart-dates muted">
            <span>Pass {first}</span>
            {last !== first && <span>Pass {last}</span>}
          </div>
        </>
      ) : (
        <p className="muted">
          No recent completed passes with a defined improvement percentage.
        </p>
      )}
      {history.length > 0 && (
        <details>
          <summary>Recent planning decisions ({history.length})</summary>
          <Table
            name="Recent planning decisions"
            headings={[
              'Pass',
              'Snapshot',
              'Estimated change vs FIFO',
              'Selected',
              'Committed',
              'Outcome',
              'Dispatch reason',
            ]}
          >
            {history.map((decision) => (
              <tr key={decision.planning_pass_id}>
                <th scope="row">{decision.sequence}</th>
                <td>r{decision.planned_from_revision}</td>
                <td>
                  {percent(
                    decision.comparison?.wait_cost_improvement_percent ?? null,
                  )}
                </td>
                <td>{sources[decision.selected_source ?? ''] ?? '—'}</td>
                <td>{sources[decision.committed_source ?? ''] ?? '—'}</td>
                <td>{outcome(decision)}</td>
                <td>
                  {decision.dispatch ? (
                    <DecisionDetails dispatch={decision.dispatch} />
                  ) : (
                    'Unavailable'
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </details>
      )}
    </section>
  )
}

function LatestDecision({ report, title }: { report: Report; title: string }) {
  const plan = report.comparison
  const fifoPrep = plan?.fifo_prep_seconds
  const selectedPrep = plan?.selected_prep_seconds
  return (
    <details>
      <summary>{title}</summary>
      <p className="muted">
        {plan ? 'Model-estimated comparison for snapshot' : 'Source snapshot'} r
        {report.planned_from_revision}
        {report.scored_ticket_count !== null &&
          ` · ${report.scored_ticket_count} scored tickets`}
        .
      </p>
      {plan ? (
        <div className="metric-grid compact">
          <Metric
            label="Estimated FIFO wait cost"
            value={units(plan.fifo_wait_cost)}
            detail="Ticket-wait cost units"
          />
          <Metric
            label="Estimated selected wait cost"
            value={units(plan.selected_wait_cost)}
            detail="Ticket-wait cost units"
          />
          <Metric
            label="Predicted wait cost improvement"
            value={signed(plan.wait_cost_difference)}
            detail={
              plan.wait_cost_improvement_percent === null
                ? 'Percentage unavailable'
                : `${percent(plan.wait_cost_improvement_percent)} vs FIFO`
            }
          />
          {fifoPrep != null && selectedPrep != null && (
            <Metric
              label="Estimated preparation effort difference"
              value={`${signed(fifoPrep - selectedPrep)} s`}
              detail={`FIFO ${units(fifoPrep)} s · Selected ${units(selectedPrep)} s`}
            />
          )}
        </div>
      ) : (
        <p className="muted">
          Comparable FIFO and selected-plan estimates are unavailable.
        </p>
      )}
      <dl className="details">
        <div>
          <dt>Planning outcome</dt>
          <dd>{outcome(report)}</dd>
        </div>
        <div>
          <dt>Selected candidate</dt>
          <dd>{sources[report.selected_source ?? ''] ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Issued work source</dt>
          <dd>
            {sources[report.committed_source ?? ''] ??
              (report.outcome === 'issued'
                ? 'Unknown'
                : 'No instruction issued')}
          </dd>
        </div>
        <div>
          <dt>Planning pass latency</dt>
          <dd>{latency(report.elapsed_seconds)}</dd>
        </div>
        <div>
          <dt>Heuristic improvements</dt>
          <dd>
            {report.planning ? report.heuristic_improvements : 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>MILP improved incumbent</dt>
          <dd>
            {report.milp_improved_incumbent === null
              ? 'Unavailable'
              : report.milp_improved_incumbent
                ? 'Yes'
                : 'No'}
          </dd>
        </div>
        <div>
          <dt>Objective weights</dt>
          <dd>
            Wait {report.objective_weights.time_weight} · Quality{' '}
            {report.objective_weights.quality_weight}
          </dd>
        </div>
        {plan &&
          report.planning?.initial_objective != null &&
          report.predicted_score !== null && (
            <div>
              <dt>Estimated weighted objective</dt>
              <dd>
                FIFO {units(report.planning.initial_objective)} · Selected{' '}
                {units(report.predicted_score)}
              </dd>
            </div>
          )}
        {report.solver_termination && (
          <div>
            <dt>Solver termination</dt>
            <dd>{report.solver_termination}</dd>
          </div>
        )}
        {report.planning?.milp_skip_reason && (
          <div>
            <dt>MILP availability</dt>
            <dd>{report.planning.milp_skip_reason}</dd>
          </div>
        )}
        {report.planning?.milp_rejection_reason && (
          <div>
            <dt>MILP candidate rejection</dt>
            <dd>{report.planning.milp_rejection_reason}</dd>
          </div>
        )}
        {report.fallback_used && (
          <div>
            <dt>Fallback</dt>
            <dd>Live FIFO used or attempted</dd>
          </div>
        )}
        {report.error && (
          <div>
            <dt>Planning or commitment error</dt>
            <dd>{report.error}</dd>
          </div>
        )}
      </dl>
    </details>
  )
}

export function OptimizerImpact() {
  const { data, loading, error } = useDiagnostics()
  return (
    <Panel title="Estimated optimization impact">
      {loading && <LoadingState>Loading planning results.</LoadingState>}
      {error && <p role="alert">{error.message}</p>}
      {!loading && !error && !data && (
        <p className="muted">Session planning results are unavailable.</p>
      )}
      {data && (
        <>
          <SessionSummary summary={data.session_planning} />
          <PlanningHistory history={data.planning_history} />
          {data.latest ? (
            <LatestDecision
              report={data.latest}
              title="Latest planning decision"
            />
          ) : (
            <p className="muted">
              No planning decision has been recorded in this session.
            </p>
          )}
          {data.last_issued &&
            data.last_issued.planning_pass_id !==
              data.latest?.planning_pass_id && (
              <LatestDecision
                report={data.last_issued}
                title="Latest issued decision"
              />
            )}
        </>
      )}
    </Panel>
  )
}
