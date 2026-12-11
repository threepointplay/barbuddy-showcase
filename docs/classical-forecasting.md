# Classical demand forecasting experiments

Random Forest, support vector regression (SVR), and XGBoost estimate the same five-minute demand as
the rolling-average provider. Each produces ten ordered 30-second buckets of expected ticket and
drink-family counts through `DemandForecast`. These experiments use synthetic restaurant shifts.
Real-world accuracy and operational benefit require separate evaluation.

The [Phase 2.5 study](forecasting-phase25.md) expands the training distributions, separates
familiar and unseen development shifts, and compares models with a common Poisson score. The
Phase 2 test results below have already been examined.

## Reproduce an experiment

Install the optional training dependencies from the repository root. The rolling average, scheduler,
and application run independently of those dependencies.

```text
python -m pip install -e ".[forecasting]"
python examples/forecast_experiment.py eda --preset research
python examples/forecast_experiment.py validation --preset smoke
python examples/forecast_experiment.py validation --preset research
python examples/forecast_experiment.py test --preset research
```

Run `eda` and `validation` while developing features or settings. Run `test` once those choices are
fixed. Both comparison stages fit from scratch using the same training and validation assignments.
During validation runs the test windows are never built. The harness fits all candidates before it
scores the requested partition. It records the ordered evaluation-origin digest and verifies it for
paired comparisons.

| Preset   | Shift counts train / validation / test | Origin interval | Available origins train / validation / test |
| -------- | -------------------------------------- | --------------- | ------------------------------------------- |
| Smoke    | 6 / 2 / 2                              | 300 s           | 432 / 144 / 144                             |
| Research | 18 / 5 / 5                             | 120 s           | 3,204 / 890 / 890                           |

Both use seed 42, six-hour shifts starting November 2, 2026, and chronological partitions of raw
shifts before window creation. The experiment shuffles each rotation of known profiles with a seeded
RNG to avoid tying profiles to weekdays. `unexpected-walk-in-surge` occurs only in the test suffix
by default. Use `--shifts`, `--origin-step-seconds`, `--seed`, `--start-date`, split fractions,
`--hold-out`, or `--no-holdout` for other configurations. The comparison output records the split
and evaluation origins.

The CLI writes `report.json`, `report.md`, and fitted models under
`artifacts/forecasting/<preset>/<stage>/` by default. `--output` selects a different location.
`--model-config` accepts a JSON object keyed by model ID. For example, use
`{"random-forest": {"criterion": "poisson"}, "svr": {"origin_limit": 120}, "xgboost": {"early_stopping_rounds": 8}}`.
`--feature-groups calendar pos` is a validation-stage ablation that excludes reservation and seating
features from the three learners. `reservations`, `calendar`, and `pos` can be used individually or
together. The rolling-average reference always uses its own recent-POS inputs.

## Training data analysis

The research training partition contains 18 shifts, 3,204 origins, 94 features per origin, and 70
target values per origin, for 224,280 labeled cells. The pooled layout has 107 features per scalar
row. Storing the complete training features and labels as float32 takes 2.00 MiB in the native
layout or 92.40 MiB in the pooled layout. These sizes exclude estimator state and working copies.

| Training POS series over disjoint 30-second intervals |  Mean | Variance | Variance / mean | Zero fraction |
| ----------------------------------------------------- | ----: | -------: | --------------: | ------------: |
| Tickets                                               | 0.325 |    0.368 |           1.134 |         73.6% |
| Total drinks                                          | 0.894 |    3.584 |           4.009 |         73.6% |

Each drink family has 89.4–91.7% zero target cells. The sample averages roughly 50 tickets per quiet
shift and 353 per busy shift. Half-hour rates peak around 19:30 at 0.512 tickets per 30 seconds,
against 0.086 at opening. Weekday summaries still mix several profiles and a small number of shifts.
At a 30-second lag, ticket autocorrelation is 0.113 and falls to 0.061 after subtracting the
training half-hour means within each shift's time series. Pairings never cross shifts.

Of 1,495 bookings, 1,220 seated, 141 were no-shows, and 134 were cancelled. Median
scheduled-to-seated delay was zero, with a 95th percentile of about 17 minutes. Median
seating-to-first-order delays were 106.5 seconds for reserved parties and 125.2 seconds for
walk-ins. The generator records exact party-to-order linkage for offline analysis. It exposes none
of that linkage in predictor inputs.

