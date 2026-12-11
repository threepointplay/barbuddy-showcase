# Demand forecasting benchmarks

BarBuddy's forecasting studies use synthetic development data and evaluate matched five-minute forecast windows. The simulator models walk-ins, bookings, cancellations, no-shows, delayed seating, repeat rounds, and surges. The combined audit covers **1,409 deduplicated simulated shifts**. This includes 1,349 from the main and legacy studies and 60 from a separate chronological fixture. The 64 final synthetic assignments were counted in the audit and excluded from the reported scoring. The published generator makes the assignments reproducible.

## Evaluation design

Each of two seed blocks uses separate training, early-stopping, and development shifts. Familiar development retains behavioral regimes represented in training. Unseen development holds out different behavioral regimes. Windows stay within a shift, chronological observations are built as of the cutoff, and arrivals at each bucket end count in that bucket. Every model on a given leaderboard scores the same ordered origins and target labels. The coarse grid uses 10-minute origin spacing. The dense grid uses 30 seconds and scores **32,706** origins across 46 shifts, split into **19,908 familiar** and **12,798 unseen**. Adjacent windows overlap. Paired uncertainty intervals resample whole shifts within each seed block.

## Dense-grid results

![Selected Poisson deviance comparisons for familiar and unseen development cohorts](../assets/charts/forecast-model-comparison.svg)

Each cell gives **familiar / unseen**. Lower errors are better. Five-minute errors sum each target's ten buckets before scoring.

| Model | Poisson deviance | Ticket MAE | Family MAE | Blender MAE | Ticket bias |
| --- | ---: | ---: | ---: | ---: | ---: |
| 75% LSTM / 25% XGBoost | 0.668 / 0.724 | 1.291 / 1.397 | 1.191 / 1.274 | 1.208 / 1.257 | -0.087 / -0.229 |
| LSTM | 0.670 / 0.727 | 1.310 / 1.408 | 1.177 / 1.269 | 1.210 / 1.256 | -0.065 / -0.188 |
| XGBoost | 0.680 / 0.733 | 1.391 / 1.499 | 1.272 / 1.329 | 1.244 / 1.299 | -0.151 / -0.351 |
| TFT | 0.696 / 0.748 | 1.569 / 1.654 | 1.313 / 1.374 | 1.384 / 1.438 | +0.305 / +0.114 |
| Contextual historical mean | 0.716 / 0.755 | 1.766 / 1.708 | 1.381 / 1.393 | 1.411 / 1.400 | +0.128 / -0.055 |
| TSB | 0.721 / 0.775 | 1.540 / 1.618 | 1.296 / 1.403 | 1.355 / 1.403 | +0.051 / +0.033 |
| Time-of-day historical mean | 0.724 / 0.764 | 1.834 / 1.814 | 1.421 / 1.434 | 1.447 / 1.430 | +0.220 / +0.003 |
| SARIMAX | 0.776 / 0.827 | 1.819 / 1.746 | 1.368 / 1.366 | 1.390 / 1.362 | -0.162 / -0.433 |
| Rolling average | 2.140 / 2.297 | 1.834 / 1.902 | 1.535 / 1.658 | 1.608 / 1.624 | -0.016 / -0.014 |

Poisson deviance averages equally over tickets, drink-family channels, and horizons, with means floored at 10⁻⁹ for scoring. Ticket MAE is in tickets per window. Family MAE averages absolute error across drink-family channels, in drinks per family. Blender MAE scores the blended-drink family. Signed bias is forecast minus realized. Percentage reductions use `100 × (baseline − model) / baseline`.

The **75% LSTM / 25% XGBoost** blend was selected on the stopping partitions. Against the contextual historical mean, its dense-grid deviance fell **6.7% familiar** and **4.1% unseen**. LSTM had the lowest family MAE in both cohorts. The blend's paired deviance difference versus LSTM was −0.00191 on familiar shifts (95% interval −0.00376 to −0.00001) and −0.00305 on unseen shifts (−0.00385 to −0.00204). The unseen ticket MAE interval versus LSTM included zero.

Archived single-origin p95 inference was **0.31 / 0.34 ms** for the contextual mean, **2.53 / 2.36 ms** for XGBoost, **2.92 / 3.17 ms** for LSTM, **5.41 / 5.29 ms** for the serial blend, and **29.61 / 32.41 ms** for TFT. Per-seed mean fit time and artifact size were **6.86 s / 70.0 KiB** for XGBoost, **57.19 s / 107.7 KiB** for LSTM, and **39.83 s / 483.4 KiB** for TFT. LSTM had 25,159 trainable parameters and TFT 78,717. Fit allocations differed. Latencies are host-specific and include forecast construction and input conversion. Blend fit cost sums its component costs.

[Download coarse and dense results, model costs, errors and contextual-mean comparisons](../data/forecast-benchmark-summary.csv)

## Representative forecast window

![Cumulative realized arrivals and two forecasts for one familiar synthetic development window](../assets/charts/forecast-vs-actual.svg)

The example uses the 9,954 matched familiar origins from the first evaluation seed block. Stable sort the matched origins by realized five-minute ticket total and take the lower middle row, breaking ties by cached origin order. The selection uses realized demand only. The cumulative plot assigns observed counts to bucket ends. The CSV contains the underlying ten bucket values relative to the observation cutoff.

[Download the ten-bucket example](../data/forecast-demo-window.csv)

## Research findings

- **Training quantity and diversity.** In the practical classical fit allocation, additional shifts and fitted origins improved both tree models. Expanding behavioral diversity gave mixed results across model families. The early classical study also found that SVR could lead on sparse 30-second MAE while underpredicting five-minute totals.
- **Feature ablation.** Removing observed seating worsened Poisson deviance for all three classical learners in both development partitions. Booking features helped trees most on reservation-heavy familiar shifts and were less consistent for delayed service. These retrained comparisons estimate predictive value under the simulator's assumptions.
- **Neural controls and TFT.** With the same 3,200 training origins and similar parameter counts, the base LSTM led the flattened-history MLP on paired deviance in both cohorts. The tabular control was closer. TFT scored above LSTM in deviance on the dense comparison under a smaller fit allocation of 800 training origins per seed. The retained LSTM used 4,800 per seed. Every TFT variant retained its fifth and final epoch, so the ranking reflects the recorded budget.
- **Busy-window errors and calibration.** The blend's unseen five-minute ticket bias was −0.229 overall and −2.089 on windows with at least five realized tickets. Errors by predicted intensity tell a complementary story. For unseen windows predicted at five or more tickets the blend's bias was −0.509. Realized-intensity slices and predicted-intensity calibration bins answer different questions.

![Measured Phase 3A training-probe and early-stopping Poisson deviance across the two seed blocks](../assets/charts/neural-learning-curves.png)

The selected LSTM retained epoch 25 in one seed and epoch 22 in the other. The flattened-history control retained epochs 5 and 6, with stopping deviance increasing afterward as its training probe continued to improve.

## Separate chronological fixture

Additive Holt–Winters was fit on 48 open shifts over eight calendar weeks and scored on 288 origins across 12 open shifts in the following two weeks. The simulated calendar contains planted weekly structure. Holt–Winters scored **0.632 deviance / 1.699 ticket MAE / 1.061 family MAE**, versus **0.675 / 2.243 / 1.242** for the fixture-trained time-of-day mean. The fixture uses its own dates, training, and comparison.

The findings characterize synthetic demand under recorded conditions. Operational model selection requires scheduling evidence and real-venue validation.

[Forecasting architecture](forecasting.md) · [Predictive scheduling experiments](predictive-optimization.md) · [Original optimization benchmarks](benchmarks.md)
