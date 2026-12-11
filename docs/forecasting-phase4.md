# Phase 4 forecasting architecture study

BarBuddy now has reproducible expected-count providers from the attention, ARIMA, exponential smoothing and intermittent-demand families. This study uses synthetic development data and a separate chronological fixture. Forecasts are advisory inputs. The 64 final assignments contributed only metadata to the audit.

## Reproduce and resume

Run from the repository root with Python 3.12 in the project environment.

```powershell
python -m pip install -e '.[forecasting-phase4,dev]'
python examples/forecast_phase25.py --smoke
python examples/forecast_phase3a.py --smoke
python examples/forecast_phase4.py --smoke --phase25 artifacts/forecasting/phase25-smoke --phase3a artifacts/forecasting/phase3a-smoke
python examples/forecast_phase25.py
python examples/forecast_phase3a.py
python examples/forecast_phase4.py
python examples/forecast_phase4.py --audit-only
```

Phase 4 reads the Phase 2.5 exact-SVR checkpoint and the Phase 3A Random Forest, XGBoost, LSTM and MLP checkpoints. Run the first two studies when those artifacts are absent. `--phase25` and `--phase3a` point to alternate checkpoint directories. `--coarse-only` produces the ten-minute comparison first. The default also scores the shortlist at 30-second spacing. `--output` sets a separate artifact directory and `--threads` defaults to two CPU threads.

Rerun the same command to resume. Fitted models are identified by their settings, partition assignments and checkpoint digests. Predictions added by Phase 4 carry the fit signature, ordered origin digest, target digest and prediction-file digest. `summary.json` contains the leaderboard, costs, relative improvements and paired results. `coarse-diagnostics.json` and `dense-diagnostics.json` include each model's individual family, horizon, shift, intensity, calibration and surge results. `tft.json`, `tft-learning-curves.csv`, `statistical.json`, `calendar.json` and `dataset-audit.json` preserve model selection, training, fixture and audit details. Artifacts stay in the ignored `artifacts/forecasting/` directory. Load checkpoints only from a trusted local source.

## Model definitions

**Temporal Fusion Transformer.** PyTorch Forecasting supplies variable selection, gated residual networks, an LSTM encoder and decoder, and causal temporal attention. The adapter uses Phase 3A's standardized, report-time historical features and origin-known decoder features. It packs the observed portion of the 60-bucket history and represents opening with a single zero row. The decoder receives service exposure, local clock, weekday at origin, pending reservation counts and covers, and horizon fraction. It receives no future realized inputs. The ten-by-seven output tensor contains one log-rate per horizon and target, with tickets first. Training targets remain raw counts. The loss is mean Poisson negative log likelihood `exp(z) − y*z` with the target-only term omitted. Inference exponentiates the same log-rates clipped to `[−20, 8]` and prorates by open seconds. The retained checkpoint minimizes validation Poisson deviance. The study used AdamW, batch size 64, one recurrent layer, four heads, 800 training origins and 252 stopping origins per fit. The four runs per seed varied hidden width (16 or 32), dropout (0.1 or 0.2), or learning rate (0.001 or 0.002), one setting at a time around the base. Each run had up to five epochs and patience three. A per-seed diagnostic origin records encoder and decoder variable-selection weights and attention by horizon. Those weights describe the fitted network and provide no causal attribution. [PyTorch Forecasting TFT API](https://pytorch-forecasting.readthedocs.io/en/latest/api/pytorch_forecasting.models.temporal_fusion_transformer.TemporalFusionTransformer.html)

