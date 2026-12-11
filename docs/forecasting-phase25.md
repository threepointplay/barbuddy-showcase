# Phase 2.5 forecasting study

All results use synthetic six-hour restaurant shifts. Generator probabilities and durations are
illustrative and have no calibration against observed restaurant data.

## Reproduction

From the repository root with the project environment active, install the forecasting extra.

```text
python -m pip install -e ".[forecasting]"
python examples/forecast_phase25.py --smoke
python examples/forecast_phase25.py
python examples/forecast_phase25.py --summarize-only
```

To run the full public quality checks, install the same extras used by CI.

```text
python -m pip install -e ".[forecasting-phase4,milp,dev]"
ruff check .
ruff format --check .
python -m pytest -q
```

The full study writes `artifacts/forecasting/phase25/study.json`, `summary.json`, and a `runs/`
directory of per-fit JSON results and compressed joblib models. `--output` changes that location.
Rerun the same command to resume. Completed candidates with matching configuration, shift
assignments, origin spacing, study version, and package versions are reused. Final results are
written after both seed pairs finish. The final holdout stays as an assignment manifest in
`study.json` for a later phase.

## Generator assumptions

The existing profiles used piecewise Poisson party arrivals, multiplicative weekday and shift
activity, optional flat surges, uniform order delays, disjoint reservation outcomes, sequential
repeat-round opportunities, and a party-level favorite. The same sample catalog, venue hours, and
observation contracts carry forward. The 28 Phase 2 research traces, source feeds, reservation
outcomes, and party-to-order linkages matched a replay from the pre-study commit. A regression
test also fingerprints the original eight fixed-seed profile feeds.

New parameters vary arrival rates, reservation reliability and lateness, party sizes, repeat-round
frequency and spacing, and menu weights. New mechanisms are optional. Reserved and walk-in guests
can use different first-order delays. A triangular first-order delay places its mode at the
minimum of the configured range. A round can use a shared uniform draw for each cover with a
profile-specific probability, inducing correlated participation while preserving each cover's
marginal order probability. A repeat-round chain can end after a round with no drinks. Near
closing, repeat participation can decline linearly with minutes remaining. A gradual surge thins
Poisson arrivals with a triangular intensity peaking at the interval midpoint. Abrupt surges use
a flat extra rate. The surge intervals record actual jittered starts and service-bounded ends for
offline slicing. Guests never generate orders at or after close.

| Additional training regime | Assumptions |
| --- | --- |
| Booked early dinner | 25 scheduled parties and 5 walk-in parties per hour before multipliers. Reserved groups place earlier first orders. The booking mix has 4% cancellations, 2.5% no-shows, and 20% late arrivals. |
| Walk-in table service | 22 walk-in parties and 4 scheduled parties per hour. Small parties predominate, with 1–7 minute first-order delays and fewer repeat rounds. |
| Group celebrations | Larger groups share participation and favor shaken or blended drinks. Repeat opportunities are 12–29 minutes apart and stop after an empty round. |
| Gradual early rush | A triangular extra arrival rate operates for 78 minutes, with six minutes of start jitter in either direction. Advance bookings expose part of the build-up. |
| Early last round | Arrival rates drop in the final service bands. Repeat-order probability tapers over the last 45 minutes. |

The unseen development regimes combine these mechanisms in fresh ways. **Late walk-in wave** has
an abrupt, unannounced late surge with up to 29 minutes of start jitter. **Delayed booked service**
combines 14% cancellations, 15% no-shows, 34% late arrivals, and longer reserved first-order delays.
**Long dinner rounds** combines 25–55 minute repeat intervals with up to three repeat opportunities
and a gradual surge. The generator also varies preparation-family weights in the celebrations,
late-wave, and long-rounds profiles. These regimes share a generator and catalog, which limits the
strength of the transfer test. Recent POS and seating expose only events recorded by the cutoff.
Advance bookings can inform future buckets according to the latest observable status. Regime,
private party linkage, later booking outcomes, and realized surge timing enter offline analysis.

## Experimental design

