import deterministic from './deterministic.jsonl?raw'
import elapsed from './elapsed.jsonl?raw'

export const scenarios = {
  light: 'Light service',
  busy: 'Busy service',
  batching: 'Batching opportunity',
  equipment: 'Equipment bottleneck',
  staging: 'Staging bottleneck',
}

export const policies = {
  fifo: 'Live FIFO',
  greedy: 'Greedy batching',
  heuristic: 'Weighted heuristic',
  hybrid: 'Hybrid MILP',
}

export type Scenario = keyof typeof scenarios
export type Budget = 'deterministic' | 'elapsed'
type Policy = keyof typeof policies

interface Benchmark {
  scenario: Scenario
  policy: Policy
  budget_mode: Budget
  arrival_seed: number
  duration_seed: number
  termination: string
  completed_tickets: number
  unfinished_tickets: number
  completed_drinks: number
  unfinished_drinks: number
  completed_wait_seconds: { mean: number; p95: number; maximum: number } | null
  tickets_per_hour: number
  drinks_per_hour: number
  bartender_utilization: [string, number][]
  equipment_utilization: [string, number][]
  staging_reserved_position_utilization: number
  staging_physical_position_utilization: number
  estimated_quality_is_synthetic: boolean
  estimated_quality_loss: number
  quality_evaluated_drinks: number
  ticket_wait_T_seconds: number
  bartender_preparation_seconds: number
  scheduling_ms: number
  p95_decision_latency_ms: number | null
  max_decision_latency_ms: number | null
  candidate_evaluations: number
  incumbent_improvements: number
  milp_invocations: number
  milp_improvements: number
  milp_termination: Record<string, number>
  budget_exhaustion: Record<string, number>
  fallback_calls: number
  planning_deadline_overruns: number
  technical: {
    selected_sources?: Record<string, number>
  }
}

function parse(source: string) {
  return source
    .trim()
    .split(/\r?\n/)
    .map((row) => JSON.parse(row) as Benchmark)
}

export const benchmarks: Record<Budget, Benchmark[]> = {
  deterministic: parse(deterministic),
  elapsed: parse(elapsed),
}

export type BenchmarkRecord = Benchmark
