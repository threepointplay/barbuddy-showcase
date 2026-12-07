# Resource projection and predictive optimization

BarBuddy's forecast-to-workload projector is implemented and evaluated on synthetic development data. A separate experimental heuristic uses its results to score candidate schedules in offline replay. The live application uses reactive scheduling.

## From forecast counts to workload

For an arrival cohort, take each family's expected count, the share of each recipe in that family, and each recipe's unbatched resource requirement. The projected workload is the weighted sum:

```text
workload[b, j] = sum over families f of:
                 expected_count[b, f] × sum over recipes r in f of:
                 recipe_share[f, r] × requirement[r, j]
```

Venue-provided recipe weights take precedence over training observations, with equal weights for families lacking usable observations. Fractional recipe counts remain fractional. Outputs include manual labor-seconds, equipment processing seconds and unit-seconds, eventual staging positions, and compatible glassware, ingredients, tools, and equipment signatures. Signature counts indicate shared preparation opportunities. Actual batching and elapsed work depend on a feasible schedule.

The immutable projection carries forecast identity, source cutoff, catalog and venue configuration, and arrival-cohort workload. Validation checks origin, freshness, configuration, and composition visibility. Nominal capacity ratios describe arriving workload. Candidate simulation can estimate future occupancy from a hypothetical sequence and pickup assumptions. Confirmed events determine the actual resource state.

![Incoming workload projected from the LSTM and realized recipe-estimated workload for a synthetic mixed-family example](../assets/charts/resource-workload-projection.svg)

The example is the first mixed-family window recorded by the dense replay. The chart compares five-minute totals for arrivals in that window. The benchmark uses direct recipe-level sums of realized POS arrivals as its workload reference. Both sides use catalog duration estimates.

## Phase 5A projection results

Five-minute MAE and signed bias are aggregated across **32,706 matched origins in 46 synthetic development shifts**. Bias is projected minus realized work.

| Forecast | Labor-seconds MAE / bias | Blender unit-seconds MAE / bias | Drink positions MAE / bias | Projection-only p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Contextual mean | 189.84 / +5.21 | 56.27 / +7.73 | 5.37 / +0.34 | 1.09 |
| XGBoost | 159.53 / +0.84 | 50.62 / +2.91 | 4.43 / +0.38 | 1.03 |
| LSTM | 147.23 / −15.05 | 49.11 / +1.83 | 4.03 / −0.25 | 1.02 |
| 75% LSTM / 25% XGBoost | **147.06 / −11.07** | **49.10 / +2.10** | **4.02 / −0.09** | **1.07** |

Latency starts after the demand forecast has been built. The example and benchmark describe incoming workload estimates. The synthetic menu has one recipe per original family. A merged-family sensitivity separated composition error from forecast error and found the latter larger under the tested mix.

[Download workload results, runtime and example values](../data/resource-projection-summary.csv)

## Phase 5B scheduling experiments

The heuristic compares complete continuations on one snapshot. For each time bucket it subtracts candidate labor and equipment use from nominal capacity and carries forecast work forward as nonnegative backlog. It measures the excess backlog over the same arrivals with empty current-work capacity. Dividing by per-bucket capacity converts that excess into equivalent capacity buckets. A weighted, capped penalty adds this quantity to the reactive score. Current-ticket delay and reactive-cost limits protect existing orders. Missing, stale, degraded, or mismatched projections and expired scoring budgets return to the reactive incumbent.

The offline replay used 14 selected development windows across two seeds and seven scenarios, with 199 reporting-cohort tickets. Each policy saw matched arrival and duration inputs. Ticket waits run from arrival to READY for tickets in the central reporting window. Percent changes average paired per-shift changes. The oracle receives realized five-minute arrivals from the simulator. Cached providers use the most recent eligible forecast from the 30-second grid. The oracle comparison also differs in update timing.

![Paired wait and estimated quality changes versus reactive scheduling, with oracle penalty saturation diagnostics](../assets/charts/predictive-scheduling.svg)

| Paired synthetic policy | Mean wait change | P95 wait change | Estimated quality loss change | Changed dispatches / replans |
| --- | ---: | ---: | ---: | ---: |
| Reactive baseline | 347.22 s mean | 598.64 s p95 | Baseline | — |
| Perfect-demand oracle, default combined weights | 0.00% | 0.00% | 0.00% | 0 / 1,089 |
| Perfect-demand oracle, lower weights | +0.61% | +0.16% | +0.43% | 1 / 1,088 |
| Contextual historical forecast | −1.73% | −0.94% | +2.67% | 3 / 1,081 |
| XGBoost, LSTM and blend (each) | −0.69% | −0.77% | +0.81% | 2 / 1,087 |

In the default oracle diagnostic, 639 replans contained distinct backlog trajectories and the cap flattened all penalty differences in 585. The remaining 54 had distinct bounded penalties without changing dispatch. For the cached forecasts, the entire mean-wait difference came from two windows across providers. The simulated quality penalty increased in every cached policy. These experiments leave provider selection and predictive hybrid integration open.

The CSV reports dispatch p95 in milliseconds averaged across shifts. It covers planning through simulated commitment and excludes on-demand inference in cached replay.

[Download paired policy results and oracle saturation counts](../data/predictive-scheduling-summary.csv)

## Execution boundary

Forecasts supply advisory scores. Confirmed customer orders create tickets, validation controls atomic assignment, and successful acknowledgements govern completion. Equipment remains reserved through acknowledgement of retrieval, even after its estimated timer expires. Staging can span multiple zones and remains reserved until server pickup is confirmed. Simulated completion estimates and forecasts leave these live guarantees intact.

[System architecture](architecture.md) · [Forecasting architecture](forecasting.md) · [Forecasting benchmarks](forecasting-benchmarks.md)