Recent ticket counts, recent seated covers, and upcoming reserved covers have training correlations
of 0.529, 0.577, and 0.428 with the next five-minute ticket total. These marginal correlations show
predictive signal alongside substantial variation. Shared service patterns and synthetic ordering
rules contribute to them. The training matrix contained no NaNs or infinities. All shifts had
seating feeds, and 54 origins had partial five-minute POS history. The feature pipeline records
elapsed history exposure and seating feed availability explicitly. The EDA command includes exact
histograms, data-integrity counts, individual shift totals, calendar patterns, and raw and detrended
lags in its reports.

## Model formulations

`TabularSchema` builds one row per origin from the Phase 1 feature frame plus known future local
clock encodings. Its target matrix is ordered by bucket, then tickets followed by drink families in
the forecast contract's lexical order. With this catalog the native matrices have shapes `(N, 94)`
and `(N, 70)`. The pooled matrices have shapes `(70N, 107)` and `(70N,)`. Each pooled row includes
the same origin features, the horizon fraction, a one-hot demand channel, and the selected horizon's
reservation counts, reserved covers, open seconds, and clock features. The duplicated
horizon-specific values give the scalar model direct access to information present in the forest's
wide row. Both layouts forecast directly and weight their count targets uniformly.

| Model         | Research configuration                                                                                                                                                                            | Smoke differences                                               |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| Random Forest | 80 trees, max depth 9, min leaf 5, feature fraction 0.8, squared error or Poisson, 2 workers, 5,000-origin cap                                                                                    | 30 trees, depth 6, 500-origin cap                               |
| Exact SVR     | RBF kernel, C 2, epsilon 0.1, gamma `scale`, 128 MB kernel cache, 160-origin cap                                                                                                                  | 64-origin cap                                                   |
| XGBoost       | 110 rounds, learning rate 0.08, depth 5, min child weight 4, row and column subsample 0.85, L1 0 and L2 2, 10-round early stopping, 2 CPU threads, caps of 2,000 train and 384 validation origins | 45 rounds, depth 4, caps of 200 train and 80 validation origins |

Random Forest fits a single native multi-output forest. Each leaf estimates the mean vector of the
training targets there, and the forest averages those vectors. Squared-error splitting reduces
within-leaf squared loss. The Poisson option uses count deviance. Both drop all-zero columns before
fitting. Sparse positive targets constrain which Poisson splits are useful. The forest uses the
configured number of workers for training and one thread for single-origin inference. The reported
feature importance is averaged impurity decrease.
[RandomForestRegressor documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html)

