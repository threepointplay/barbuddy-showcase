import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { benchmarks, policies, scenarios } from '../data/benchmarks'
import BenchmarksPage from '../pages/BenchmarksPage'

afterEach(cleanup)

it('contains one actual export per workload, planning budget and policy', () => {
  let simplerWon = false
  for (const [budget, rows] of Object.entries(benchmarks)) {
    expect(rows).toHaveLength(20)
    expect(
      new Set(rows.map((row) => `${row.scenario}/${row.policy}`)).size,
    ).toBe(20)
    for (const scenario of Object.keys(scenarios)) {
      const records = rows.filter((row) => row.scenario === scenario)
      expect(records.map((row) => row.policy)).toEqual(Object.keys(policies))
      expect(new Set(records.map((row) => row.completed_tickets)).size).toBe(1)
      const hybrid = records.find((row) => row.policy === 'hybrid')!
      const mean = (row: typeof hybrid) => row.completed_wait_seconds!.mean
      simplerWon ||= records.some((row) => mean(row) < mean(hybrid))
      for (const row of records) {
        expect(row.budget_mode).toBe(budget)
        expect([row.arrival_seed, row.duration_seed]).toEqual([24, 71])
        expect(row.estimated_quality_is_synthetic).toBe(true)
        expect(mean(row)).toBeGreaterThan(0)
        expect(row.completed_wait_seconds!.maximum).toBeGreaterThanOrEqual(
          row.completed_wait_seconds!.p95,
        )
      }
    }
  }
  expect(simplerWon).toBe(true)
})

it('switches scenario, budget and chart measure for archived results', () => {
  render(<BenchmarksPage />)
  fireEvent.change(screen.getByLabelText('Workload'), {
    target: { value: 'equipment' },
  })
  fireEvent.change(screen.getByLabelText('Budget mode'), {
    target: { value: 'elapsed' },
  })
  fireEvent.change(screen.getByLabelText('Chart metric'), {
    target: { value: 'throughput' },
  })
  const chart = screen.getByRole('list', {
    name: 'Drink throughput · per hour',
  })
  expect(within(chart).getAllByRole('listitem')).toHaveLength(4)
  expect(
    screen.getByText(
      /Elapsed-time budget · Arrival seed 24 · Duration seed 71/,
    ),
  ).toBeVisible()
  expect(
    screen.getByText(/Synthetic simulations with uncalibrated/),
  ).toBeVisible()
})