| Condition | Raw training shifts | Distribution | Available origins per seed |
| --- | ---: | --- | ---: |
| A | 100 | Seven legacy training profiles | 3,600 |
| B | 100 | Half legacy and half additional | 3,600 |
| C | 400 | Seven legacy training profiles | 14,400 |
| D | 400 | Half legacy and half additional | 14,400 |

Each origin supplies 70 labels, so A and B have 252,000 target cells per seed and C and D have
1,008,000. Averaged over seeds, ticket means per bucket for A through D were about 0.313, 0.322,
0.311, and 0.324. Ticket zero fractions were 74.9%, 73.8%, 74.8%, and 73.6%. Individual family
target distributions were around 90–92% zero across the training conditions. In each 400-shift
expanded pool, the seven legacy profiles had 28–29 shifts each and the five additional profiles
had 40 shifts each. The manifest reports counts, variances, means, and zero fractions by channel.

Within each block, A is the prefix of C and B is the prefix of D. Half the legacy and expanded
assignments share the same raw shifts. The others share dates and random seed inputs with alternate
profiles. Within each side of the design, profile order rotates with seeded shuffles. The quantity
factor increases the raw shift pool. Under practical budgets it also increases fitted origin counts,
so the practical contrast measures both changes together.

| Partition | Shifts per seed | Origins per seed | Role |
| --- | ---: | ---: | --- |
| Early stopping | 7 | 252 available, 128 sampled | XGBoost boosting-round selection |
| Familiar development | 14 | 504 | Two independent shifts from each of seven shared legacy regimes |
| Unseen development | 9 | 324 | Three independent shifts from each of three unseen regimes |
| Reserved final holdout | 32 | Unbuilt | Fresh seeds and dates for later model selection |

Generation and model seeds were `(25017, 171)` and `(25031, 313)`. Replications have disjoint dates.
Training, stopping, familiar, unseen, and final partitions are assigned in temporal order before
constructing windows. Every Phase 2.5 partition uses freshly assigned shifts. All fits and
comparisons use the same development origins within each block. The grid
uses ten-minute steps from opening, so each scored horizon covers the following five minutes and
half of service lies between scored horizons. Metrics aggregate bucket cells or five-minute windows
as indicated. The complete shift is the unit for paired comparisons and bootstrap resampling.

Phase 2 research used exact RBF SVR with `C=2`, `gamma=scale`, `epsilon=0.1`, a 128 MB cache, and a
cap of 160 origin samples. Its feature scaler was fitted after pooling 70 scalar rows per origin.
Phase 2.5 retains the same objective, feature scaler and C/gamma settings. Epsilon is in counts per
30-second bucket because targets are unscaled. The matched budget uses 56 fitted origins for each
learner. The practical budgets use 500/2,000 for the forest, 56/84 for SVR, and 400/1,600 for XGBoost
at the small/large scale. These are respectively 500/2,000 native forest rows, 3,920/5,880 SVR
rows, and 28,000/112,000 XGBoost rows. Every SVR and XGBoost origin contributes all ten horizons
and seven demand channels. The forest uses 48 trees, maximum depth 9 and one worker. XGBoost
uses one worker and at most 80 rounds with ten-round early stopping. Rolling average fits no rows.
Sampling represents every shift if the budget permits and otherwise every regime, then fills
remaining slots uniformly without replacement. Origin hashes verify equivalent fitted origins in
the matched comparison, epsilon sweep, and retrained feature ablations.

## Scoring

The primary score is mean Poisson deviance over all 30-second ticket and drink-family target
cells. Each cell's contribution is twice its Poisson negative log likelihood minus twice the
saturated-model loss for the same observed count. With observed `y` and floored mean `m`, use
`2 * (m - y + y * log(y / m))`, taking the log term as zero for `y = 0`. The floor is `1e-9` for
every cell, including observed zeros. The scorer reports the fraction below the floor. It rejects
nonfinite or negative served counts. MAE, RMSE, and signed bias use served estimates without the
Poisson floor. Bias is estimate minus observation. Five-minute MAE sums across horizons within
each ticket or family channel before scoring. The report also scores the combined drink total.

