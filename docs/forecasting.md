# Demand forecasting architecture

BarBuddy estimates near-term arrivals for operational planning research. At each observation cutoff it returns the expected number of tickets and drinks by family for ten consecutive 30-second buckets. These fractional counts describe arrivals over the next five minutes. The live application continues to schedule confirmed work, and the simulator can pass a forecast to advisory resource scoring.

![Forecast inputs, inference, expected counts and resource projection](../assets/diagrams/forecasting-pipeline.svg)

## From observations to features

The canonical observation types represent POS reports, service windows, reservation updates, seating events, and reporting gaps. An immutable snapshot keeps records visible by their **report time** at the cutoff. A scheduled reservation can already be known at the cutoff even when its service time is later. Actual future seating, late POS reports, and booking changes first reported after the cutoff are unavailable to inference.

Recent ticket and drink-family counts, lagged windows and coverage, observed seating, weekday and local clock, and known future booking and service exposure become model inputs. History starts over at each independent shift. Coverage distinguishes a true zero from an unobserved interval. Training targets use future realized arrivals in right-closed intervals within the same shift, with incomplete target windows excluded. Research uses modeled demand. Empirical data interchange is documented in the implementation for later venue validation.

## Implemented forecasting methods

| Family | Methods | Implementation |
| --- | --- | --- |
| Historical baselines | Rolling average, time-of-day historical mean, contextual historical mean | The rolling provider uses recent observed counts and exposure. The time-of-day mean pools training buckets by clock. The contextual method additionally conditions on weekend and observed seating, including a missing-feed group. |
| Statistical models | SARIMAX, additive Holt–Winters, TSB | SARIMAX shares fitted coefficients across shifts with independent error states. Holt–Winters fits a contiguous daily calendar series and allocates daily counts across service hours. TSB separately updates demand occurrence and positive size for intermittent counts. |
| Classical ML | Random Forest, exact RBF Support Vector Regression, XGBoost | Random Forest takes native multi-output target vectors. SVR and XGBoost use pooled scalar rows keyed by horizon and channel. SVR scales inputs. XGBoost uses a Poisson objective. |
| Deep learning | Tabular MLP, flattened-history MLP, LSTM, Temporal Fusion Transformer | The MLP controls separate engineered features from flattened sequential history. LSTM encodes recent history and predicts all horizons directly with known future features. TFT adds variable selection and causal temporal attention through PyTorch Forecasting. |
| Ensemble | XGBoost–LSTM blend | Combines component expected counts using a single weight selected on stopping data. |

That is **13 individual methods**, including two MLP controls, plus **one ensemble**. The always-zero diagnostic is counted separately. Model variants and blend weights share their method's entry.

## Training, inference and integration

Tabular and sequence adapters share the cutoff and ordered target schema. Sequence inputs separate observed history from decoder covariates known at the origin, with fit-only normalization for learned features. Neural heads output per-horizon log rates with Poisson negative log likelihood on raw counts. At inference, exponentiation returns nonnegative means and service exposure scales them as applicable. Regression providers apply model-specific transforms and enforce nonnegative outputs before constructing a forecast.

The immutable inference contract validates model identity, timestamps, bucket sequence, channel order, shape, and finite nonnegative values. Fitted classical and statistical models use joblib artifacts where applicable. PyTorch checkpoints preserve model state, configuration, and preprocessing. Research can resume completed fits and evaluations by matching fit signatures, ordered origins and target digests before reading cached predictions.

The deterministic resource projector turns expected family counts into advisory arrival workload. The offline scoring path falls back to the reactive heuristic when that input is unavailable or unsuitable. Observed operational events and atomic commitment govern the live state.

[Forecast contract](../src/barbuddy/forecasting/contract.py) · [Cutoff-aware observations](../src/barbuddy/forecasting/observations.py) · [Forecast evaluation](forecasting-benchmarks.md) · [Resource projection and predictive optimization](predictive-optimization.md) · [System architecture](architecture.md)

## Reproduce the research

The project includes its synthetic demand generator, classical experiment harness, factorial and neural runs, and the Phase 4 model and ensemble comparison. Each stage retains its original entry point and experiment outputs are generated locally. The earlier Phase 2 evaluation suffix was used in that study. Phase 4 scores the familiar and unseen development cohorts. The final synthetic assignment set is visible through the deterministic generator and remains unscored in the reported evaluation. [Synthetic data](synthetic-demand.md) · [Classical forecasting](classical-forecasting.md) · [Classical experiments](forecasting-phase25.md) · [Neural experiments](forecasting-phase3a.md) · [Phase 4 reproduction](forecasting-phase4.md)