**SARIMAX.** Fit one Gaussian regression with stationary ARMA errors per target. Coefficients are shared across independent training shifts through the sum of their Gaussian log likelihoods. Each shift starts with its own stationary error state. Training uses report-time counts on the service grid. Exogenous columns are an intercept, local clock sine/cosine, six weekday indicators, seating-feed availability, trailing-minute observed seated covers per ten covers, and scheduled covers per ten covers. Historical booked covers use updates visible at each bucket start. Future booked covers come from the origin snapshot, and already observed seating ages out after two buckets. The initial state for each prediction is stationary at the beginning of a replay of up to 60 current-shift buckets. Kalman updates skip unobserved counts and propagate the state, and all states reset between shifts. Negative Gaussian means are clipped to zero and scheduled exposure prorates the result. SciPy profiles the regression and variance by generalized least squares and searches AR/MA terms bounded to `[−0.98, 0.98]`. For fully observed shifts it uses a banded Cholesky factor after AR filtering. With gaps it uses the equivalent scalar innovation likelihood. This keeps the time-axis work linear for fixed model width, apart from the fixed-width least squares and bounded optimizer iterations. The original training EDA found ticket autocorrelation of 0.113 at 30 seconds and 0.061 after time-of-day adjustment, motivating a small order search. The study tried `(1,0,0)` and `(1,0,1)` on the first 24 D training shifts per seed with up to 60 optimization iterations per target. A failed fit falls back to the same exogenous regression with zero AR and MA terms, and the run records the status. The filter and likelihood were checked against statsmodels. [Training EDA](classical-forecasting.md#training-data-analysis) [statsmodels SARIMAX](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.sarimax.SARIMAX.html)

**Additive Holt–Winters hybrid.** Estimate daily ticket and category counts with additive trend and seven-day seasonality. It uses a single venue's latest contiguous run of at least 21 complete calendar days. An observed open day with zero demand is a valid zero and contributes open exposure. A known closed day contributes zero to the calendar totals and has no profile exposure. An unknown day breaks the fitting segment. Profile counts are allocated into 24 proportional service bins per weekday and shrunk with ten pseudo-counts toward the pooled profile. At inference the daily estimate is allocated using the service window of the requested date. The current shift scales each category by `(observed so far + 5)/(profile-expected over observed bins + 5)` with a range of `[0.25, 4]`. The denominator excludes missing intervals, and later demand is unavailable to the adjustment. This fixture uses one service window per local operating date and supports windows extending past midnight. Model fitting stops with an explicit convergence error for a failed nonzero channel.

**TSB.** Initialize occurrence probability from the observed positive-bucket fraction, and size from the mean of positive counts across whole training shifts. Each shift restarts from these training estimates. For each observed bucket, update probability by `p ← p + α*(1[y > 0] − p)`. For a positive count, also update size by `z ← z + β*(y − z)`. Return `p*z` per full horizon bucket. Missing and closed bins cause no state update. A training category with no hits starts at zero probability and size. The first observed positive count updates both from zero. The study selected from `(α, β)` of `(0.05, 0.10)`, `(0.10, 0.10)`, `(0.20, 0.10)` and `(0.10, 0.20)` using the stopping partition.

**Historical controls.** The existing time-of-day mean pools unique training target buckets by UTC half hour and shrinks with 20 global-mean pseudo-buckets. The new contextual mean additionally splits by Friday/Saturday and presence of recently observed seated covers, with a separate unavailable-seating group. It shrinks each cell with 50 pseudo-buckets from the time-of-day rate. The rolling baseline uses recent observed counts and coverage. The always-zero result is a diagnostic for sparsity. Exact RBF SVR is the practical Phase 2.5 configuration.

## Evaluation design

Each full seed block uses 14 familiar and nine unseen development shifts. Every model in the main comparison uses 504 familiar and 324 unseen origins per block on the ten-minute grid. The 30-second comparison uses 9,954 familiar and 6,399 unseen origins per block. Whole-shift paired intervals use 2,000 bootstrap draws within seed blocks. They describe evaluation-shift uncertainty conditional on these fits and regimes. Overlapping horizons contribute to point estimates but never form independent bootstrap units.

Poisson deviance equally weights all horizon-by-channel cells and floors means at `1e-9`. Cumulative MAE and bias sum the ten forecasts within each channel. Bias is forecast minus realized. The sample catalog's equipment slice is the blender family. The intensive preparation slice averages blended, shaken and stirred families. Statistical comparisons select the strongest eligible statistical model separately for each metric and regime. Percentage reductions use `100*(baseline − model)/baseline` and a zero baseline yields an undefined value.

The blend is `(1 − w)*XGBoost + w*LSTM`. The predefined global weights are `0, 0.25, 0.50, 0.75, 1`. Selection uses only the early-stopping shifts. Phase 3A report caches have aggregate metrics but no per-origin arrays, so Phase 4 replayed the saved models once and cached their numerical predictions. Interior weights deploy both checkpoints and a weighted sum. Reported blend latency adds serial component time and the measured blend/reconstruction time on the same origins. Dense neural scoring batches predictions for throughput and measures individual prediction latency on 96 evenly spaced origins per seed and regime. Timing includes input conversion and forecast construction. It excludes observation replay and scoring.

Calibration bins are fixed by **predicted** cumulative ticket intensity. Busy means at least five **realized** tickets. The reservation-linked busy proxy requires at least three realized tickets linked to bookings already visible at the origin. The unexpected-surge proxy requires overlap with a simulated arrival surge and excludes reservation-linked busy windows. Both proxies are scoring-only labels. Arrival shock timing and POS order timing can differ. Conditioning on a realized high count can produce negative bias even for a calibrated conditional mean, so use both views.

## Ten-minute development leaderboard

Values give familiar / unseen. The LSTM entry uses the Phase 3A checkpoint selected on stopping deviance. The two MLPs use their Phase 3A control budgets. Holt–Winters appears in the separate calendar fixture comparison below.

| Model | Poisson deviance | Ticket MAE / 5 min | Family MAE / 5 min | Blender MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: | ---: |
| XGBoost–LSTM | 0.655 / 0.736 | 1.286 / 1.435 | 1.172 / 1.293 | 1.150 / 1.255 | −0.066 / −0.283 |
| LSTM | 0.656 / 0.739 | 1.300 / 1.445 | 1.157 / 1.288 | 1.150 / 1.252 | −0.044 / −0.229 |
| XGBoost | 0.668 / 0.747 | 1.397 / 1.561 | 1.255 / 1.343 | 1.185 / 1.300 | −0.133 / −0.447 |
| Tabular MLP | 0.668 / 0.750 | 1.399 / 1.545 | 1.224 / 1.328 | 1.229 / 1.330 | +0.058 / −0.300 |
| Flattened-history MLP | 0.676 / 0.754 | 1.435 / 1.574 | 1.244 / 1.354 | 1.264 / 1.375 | −0.047 / −0.234 |
| Random Forest | 0.678 / 0.757 | 1.503 / 1.605 | 1.251 / 1.340 | 1.232 / 1.337 | +0.068 / −0.218 |
| TFT | 0.683 / 0.760 | 1.544 / 1.659 | 1.291 / 1.385 | 1.328 / 1.444 | +0.330 / +0.004 |
| Contextual historical mean | 0.701 / 0.767 | 1.730 / 1.738 | 1.355 / 1.400 | 1.348 / 1.364 | +0.138 / −0.151 |
| Time-of-day historical mean | 0.708 / 0.776 | 1.784 / 1.831 | 1.395 / 1.445 | 1.394 / 1.402 | +0.248 / −0.086 |
| TSB | 0.712 / 0.798 | 1.570 / 1.689 | 1.299 / 1.436 | 1.327 / 1.409 | +0.125 / −0.043 |
| SARIMAX | 0.766 / 0.841 | 1.763 / 1.794 | 1.341 / 1.386 | 1.346 / 1.347 | −0.138 / −0.519 |
| Exact RBF SVR | 0.831 / 0.918 | 2.044 / 2.303 | 1.332 / 1.437 | 1.316 / 1.321 | −1.581 / −1.950 |
| Rolling average | 2.134 / 2.445 | 1.864 / 1.926 | 1.524 / 1.665 | 1.566 / 1.602 | +0.015 / −0.216 |
| Always zero | 6.514 / 7.374 | 3.001 / 3.335 | 1.376 / 1.565 | 1.462 / 1.492 | −3.001 / −3.335 |

TFT selected width 32, dropout 0.1 and learning rate 0.002. The stopping deviances for the base, width 16, dropout 0.2 and learning rate 0.002 were 0.7218, 0.7044, 0.7199 and 0.6938. The selected TFT had 78,717 trainable parameters and a 483 KiB checkpoint. Its trial budget used fewer training origins than the retained LSTM, so the comparison measures performance under those fit allocations. On the ten-minute grid, TFT exceeded LSTM deviance by 0.027 on familiar and 0.021 on unseen windows. Near-zero cumulative unseen ticket bias coexisted with higher cumulative MAE.

The stopping sweep selected `(1,0,1)` for SARIMAX at 0.8192 deviance versus 0.8372 for `(1,0,0)`. TSB selected the slowest probability update, `α=0.05` with `β=0.10`, at 0.7245. Other TSB settings scored 0.7962–0.9839. TSB led the eligible statistics on familiar family and blender MAE and ticket MAE in both regimes. SARIMAX led unseen family and blender MAE among those same statistical controls. The contextual mean led the statistical providers in deviance for both regimes.

The blend selected 75% LSTM weight in both blocks and in the pooled stopping comparison. Stopping deviance at `w=0, 0.25, 0.50, 0.75, 1` was `0.6825, 0.6741, 0.6687, 0.6660, 0.6667`. The small improvement over the LSTM leaves a trade-off. The blend's cumulative ticket MAE decreased, while its family MAE increased on both coarse cohorts. Its artifacts total about 178 KiB per seed, and an interior weight needs both the tree and neural inference dependencies.

## Error reductions over statistical baselines

Each ten-minute grid entry is a percentage reduction against the rolling average / time-of-day historical mean / strongest eligible statistical baseline, in that order. The best statistical reference is the contextual mean for deviance and TSB for ticket MAE in both regimes. It is TSB for family and blender MAE on familiar shifts and SARIMAX on unseen shifts. Every reference error is positive here.

| Model and cohort | Poisson deviance | Ticket MAE / 5 min | Family MAE / 5 min | Blender MAE / 5 min |
| --- | ---: | ---: | ---: | ---: |
| Blend, familiar | +69.3 / +7.6 / +6.6 | +31.0 / +27.9 / +18.1 | +23.1 / +16.0 / +9.8 | +26.6 / +17.5 / +13.4 |
| LSTM, familiar | +69.2 / +7.4 / +6.4 | +30.3 / +27.2 / +17.2 | +24.1 / +17.0 / +10.9 | +26.6 / +17.5 / +13.3 |
| XGBoost, familiar | +68.7 / +5.7 / +4.7 | +25.0 / +21.7 / +11.0 | +17.7 / +10.1 / +3.4 | +24.4 / +15.0 / +10.7 |
| Tabular MLP, familiar | +68.7 / +5.6 / +4.6 | +25.0 / +21.6 / +10.9 | +19.7 / +12.2 / +5.7 | +21.5 / +11.8 / +7.4 |
| History MLP, familiar | +68.3 / +4.6 / +3.6 | +23.0 / +19.6 / +8.6 | +18.4 / +10.8 / +4.2 | +19.3 / +9.4 / +4.8 |
| Random Forest, familiar | +68.2 / +4.3 / +3.3 | +19.4 / +15.7 / +4.3 | +17.9 / +10.3 / +3.7 | +21.4 / +11.7 / +7.2 |
| TFT, familiar | +68.0 / +3.7 / +2.6 | +17.2 / +13.4 / +1.7 | +15.3 / +7.5 / +0.6 | +15.2 / +4.7 / −0.1 |
| SVR, familiar | +61.0 / −17.3 / −18.6 | −9.7 / −14.6 / −30.2 | +12.6 / +4.5 / −2.6 | +16.0 / +5.6 / +0.9 |
| Blend, unseen | +69.9 / +5.1 / +4.0 | +25.5 / +21.6 / +15.0 | +22.3 / +10.5 / +6.7 | +21.7 / +10.5 / +6.8 |
| LSTM, unseen | +69.8 / +4.8 / +3.7 | +24.9 / +21.0 / +14.4 | +22.6 / +10.8 / +7.0 | +21.9 / +10.7 / +7.0 |
| XGBoost, unseen | +69.5 / +3.7 / +2.6 | +19.0 / +14.8 / +7.6 | +19.3 / +7.0 / +3.1 | +18.9 / +7.3 / +3.5 |
| Tabular MLP, unseen | +69.3 / +3.3 / +2.2 | +19.8 / +15.6 / +8.5 | +20.2 / +8.1 / +4.2 | +17.0 / +5.2 / +1.2 |
| History MLP, unseen | +69.2 / +2.8 / +1.7 | +18.2 / +14.0 / +6.8 | +18.6 / +6.3 / +2.3 | +14.1 / +1.9 / −2.1 |
| Random Forest, unseen | +69.1 / +2.5 / +1.3 | +16.7 / +12.4 / +5.0 | +19.5 / +7.3 / +3.3 | +16.5 / +4.7 / +0.7 |
| TFT, unseen | +68.9 / +2.1 / +1.0 | +13.9 / +9.4 / +1.8 | +16.8 / +4.2 / +0.1 | +9.8 / −3.0 / −7.3 |
| SVR, unseen | +62.5 / −18.3 / −19.7 | −19.6 / −25.8 / −36.3 | +13.6 / +0.5 / −3.7 | +17.5 / +5.8 / +1.9 |

## Phase 3A neural controls

The original D comparison gives the closest architecture control. Each neural model used the same 3,200 training origins, 252 stopping origins and ten-minute familiar and unseen grids. The tree fits used 1,600 XGBoost and 2,000 Forest origins. Values give familiar / unseen. The p50 and p95 times come from the archived Phase 3A calls.

| Model | Poisson deviance | Ticket MAE / 5 min | Family MAE / 5 min | Trainable parameters | Familiar p50 / p95 ms | Unseen p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base LSTM | 0.663 / 0.740 | 1.319 / 1.460 | 1.194 / 1.304 | 25,159 | 2.02 / 2.86 | 2.49 / 3.72 |
| Flattened-history MLP | 0.676 / 0.754 | 1.435 / 1.574 | 1.244 / 1.354 | 24,551 | 1.53 / 2.24 | 1.68 / 2.19 |
| Tabular MLP | 0.668 / 0.750 | 1.399 / 1.545 | 1.224 / 1.328 | 19,159 | 1.45 / 2.30 | 1.46 / 2.22 |
| XGBoost | 0.668 / 0.747 | 1.397 / 1.561 | 1.255 / 1.343 | — | 1.74 / 2.63 | 1.59 / 3.26 |
| Random Forest | 0.678 / 0.757 | 1.503 / 1.605 | 1.251 / 1.340 | — | 9.09 / 13.72 | 8.12 / 12.20 |

| Signed paired difference | Familiar deviance, 95% interval | Unseen deviance, 95% interval | Familiar ticket MAE, 95% interval | Unseen ticket MAE, 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Base LSTM minus flattened-history MLP | −0.0123 [−0.0160, −0.0086] | −0.0137 [−0.0188, −0.0087] | −0.117 [−0.159, −0.075] | −0.114 [−0.181, −0.053] |
| Base LSTM minus tabular MLP | −0.0052 [−0.0128, +0.0016] | −0.0098 [−0.0188, −0.0013] | −0.080 [−0.160, −0.005] | −0.085 [−0.169, −0.004] |
| Flattened-history MLP minus tabular MLP | +0.0071 [−0.0009, +0.0143] | +0.0039 [−0.0068, +0.0139] | +0.037 [−0.056, +0.123] | +0.029 [−0.067, +0.118] |
| Tabular MLP minus XGBoost | +0.0003 [−0.0035, +0.0044] | +0.0031 [−0.0034, +0.0093] | +0.001 [−0.048, +0.052] | −0.015 [−0.067, +0.029] |
| Tabular MLP minus Random Forest | −0.0092 [−0.0132, −0.0049] | −0.0069 [−0.0152, +0.0018] | −0.105 [−0.163, −0.050] | −0.059 [−0.097, −0.019] |

The similarly sized LSTM and flattened-history MLP saw the same sequential inputs. The paired gains support incremental value from recurrence under these fits. Giving the MLP raw 30-minute history produced no reliable gain over the engineered tabular inputs, though the controls also differed in how they used the future covariates. Neural nonlinear processing matched the strong tree baseline within the observed uncertainty. The Forest comparison favors the tabular MLP on familiar deviance and both ticket MAEs, with different fitted-origin budgets. [Phase 3A study](forecasting-phase3a.md)

## 30-second development leaderboard

Each model scored 19,908 familiar and 12,798 unseen origins across two seed blocks. Values give familiar / unseen.

| Model | Poisson deviance | Ticket MAE / 5 min | Family MAE / 5 min | Blender MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: | ---: |
| XGBoost–LSTM | 0.668 / 0.724 | 1.291 / 1.397 | 1.191 / 1.274 | 1.208 / 1.257 | −0.087 / −0.229 |
| LSTM | 0.670 / 0.727 | 1.310 / 1.408 | 1.177 / 1.269 | 1.210 / 1.256 | −0.065 / −0.188 |
| XGBoost | 0.680 / 0.733 | 1.391 / 1.499 | 1.272 / 1.329 | 1.244 / 1.299 | −0.151 / −0.351 |
| TFT | 0.696 / 0.748 | 1.569 / 1.654 | 1.313 / 1.374 | 1.384 / 1.438 | +0.305 / +0.114 |
| Contextual historical mean | 0.716 / 0.755 | 1.766 / 1.708 | 1.381 / 1.393 | 1.411 / 1.400 | +0.128 / −0.055 |
| Time-of-day historical mean | 0.724 / 0.764 | 1.834 / 1.814 | 1.421 / 1.434 | 1.447 / 1.430 | +0.220 / +0.003 |
| TSB | 0.721 / 0.775 | 1.540 / 1.618 | 1.296 / 1.403 | 1.355 / 1.403 | +0.051 / +0.033 |
| SARIMAX | 0.776 / 0.827 | 1.819 / 1.746 | 1.368 / 1.366 | 1.390 / 1.362 | −0.162 / −0.433 |
| Rolling average | 2.140 / 2.297 | 1.834 / 1.902 | 1.535 / 1.658 | 1.608 / 1.624 | −0.016 / −0.014 |

On this grid the blend reduced Poisson deviance by 6.7% familiar and 4.1% unseen against the contextual mean. Against the strongest eligible statistical reference for each metric, it reduced five-minute ticket MAE by 16.2% and 13.7%, family MAE by 8.1% and 6.7%, and blender MAE by 10.8% and 7.7%. LSTM alone reduced family MAE further. These are synthetic forecasting measurements.

| Signed paired difference versus LSTM | Familiar deviance, 95% interval | Unseen deviance, 95% interval | Familiar five-minute ticket MAE, 95% interval | Unseen five-minute ticket MAE, 95% interval |
| --- | ---: | ---: | ---: | ---: |
| XGBoost–LSTM | −0.00191 [−0.00376, −0.00001] | −0.00305 [−0.00385, −0.00204] | −0.019 [−0.033, −0.002] | −0.011 [−0.021, +0.001] |
| TFT | +0.02662 [+0.01883, +0.03466] | +0.02080 [+0.01684, +0.02497] | +0.259 [+0.179, +0.346] | +0.245 [+0.172, +0.318] |

For the blend versus XGBoost, paired deviance differences were −0.0126 [−0.0184, −0.0072] familiar and −0.0091 [−0.0126, −0.0066] unseen. Five-minute ticket MAE differences were −0.100 [−0.155, −0.053] and −0.102 [−0.148, −0.069]. The blend's family MAE exceeded the LSTM's by 0.0132 [0.0037, 0.0237] and 0.0049 [0.0015, 0.0082].

| Family | LSTM MAE, familiar / unseen | Blend MAE, familiar / unseen |
| --- | ---: | ---: |
| Blended cocktails | 1.210 / 1.256 | 1.208 / 1.257 |
| Bottle service | 1.112 / 1.244 | 1.142 / 1.250 |
| Built highballs | 1.128 / 1.172 | 1.150 / 1.178 |
| Draft pours | 1.091 / 1.192 | 1.111 / 1.200 |
| Shaken cocktails | 1.258 / 1.361 | 1.260 / 1.360 |
| Stirred cocktails | 1.266 / 1.386 | 1.272 / 1.397 |

Intensive preparation MAEs were 1.244 / 1.334 for LSTM, 1.247 / 1.338 for the blend and 1.383 / 1.473 for TFT. On unseen shifts at 30, 150 and 300 seconds, all-cell deviance was 0.7004, 0.7259 and 0.7483 for LSTM, 0.6998, 0.7232 and 0.7435 for the blend, and 0.7441, 0.7463 and 0.7553 for TFT. The full family-by-horizon tables are in `dense-diagnostics.json`.

## Fit and inference cost

Times are host-specific and average the two seed blocks. The research runs used Python 3.12.3, PyTorch 2.15.0 CPU, PyTorch Forecasting 1.8.0, SciPy 1.18.1 and statsmodels 0.15.0. Latency is for serving one origin. Models on the dense leaderboard use those origins for timings. The other models use the ten-minute grid. Fit time includes the model's preprocessing, with cached times carried forward for prior fits.

| Model | Mean fit seconds | Artifact KiB | Parameters where meaningful | Familiar p50 / p95 ms | Unseen p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| XGBoost–LSTM | 64.05 combined | 177.7 | 25,159 plus trees | 4.28 / 5.41 | 4.19 / 5.29 |
| LSTM | 57.19 | 107.7 | 25,159 | 2.50 / 2.92 | 2.38 / 3.17 |
| XGBoost | 6.86 | 70.0 | — | 1.56 / 2.53 | 1.49 / 2.36 |
| TFT | 39.83 | 483.4 | 78,717 | 23.78 / 29.61 | 27.12 / 32.41 |
| Random Forest | 6.14 | 987.6 | — | 9.56 / 13.49 | 9.27 / 13.35 |
| Exact RBF SVR | 2.29 | 69.1 | — | 25.62 / 36.07 | 25.82 / 35.13 |
| Tabular MLP | 5.64 | 84.1 | 19,159 | 1.25 / 1.59 | 1.15 / 1.50 |
| Flattened-history MLP | 4.76 | 103.7 | 24,551 | 1.62 / 2.05 | 1.58 / 2.00 |
| SARIMAX | 7.93 | 1.3 | 105 stored terms | 2.58 / 4.16 | 3.96 / 5.76 |
| TSB | 15.74 | 0.5 | 14 initial estimates | 1.02 / 1.85 | 1.41 / 2.63 |
| Contextual historical mean | 15.83 | 4.1 | — | 0.14 / 0.31 | 0.15 / 0.34 |
| Time-of-day historical mean | 0.84 | — | — | 0.17 / 0.32 | 0.14 / 0.34 |
| Rolling average | 0 | — | — | 0.12 / 0.29 | 0.17 / 0.32 |
| Always zero | 0 | — | — | 0.13 / 0.22 | 0.20 / 0.35 |

The selected TFT's stopping deviance fell from 0.7788 to 0.7219 for seed 171 and from 0.7302 to 0.6657 for seed 313. Every variant retained epoch five, so the budget capped these initial learning curves. The sample diagnostics gave the largest encoder weight to shaken-cocktail history in seed 171 and ticket history in seed 313. Decoder weights likewise differed by seed, with local clock cosine highest in one and the Friday indicator highest in the other. These examples illustrate model behavior at two origins. All SARIMAX channels converged in both bounded order fits and seeds.

## Busy windows and calibration

Each cell gives five-minute ticket bias, then blender-family bias in parentheses. Counts are origins across both seed blocks and adjacent windows overlap. The familiar unexpected-surge proxy has only 44 origins, so its rank is particularly sensitive to the sampled shifts.

| Model and cohort | Global ticket bias | Busy ticket (blender) | Reservation-linked busy ticket (blender) | Unexpected-surge proxy ticket (blender) |
| --- | ---: | ---: | ---: | ---: |
| LSTM, familiar | −0.065 | −1.679 (−0.538) | −1.812 (−0.596) | −1.615 (−0.147) |
| Blend, familiar | −0.087 | −1.798 (−0.578) | −1.931 (−0.627) | −1.541 (−0.056) |
| XGBoost, familiar | −0.151 | −2.154 (−0.699) | −2.287 (−0.719) | −1.318 (+0.217) |
| TFT, familiar | +0.305 | −1.684 (−0.423) | −1.838 (−0.488) | −1.898 (−0.302) |
| TSB, familiar | +0.051 | −1.678 (−0.815) | −1.808 (−0.888) | −2.485 (−1.008) |
| Familiar origins | 19,908 | 4,993 | 3,372 | 44 |
| LSTM, unseen | −0.188 | −1.947 (−0.588) | −2.007 (−0.744) | −1.818 (−0.230) |
| Blend, unseen | −0.229 | −2.089 (−0.615) | −2.119 (−0.756) | −2.049 (−0.290) |
| XGBoost, unseen | −0.351 | −2.514 (−0.698) | −2.455 (−0.791) | −2.741 (−0.471) |
| TFT, unseen | +0.114 | −2.028 (−0.281) | −2.088 (−0.402) | −2.202 (−0.079) |
| TSB, unseen | +0.033 | −1.768 (−0.741) | −2.055 (−0.997) | −1.367 (−0.313) |
| Unseen origins | 12,798 | 3,424 | 1,735 | 731 |

Conditional on **predicted** unseen intensity of five tickets or more, LSTM's ticket bias was −0.215 over 1,946 origins, the blend −0.509 over 1,792, XGBoost −0.598 over 1,467 and TFT +0.221 over 2,532. At three to five predicted tickets, their biases were −0.135, −0.204, −0.326 and +0.362. TFT and TSB could overforecast in their highest predicted bin while sharply underforecasting realized busy windows. Unseen global total-drink bias was −0.582 for LSTM and −0.445 for the blend. The favorable aggregate model rankings coexist with undercoverage of blender demand during realized busy service. Evaluate predictive intervals, surge attribution and operational cost against real venue data in later work.

## Shortlist for scheduling experiments

Keep LSTM as the primary family-demand candidate and XGBoost as a faster learned reference. Include the 75% LSTM blend in sensitivity runs where aggregate ticket pressure matters. Its incremental Poisson gain is small and its family errors and latency are higher than the LSTM's. Contextual historical mean provides a low-cost statistical reference, and TSB adds a sparse-category control. Keep TFT, SARIMAX and Holt–Winters available for retraining and research. Use operational experiments to assess whether these differences change waiting time, holding quality and equipment contention before selecting a deployment model.

## Chronological Holt–Winters evaluation

The main dataset assigns independent, heterogeneous shift regimes to calendar dates. The 800 D training assignments average 188 tickets and 97 blended drinks on Mondays, 266 and 144 on Fridays, and 318 and 159 on Saturdays. Those shifts reflect programmed weekday multipliers and a mix of assigned profiles. Their dates provide no contiguous venue demand trace for a fair weekly seasonal comparison. The calendar fixture deliberately builds demand and menu seasonality, including higher Friday and Saturday ticket intensity and blender demand, one scheduled closed day per week, and different early and late service rates. It fits eight calendar weeks with 48 open shifts and evaluates the following two weeks with 12 open shifts. The fixture serves to test whether the hybrid can recover and use planted sequential structure.

| Calendar fixture model | Origins | Poisson deviance | Ticket MAE / 5 min | Family MAE / 5 min |
| --- | ---: | ---: | ---: | ---: |
| Additive Holt–Winters hybrid | 288 | 0.632 | 1.699 | 1.061 |
| Fixture-trained time-of-day mean | 288 | 0.675 | 2.243 | 1.242 |

The hybrid took 1.01 s to fit and serialized to 36.9 KiB. Its 84 optimized daily-model parameters are stored with the intraday profiles. Inference took 15.15 ms p50 and 17.50 ms p95. The weekly result is fixture-specific. Empirical venue calendars should be checked for stable weekday mix, closures, events and reporting changes before fitting. Retain chronological rolling evaluation when empirical data becomes available.

## Dataset scale

| Generated workload | Unique open shifts | Operating hours | POS tickets | Drinks | Unique materialized forecast origins | Eligible native origins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Main and legacy research, including documented smoke presets | 1,349 | 8,094 | 312,831 | 879,627 | 111,394 | 959,139 |
| Dedicated chronological fixture | 60 | 120 | 6,137 | 12,352 | 1,440 | 13,860 |
| Combined | 1,409 | 8,214 | 318,968 | 891,979 | 112,834 | 972,999 |

The audit deduplicates by raw shift identity and unions origin grids within each shift. The main and legacy studies used 16 distinct parameterized regimes and 11 distinct party-behavior parameter sets. The calendar fixture adds two open-day regimes and ten closed dates. Of the main and legacy shifts, 1,266 belonged to training, 14 to early stopping, 35 to familiar development, 21 to unseen development, seven to legacy validation and seven to the legacy test suffixes. One shift belonged to two legacy roles under different presets. The calendar study has 48 training and 24 development shift memberships across full and smoke presets, with 12 reused across those roles. There are 64 separately reserved final assignments with 384 scheduled hours. These scheduled hours are outside the generated totals.

Per seed, the retained neural fits used 4,800 LSTM, 3,200 tabular MLP, 3,200 flattened-history MLP and 800 TFT training examples. Random Forest used 2,000 native rows. SVR expands 84 origins into 5,880 scalar rows and XGBoost expands 1,600 into 112,000. The historical means used 14,400 disjoint ten-minute-spaced forecast examples and 144,000 labeled 30-second buckets. SARIMAX used 17,280 observation rows across 24 shifts and TSB used 288,000 across 400 shifts. The ensemble fits no new component rows. It evaluates 252 stopping origins per seed for weight selection. Rolling and always-zero require no fit. Each fixture Holt–Winters channel uses 56 daily training totals and a profile from the 48 open days. These counts describe model allocations and can cover the same raw data.

## Verification

Ruff and the format check passed. The isolated full pytest run passed all 418 tests in 59.26 seconds. The known concurrent MILP timing failure did not reproduce in that isolated run. Starlette emitted its existing TestClient deprecation warning, and Lightning emitted two warnings about saving module hyperparameters. The smoke study, both research grids and the audit completed. A full replay reused all 96 prediction reports without rewriting them. Regression tests exercise cutoff replay, missing coverage, category and bucket alignment, Poisson outputs, checkpoint round trips, weekly calendars, venue isolation, the SARIMAX likelihood and filter, and prediction-cache alignment and recovery.

## Empirical data interchange

Use source-specific extraction to produce canonical `ObservationHistory` per venue and operating window. Map stable POS item identifiers and quantities to `DrinkCatalog` definition IDs. Keep source event identifiers for deduplication and corrections before snapshot construction. Provide timezone-aware arrival and first-observed timestamps for every POS ticket, local service hours, venue identity and a stable catalog version. Preserve as-of reservation status changes and seating timestamps when available. Use `seatings=None` when the seating feed is absent. An empty seating tuple means the feed was observed and no seating events occurred. The existing booking schema has no availability flag, so train a booking ablation when the source lacks a trustworthy historical feed.

Use `PosCoverageGap` to record both the uncovered interval and when it became known. A completed horizon that overlaps a gap is excluded from labeling. Recent POS aggregates omit known missing buckets, neural history carries zero observed exposure for those in-service buckets, TSB skips the update, and SARIMAX propagates the state without measurement. For ongoing outages, publish coverage through the latest known gap boundary and assess reporting-delay patterns before fitting. Holt–Winters requires explicit observed, closed and missing dates for one venue and complete daily POS totals in the fitting segment. Preserve local service dates across UTC offsets and daylight-saving transitions. Validate timestamp anomalies and late-arriving corrections before dividing histories into whole-shift chronological training, stopping, development and final partitions.

| Provider | Inputs beyond dated POS tickets, mapping and operating windows |
| --- | --- |
| Rolling and time-of-day mean | POS coverage and, for the historical mean, a training history spanning the served hours |
| Contextual mean, Forest, SVR, XGBoost, tabular MLP | As-of seating and reservation feeds when those feature groups are enabled |
| LSTM, history MLP and TFT | Contiguous report-time grids, coverage metadata and only origin-known future covariates |
| TSB | Complete or explicitly missing 30-second POS intervals, kept within each shift |
| SARIMAX | Separate timestamped shift series and as-of seating and booking regressors, or retraining with unavailable regressors |
| Holt–Winters | A per-venue calendar of at least three contiguous complete weeks, explicit closures and historical open-day intraday profiles |

For example, after parsing external data into `histories` ordered by service date, the following uses the same builders for training and inference. It assumes enough complete shifts and POS coverage for the configured partition and model. Keep the bound catalog and its ordering with the resulting artifact.

```python
from pathlib import Path

from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.dataset import split_shifts
from barbuddy.forecasting.neural import NeuralConfig, NeuralDemandProvider
from barbuddy.forecasting.sequential import build_sequence_shift, sequence_frame

families = DrinkFamilies(catalog)
shifts = tuple(
    build_sequence_shift(source_shift_id, history, families)
    for source_shift_id, history in histories
)
split = split_shifts(shifts)
training = tuple(example for shift in split.train for example in shift.examples)
stopping = tuple(example for shift in split.validation for example in shift.examples)
provider = NeuralDemandProvider(NeuralConfig(architecture="tft", hidden_size=32))
provider.fit(training, validation=stopping)
provider.save(Path("venue-tft.pt"))

snapshot = current_history.snapshot_at(origin)
frame = sequence_frame(snapshot, families, lookback_minutes=provider.config.lookback_minutes)
forecast = provider.predict(frame, generated_at=origin)
```

TSB initializes from `history_counts(shift_history(...))` on training histories. SARIMAX accepts one `SarimaxShift` per training window. Both serve `statistical_frame(snapshot, families)`. Holt–Winters takes `ServiceDay` entries and serves on that same statistical frame. For tree models the existing `build_shift_dataset`, `extract_features`, and `ClassicalProvider` API still apply. The evaluator scores models from the common `DemandForecast` contract. No source needs production scheduling or authoritative resource state to fit or serve a model.