The evaluator records raw signed values, the effect of nonnegative clipping alone, and served
values after output masking. Near zero means absolute count at most `0.01`. The distribution
diagnostics include quantiles, negative magnitudes, and conditional errors on zero and nonzero
targets. The busy slice uses at least five realized tickets in the forecast horizon. The surge
slice includes any overlap with a private arrival-surge interval, so later demand caused by
seating and order delays can occur outside that slice. Both slices use realized labels offline.
The historical diagnostic pools unique observed training target buckets by UTC half-hour of the
bucket end and shrinks each mean toward the overall channel mean with 20 pseudo-buckets. The
always-zero reference forecasts zero for every channel.

Reported confidence intervals are the 2.5th and 97.5th percentiles of 2,000 resamples of paired
whole shifts within each generation block. The estimate weights blocks equally. Intervals
describe evaluation-shift uncertainty conditional on the fitted models and chosen regime mix.
With two seed pairs they give little information about training-pool variability. Fit time
includes preprocessing and fitting. Single-origin latency includes model input preparation,
inference and contract construction. It excludes feature replay and scoring. Artifact sizes are
compressed file sizes.

## Quantity, diversity, and classical rankings

Each cell gives familiar / unseen mean Poisson deviance. Lower scores are better. The rolling
average scored **2.134 / 2.445** across all conditions and both budgets.

| Fit budget | Condition | Random Forest | Exact SVR | XGBoost |
| --- | --- | ---: | ---: | ---: |
| Matched | A | 0.849 / 0.934 | 0.863 / 0.975 | 0.743 / 0.815 |
| Matched | B | 0.889 / 0.955 | 0.801 / 0.894 | 0.704 / 0.791 |
| Matched | C | 0.860 / 0.944 | 0.770 / 0.879 | 0.708 / 0.782 |
| Matched | D | 0.824 / 0.910 | 0.862 / 0.955 | 0.731 / 0.816 |
| Practical | A | 0.692 / 0.778 | 0.863 / 0.975 | 0.670 / 0.752 |
| Practical | B | 0.694 / 0.777 | 0.801 / 0.894 | 0.675 / 0.753 |
| Practical | C | 0.676 / 0.761 | 0.789 / 0.886 | 0.665 / 0.745 |
| Practical | D | 0.678 / 0.757 | 0.831 / 0.918 | 0.668 / 0.747 |

Quantity averages `C − A` and `D − B`. Diversity averages `B − A` and `D − C`. The interaction
is `(D − C) − (B − A)`. These paired changes use the all-cell Poisson score. Parentheses give
the 95% whole-shift bootstrap interval. Intervals that contain zero are compatible with either
direction at the observed evaluation scale.

| Budget | Development | Model | Quantity | Diversity | Interaction |
| --- | --- | --- | ---: | ---: | ---: |
| Matched | Familiar | Random Forest | −0.027 (−0.048, −0.008) | +0.002 (−0.024, +0.029) | −0.075 (−0.112, −0.040) |
| Matched | Familiar | SVR | −0.016 (−0.040, +0.007) | +0.015 (−0.003, +0.033) | +0.154 (+0.097, +0.217) |
| Matched | Familiar | XGBoost | −0.004 (−0.014, +0.005) | −0.008 (−0.018, +0.002) | +0.063 (+0.036, +0.093) |
| Matched | Unseen | Random Forest | −0.018 (−0.046, +0.008) | −0.006 (−0.033, +0.020) | −0.054 (−0.094, −0.011) |
| Matched | Unseen | SVR | −0.018 (−0.041, +0.004) | −0.003 (−0.028, +0.021) | +0.157 (+0.093, +0.229) |
| Matched | Unseen | XGBoost | −0.004 (−0.016, +0.009) | +0.006 (−0.010, +0.021) | +0.058 (+0.030, +0.085) |
| Practical | Familiar | Random Forest | −0.016 (−0.021, −0.011) | +0.001 (−0.002, +0.005) | −0.001 (−0.006, +0.004) |
| Practical | Familiar | SVR | −0.022 (−0.045, 0.000) | −0.010 (−0.027, +0.008) | +0.103 (+0.060, +0.148) |
| Practical | Familiar | XGBoost | −0.006 (−0.009, −0.003) | +0.004 (+0.001, +0.007) | −0.001 (−0.005, +0.003) |
| Practical | Unseen | Random Forest | −0.019 (−0.026, −0.012) | −0.003 (−0.007, +0.003) | −0.004 (−0.012, +0.003) |
| Practical | Unseen | SVR | −0.033 (−0.056, −0.011) | −0.025 (−0.048, −0.002) | +0.112 (+0.064, +0.167) |
| Practical | Unseen | XGBoost | −0.006 (−0.010, −0.003) | +0.001 (−0.002, +0.004) | 0.000 (−0.005, +0.005) |