SVR uses an exact RBF kernel by default. The loss is zero within epsilon of the target and grows
linearly with absolute error outside that band. The kernel is `exp(-gamma * squared_distance)` on
scaled features. Its `StandardScaler` is fitted only on sampled training rows. Sampling operates on
complete origins, keeps all 70 targets for each selected origin, and represents every training shift
when the budget permits, otherwise every training profile. Bounded sampling is important because
exact kernel SVR training grows faster than quadratically in row count.
[SVR documentation](https://scikit-learn.org/stable/modules/generated/sklearn.svm.SVR.html)

XGBoost fits one CPU histogram-tree model with a log-link Poisson objective. If the model score is
`f`, the estimated mean is `mu = exp(f)` and the per-row loss is `mu - y * log(mu)`, up to a
target-only constant. Early stopping uses Poisson negative log likelihood on a separate,
deterministically sampled validation partition. It predicts the entire horizon and channel grid in
one batch call. The reported feature importance is normalized average gain. Impurity and gain
rankings describe how the fitted trees split. Correlated features can share or suppress importance.
[XGBoost parameters](https://xgboost.readthedocs.io/en/stable/parameter.html) ·
[Estimator interface and early stopping](https://xgboost.readthedocs.io/en/stable/python/sklearn_estimator.html)

All trained models reject nonfinite estimates, clip negatives to zero, and report the clipping
frequency. Outputs with zero fitted counts and wholly closed buckets return zero. An all-zero
training target produces a constant-zero forecast. The benchmark uses full in-service horizons, so
performance on partly open buckets is unmeasured. Models are saved as compressed local joblib
artifacts with schema, feature groups, settings, estimator state, and dependency versions. Load
trusted files with `ClassicalProvider.load(path)` in the matching dependency environment.

## Evaluation and interpretation

All models use the same held-out origins. Reports provide MAE, RMSE, mean Poisson deviance, and
signed bias (prediction minus actual) by bucket, horizon, drink family, profile, and shift. They
also score five-minute cumulative ticket and drink totals. Paired shift differences compare each
candidate's MAE with the rolling average on the same shift and average those differences with equal
weight per shift.

The evaluator floors the forecast mean at `1e-9` for all cells in Poisson deviance. It reports the
fraction of means below that floor. The historical Phase 2 results below applied the same floor
only to cells with positive realized counts. MAE, RMSE, and bias use forecast counts directly.
Cumulative errors sum predictions and observations before scoring. Inference latency is for one origin and includes feature-matrix
preparation and forecast construction. Observation replay and metric calculations sit outside that
timing.

The bounded validation comparison for Random Forest varied only its criterion. On the 890 research
validation origins, ticket RMSE per 30-second bucket was 0.4613 with squared error and 0.4628 with
Poisson. Squared error was retained. SVR settings were fixed. XGBoost used validation only to select
its boosting round. To reproduce the forest comparison, rerun `validation --preset research` with
`--model-config` pointing to a file containing `{"random-forest": {"criterion": "poisson"}}`.

## Measured research results

These results cover 890 identical origins across five synthetic test shifts. The walk-in surge
profile was held out from training and validation. The run used Python 3.12.3, NumPy 2.5.5,
scikit-learn 1.9.1, XGBoost 3.4.1, and joblib 1.6.0 on Windows with CPU estimators.

| Model           | Ticket MAE / 30 s | Ticket RMSE / 30 s | Ticket deviance | Ticket bias / 30 s | Family MAE / 30 s | Ticket MAE / 5 min | Total drink MAE / 5 min |
| --------------- | ----------------: | -----------------: | --------------: | -----------------: | ----------------: | -----------------: | ----------------------: |
| Rolling average |            0.4555 |             0.6526 |          1.5165 |            −0.0044 |            0.2882 |             2.0101 |                  6.4037 |
| Random Forest   |            0.4609 |             0.6321 |          0.8444 |            −0.0296 |            0.2857 |             1.6521 |                  4.7180 |
| Exact SVR       |            0.4199 |             0.6845 |          1.0918 |            −0.2094 |            0.2458 |             2.4711 |                  7.1236 |
| XGBoost         |            0.4437 |             0.6326 |          0.8456 |            −0.0616 |            0.2800 |             1.6174 |                  4.6726 |

| Model           | Fitted origins | Estimator rows | Fit time (s) | Inference p50 / p95 (ms) | Raw negative cells | Artifact (KiB) |
| --------------- | -------------: | -------------: | -----------: | -----------------------: | -----------------: | -------------: |
| Rolling average |              0 |              0 |         0.00 |              0.12 / 0.23 |               0.0% |            n/a |
| Random Forest   |          3,204 |          3,204 |        10.02 |            10.23 / 14.47 |               0.0% |        2,475.4 |
| Exact SVR       |            160 |         11,200 |         7.33 |            53.70 / 68.73 |               1.8% |          137.2 |
| XGBoost         |          2,000 |        140,000 |         8.03 |              1.69 / 1.92 |               0.0% |           92.5 |

XGBoost used 384 validation origins (26,880 scalar rows) and reached its cap of 110 boosting rounds.
SVR had the lowest 30-second ticket and family MAE and underpredicted the five-minute totals.
XGBoost had the lowest five-minute ticket and total-drink MAE on this split. The equal-weight
per-shift five-minute ticket MAE differences against the rolling average were −0.358 for Random
Forest, +0.461 for SVR, and −0.393 for XGBoost. On the one unexpected walk-in surge shift, bucket
ticket MAE was 0.327 for the rolling average, 0.355 for Random Forest, 0.302 for SVR, and 0.327 for
XGBoost. Full disaggregated scores are available in the generated JSON report.

This comparison uses one seed, overlapping forecast windows, and one sample of the held-out surge.
Timing is specific to this host. Repeat the experiment across seeds and held-out shifts and use
validation-stage ablations to measure reservation value before choosing a candidate for more
expensive experiments.

## Adding sequence models

Implement a provider that consumes `FeatureFrame` and returns `DemandForecast`. Wrap training in an
`experiment.Candidate` with a callable accepting the existing training and validation shift tuples
and returning a `FittedCandidate`. LSTM or TFT adapters can derive tensors from
`FeatureFrame.history`, `recent`, and `upcoming`, and reuse the same target order, artifact
reporting, measures, and evaluation partitions. Fit scalers and encoders in the training callable
before applying them to validation. The optimizer integration remains a separate experiment.