Under practical budgets, more shifts and fitted origins reduced deviance for both tree models.
Expanded diversity gave no consistent gain across learners. SVR improved with diversity in the
100-shift comparison on unseen regimes (0.975 to 0.894), then worsened in the 400-shift comparison
(0.886 to 0.918), even though the average diversity contrast favored expansion. Retaining only 56
training origins in the matched comparison makes the result sensitive to which origins represent
each regime. The interaction intervals quantify paired evaluation variability under the fitted
models. More training resamples would help determine how much of each interaction replicates.

| D practical model | Ticket deviance | Ticket MAE / 30 s | Ticket RMSE / 30 s | Ticket MAE / 5 min | Family MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rolling average | 1.628 / 1.571 | 0.399 / 0.434 | 0.578 / 0.617 | 1.864 / 1.926 | 1.524 / 1.665 | +0.015 / −0.216 |
| Random Forest | 0.773 / 0.843 | 0.413 / 0.441 | 0.554 / 0.597 | 1.503 / 1.605 | 1.251 / 1.340 | +0.068 / −0.218 |
| Exact SVR | 1.043 / 1.209 | 0.359 / 0.387 | 0.595 / 0.644 | 2.044 / 2.303 | 1.332 / 1.437 | −1.581 / −1.950 |
| XGBoost | 0.760 / 0.841 | 0.398 / 0.429 | 0.551 / 0.597 | 1.397 / 1.561 | 1.255 / 1.343 | −0.133 / −0.447 |

XGBoost had the lowest all-cell deviance in every matched and practical comparison of the four
classical providers. In D practical, XGBoost also led cumulative ticket MAE and Random Forest led
cumulative family MAE by a small margin. Exact SVR led 30-second ticket MAE on both partitions in
that condition. It underpredicted cumulative tickets and total drinks. In D practical, XGBoost
minus Random Forest deviance was −0.009 (95% CI −0.014 to −0.005) on familiar shifts and −0.010
(−0.018 to −0.003) on unseen shifts. Five-minute ticket MAE differences were −0.106 (−0.137 to
−0.075) and −0.044 (−0.085 to −0.003). `summary.json` and the run reports contain per-seed scores,
rankings for all four conditions, and paired differences against rolling average.

| D practical model | Fit time (s) | Familiar p50 / p95 (ms) | Unseen p50 / p95 (ms) | Model (KiB) |
| --- | ---: | ---: | ---: | ---: |
| Rolling average | 0.00 | 0.14 / 0.24 | 0.11 / 0.19 | — |
| Random Forest | 5.02 | 10.25 / 13.83 | 9.64 / 11.69 | 987.6 |
| Exact SVR | 2.29 | 31.23 / 38.43 | 32.67 / 38.89 | 69.1 |
| XGBoost | 7.08 | 1.64 / 2.26 | 1.86 / 2.28 | 70.0 |

Timing is the mean across the seed blocks on one 12-logical-core Windows host. Some fits ran
alongside tests or the separately bounded SVR sweep. Treat the measured latency as a local
comparison. Exact SVR's small serialized artifact coexisted with the slowest single-origin
inference. Its runtime depends on the number of support vectors evaluated for each scalar output.
The environment used Python 3.12.3, NumPy 2.5.5, scikit-learn 1.9.1, XGBoost 3.4.1, and joblib
1.6.0. The primary pass took about 17 minutes, with the joint SVR grid running for part of that
time in a separate process. The full workflow resumed from all 86 cached run reports without
rewriting any of them. The study kept 80 fitted-model artifacts locally.

## Exact SVR sensitivity and sparsity

The sweep used the same 56 D training origins per seed, scaler procedure, `C=2`, `gamma=scale`,
and evaluation grid. The existing epsilon is `0.10`. Scores and inference latency give familiar /
unseen values. Fit time is the mean over two seeds and support vectors give the range.

| Epsilon | All-cell deviance | Ticket MAE / 30 s | Ticket RMSE / 30 s | Ticket MAE / 5 min | Family MAE / 5 min | Ticket bias / 5 min | Support vectors | Fit (s) | Inference p95 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.00 | 2.748 / 3.234 | 0.316 / 0.350 | 0.629 / 0.679 | 2.606 / 2.905 | 1.347 / 1.538 | −2.513 / −2.834 | 2,998–3,072 | 2.78 | 63.28 / 58.45 |
| 0.01 | 1.761 / 2.111 | 0.319 / 0.353 | 0.626 / 0.675 | 2.554 / 2.850 | 1.343 / 1.530 | −2.439 / −2.760 | 1,416–1,475 | 1.29 | 29.78 / 29.53 |
| 0.05 | 1.086 / 1.259 | 0.336 / 0.367 | 0.614 / 0.664 | 2.371 / 2.640 | 1.341 / 1.491 | −2.120 / −2.447 | 1,206–1,268 | 0.92 | 24.06 / 22.02 |
| 0.10 | 0.862 / 0.955 | 0.359 / 0.388 | 0.602 / 0.650 | 2.164 / 2.390 | 1.349 / 1.446 | −1.688 / −2.014 | 1,129–1,211 | 0.89 | 24.38 / 25.98 |
| 0.25 | 0.806 / 0.863 | 0.433 / 0.456 | 0.581 / 0.622 | 1.964 / 2.044 | 1.855 / 1.840 | −0.295 / −0.621 | 1,093–1,184 | 0.87 | 24.21 / 24.06 |
| 0.50 | 1.086 / 1.113 | 0.554 / 0.566 | 0.616 / 0.642 | 2.867 / 2.740 | 3.751 / 3.641 | +1.974 / +1.638 | 841–908 | 0.74 | 17.96 / 19.14 |

| D diagnostic baseline | All-cell deviance | Ticket MAE / 30 s | Ticket MAE / 5 min | Family MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always zero | 6.514 / 7.374 | 0.300 / 0.333 | 3.001 / 3.335 | 1.376 / 1.565 | −3.001 / −3.335 |
| Training-only historical mean | 0.708 / 0.776 | 0.439 / 0.462 | 1.784 / 1.831 | 1.395 / 1.445 | +0.248 / −0.086 |

Epsilon zero gave the lowest ticket bucket MAE among sweep settings, and always zero scored even
lower. Both missed much of the expected cumulative demand. Epsilon 0.25 reduced both Poisson
deviance and cumulative ticket bias relative to the configured 0.10, although its cumulative
family MAE increased. Epsilon 0.50 overforecast cumulative tickets. The historical mean beat all
tested SVR settings on primary deviance and cumulative ticket MAE. SVR did improve substantially
over always zero in deviance, which shows that the fitted forecasts captured some demand signal
beyond the zero-heavy marginal distribution. These results support the sparse-target hypothesis
for these fits. Model capacity, pooling, and origin selection can also affect the predictions.

The first replication's bias improvement motivated a bounded follow-up at epsilon 0.25. The two
gamma values are RBF coefficients in standardized feature units. Both development partitions
remained in the study, so the grid is exploratory.

| C | Gamma | All-cell deviance | Ticket MAE / 5 min |
| ---: | ---: | ---: | ---: |
| 2.0 | `scale` | 0.806 / 0.863 | 1.964 / 2.044 |
| 0.5 | 0.004 | 0.819 / 0.874 | 2.023 / 2.097 |
| 0.5 | 0.040 | 0.817 / 0.872 | 2.020 / 2.102 |
| 4.0 | 0.004 | 0.815 / 0.874 | 1.920 / 1.981 |
| 4.0 | 0.040 | 0.799 / 0.867 | 1.972 / 2.077 |

The grid shifted scores modestly relative to changing epsilon. The setting with the lowest
familiar deviance scored slightly worse on unseen deviance than the default C/gamma at the
same epsilon. The historical mean remained ahead on deviance on both partitions.

### Raw estimates and postprocessing

The mean realized count was 0.300 / 0.333 tickets per bucket, with 75.5% / 73.4% zero buckets.
The table gives 30-second ticket diagnostics. Quantiles are averages of the two seed-specific
quantiles. Values outside the table, including raw and served cumulative distributions for all
channels, are in the per-run JSON.

| Series | Mean | Zero | Near zero | Raw negative | p10 / p50 / p90, familiar | p10 / p50 / p90, unseen |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Observed | 0.300 / 0.333 | 75.5% / 73.4% | 75.5% / 73.4% | — | 0 / 0 / 1 | 0 / 0 / 1 |
| Epsilon 0.00, raw | 0.042 / 0.042 | 0% / 0% | 21.4% / 16.3% | 30.6% / 30.6% | −0.023 / 0.022 / 0.143 | −0.030 / 0.024 / 0.143 |
| Epsilon 0.00, served | 0.049 / 0.050 | 30.6% / 30.6% | 40.3% / 39.2% | — | 0 / 0.022 / 0.143 | 0 / 0.024 / 0.143 |
| Epsilon 0.10, raw | 0.131 / 0.132 | 0% / 0% | 0.35% / 0.52% | 0.36% / 0.42% | 0.067 / 0.112 / 0.226 | 0.059 / 0.112 / 0.233 |
| Epsilon 0.10, served | 0.131 / 0.132 | 0.36% / 0.42% | 0.51% / 0.79% | — | 0.067 / 0.112 / 0.226 | 0.059 / 0.112 / 0.233 |
| Epsilon 0.25, served | 0.271 / 0.271 | 0% / 0% | 0% / 0% | — | 0.219 / 0.257 / 0.340 | 0.216 / 0.257 / 0.348 |

At epsilon zero, 33.7% / 35.5% of raw estimates across all channels were negative. The mean
negative magnitude was about 0.004–0.007 counts by seed and partition and the largest correction
was 0.141. At epsilon 0.10, 0.75% / 0.82% were negative, with typical negative magnitude
0.022–0.031 and a maximum of 0.188. The scoring floor applied to 34.2% / 35.8% of served cells at
epsilon zero, 1.45% / 1.52% at 0.10, and about 0.72% / 0.71% at 0.25. The latter comes primarily
from outputs with zero fitted counts. Clipping raised the epsilon-zero five-minute ticket mean
from 0.422 / 0.422 to 0.488 / 0.501, against observed means of 3.001 / 3.335. At 0.10 the served
means were 1.313 / 1.321. At 0.25 they were 2.706 / 2.714.

At epsilon zero the served ticket MAE was 0.043 / 0.045 on observed-zero buckets and 1.158 / 1.191
on positive buckets, where mean errors were negative. At epsilon 0.25 those MAEs were 0.267 /
0.268 and 0.944 / 0.974. Moving the forecast mass upward traded accuracy on zeros for smaller
misses on positives. The high-demand tail was compressed even after the mean improved.

| Five-minute ticket bias slice | Familiar / unseen origins | Epsilon 0.00 | Epsilon 0.10 | Epsilon 0.25 |
| --- | ---: | ---: | ---: | ---: |
| Five or more observed tickets | 240 / 179 | −6.005 / −6.201 | −5.218 / −5.390 | −3.948 / −4.100 |
| Arrival surge overlap | 19 / 83 | −4.813 / −5.895 | −4.106 / −5.102 | −2.794 / −3.859 |
| Outside arrival surge | 989 / 565 | −2.469 / −2.385 | −1.642 / −1.560 | −0.247 / −0.145 |

## Retrained reservation and seating ablations

All ablations used D practical. The fitted origin hashes and evaluation origins match the full
feature fits. Booking features are counts and covers scheduled for each future bucket. Seating
features are feed availability and recently observed seated covers. Each entry shows all-cell
Poisson deviance after feature removal minus deviance with all features. Positive values favor
retaining the removed features. Aggregate intervals are 95% paired whole-shift intervals.

| Model | Removed | Familiar change (95% CI) | Unseen change (95% CI) |
| --- | --- | ---: | ---: |
| Random Forest | Bookings | +0.010 (+0.006, +0.015) | +0.003 (−0.003, +0.008) |
| Random Forest | Seating | +0.024 (+0.018, +0.030) | +0.020 (+0.011, +0.028) |
| Random Forest | Both | +0.034 (+0.027, +0.040) | +0.022 (+0.013, +0.031) |
| Exact SVR | Bookings | −0.033 (−0.059, −0.005) | −0.026 (−0.059, +0.009) |
| Exact SVR | Seating | +0.020 (+0.009, +0.031) | +0.024 (+0.012, +0.035) |
| Exact SVR | Both | +0.007 (−0.024, +0.043) | +0.029 (−0.011, +0.066) |
| XGBoost | Bookings | +0.008 (+0.005, +0.011) | ~0.000 (−0.005, +0.003) |
| XGBoost | Seating | +0.021 (+0.016, +0.025) | +0.018 (+0.013, +0.022) |
| XGBoost | Both | +0.031 (+0.025, +0.037) | +0.018 (+0.011, +0.024) |

| Model | Booking removal on familiar reservation-heavy Friday | Familiar busy Saturday | Unseen delayed booked service | Unseen late walk-in wave |
| --- | ---: | ---: | ---: | ---: |
| Random Forest | +0.025 | +0.005 | −0.002 | +0.010 |
| Exact SVR | −0.117 | −0.052 | −0.015 | +0.033 |
| XGBoost | +0.017 | +0.002 | −0.002 | +0.005 |

Removing seating worsened all three learners on both development partitions. Booking features
helped the tree models more on familiar reservation-heavy Friday than on busy Saturday. On
delayed booked service, the tree differences for bookings alone were slightly negative, while
removing seating worsened deviance by 0.030 for Random Forest and 0.022 for XGBoost. This pattern
suggests that planned arrivals were less useful when the unseen regime weakened their timing,
though the individual regime estimates use only four to six shifts. The SVR ablation changed
which inputs its feature scaler and RBF distances use, and its booking result differed from the
tree models. These are comparisons of predictive performance under retraining. Causal effects
would require a different study design.

## Implications for LSTM development

- Train and validate a direct ten-horizon expected-count model with a positive mean head and a
  Poisson loss. Keep cumulative ticket and family MAE, signed bias, and busy-period errors next to
  the primary score. The always-zero and SVR results show how bucket MAE can favor small forecasts
  under sparsity.
- Compare against historical mean and both tree models on the same observed inputs and origins.
  Carry forward retrained booking and seating ablations. Include feed availability and history
  coverage explicitly when constructing sequence inputs.
- Repeat training with more independent generation and model seeds. Increase time coverage to
  test sensitivity to the ten-minute origin grid, while keeping full shifts as the experimental
  unit. Use out-of-regime validation to check whether a gain depends on generator assumptions or
  a particular service pattern.
- Use the reserved final assignments after model and metric choices are fixed. Calibrate and
  validate separately if restaurant observations become available. Keep development comparisons
  as research benchmarks for any later production selection.

## Engineering verification

Ruff and the format check passed. The smoke preset completed end to end, and replaying the full
study reused all 86 run reports. The final isolated pytest suite passed all 405 tests in 36.57 s.
It emitted one Starlette deprecation warning from the existing TestClient dependency.

The existing API test `test_native_milp_selection_commits_through_fastapi` expects a MILP plan
within a planning budget of 0.5 seconds and 12 work units. A full pytest run concurrent with
forecast fitting produced 401 passes and one failure with `initial` as the selected source. An
individual rerun passed. A separate invocation with planning diagnostics reported 0.045 s
overall and 0.042 s in the MILP stage. The shared deadline applies across model preparation,
solving, and validation. The failing assertion records the selected source, so the exact exhausted
stage in that run is unknown. Run timing-sensitive integration tests separately from the benchmark
for the release check.
