# Phase 3A direct multi-horizon forecasting

This study compares a stateless LSTM with classical forecasts and two feedforward controls on
synthetic restaurant shifts. It uses the Phase 2.5 generation regimes, dates and seeds for training,
early stopping and familiar and unseen development. The reserved 64 final shifts remain ungenerated.
The synthetic service assumptions have no calibration against restaurant observations.
[Phase 2.5 design](forecasting-phase25.md)

## Reproduce the study and load a forecast

Run from the repository root in the project virtual environment.

```text
python -m pip install -e ".[neural-forecasting]"
python examples/forecast_phase3a.py --smoke
python examples/forecast_phase3a.py
python examples/forecast_phase3a.py --summarize-only
```

The full run writes `study.json`, `summary.json`, `learning-curves.csv`, and `runs/` under
`artifacts/forecasting/phase3a/`. The smoke run uses the `phase3a-smoke` directory. Use `--output`
to specify a different location and `--coarse-only` to defer 30-second development scoring. The
study manifest maps model labels and grids to run JSON files. Each run report gives the checkpoint
filename in `fit.artifact`, with timing, parameter counts for neural models and all diagnostics.
The summary gives paired per-shift contrasts. Checkpoints and derived files stay local.

Rerun the same command to resume. The cache keys incorporate the study version, package versions,
assignments, model settings, CPU thread count and relevant origin grids. Checkpoints are identified
by their SHA-256 digest. A fit can be reused when scoring another grid or after interrupted
scoring. `--threads` defaults to two and `--epochs` can override the study's epoch budget.

```text
python examples/forecast_phase3a.py --predict "path/to/checkpoint.pt" --partition unseen --seed-block 0 --shift 0 --minute 90
python -m pip install matplotlib
python examples/plot_forecast_phase3a.py artifacts/forecasting/phase3a artifacts/forecasting/phase3a/learning-curves.png
```

The prediction example loads the checkpoint on CPU and prints the ten-bucket contract JSON for a
single development origin. Replace `path/to/checkpoint.pt` with the full path to the `.pt` file.
Application callers can pass an `ObservationSnapshot` through `sequence_frame` with the saved
lookback and call `NeuralDemandProvider.predict` with the frame and generation time.

## Observations, targets and training

- Each historical row represents 30 seconds and ends no later than the origin. POS counts are
  assigned by their reporting time. Seating counts use observed seating times. Service exposure
  and feed availability travel with the counts. POS reports or seatings timestamped at or before
  opening are excluded from this sequence. At opening, all historical rows are padding. A row
  with some open time carries an observed flag, even if nothing happened. Zero-exposure padding
  has a zero flag and zero standardized inputs. Shift replay can share immutable bucket rows
  among adjacent examples from that same shift.
- Future features use the service schedule, local time, weekday at the origin and pending
  reservation counts and covers by scheduled bucket as seen at the origin. Future targets and
  private simulation records stay in the offline research pipeline. The realized order labels use
  POS arrival time in left-open, right-closed intervals. The shape is `batch × 10 × 7` on the
  sample catalog. Tickets are first, followed by the catalog-derived family order.
- Standardization uses training examples only. History statistics exclude padding and weight
  each observed row occurrence in the sampled windows equally. Future statistics pool training
  horizons. The MLP control scales its tabular row per feature. Constant features have scale one.
  Count targets stay in units of tickets or drinks per 30-second bucket.
- The LSTM begins with zero hidden and cell state for each origin. Its final hidden state feeds a
  64-unit shared prediction head together with each bucket's future covariates and horizon index
  divided by ten. The head emits all log-rates in one pass. The initial output bias is the log
  training mean with a half-count prior per channel and one pseudo-bucket. The model clamps
  log-rates to `[-20, 8]` before exponentiation in both loss and inference. This bounds full-bucket
  means to approximately `2.1e-9` through `2,981`. Inference prorates by scheduled open exposure
  and returns zero in closed buckets. Training and stopping use complete in-service horizons.
- AdamW uses a learning rate of 0.001, batch size 128, weight decay 0.0001 and global gradient
  norm clipping at 1.0. The base network uses a 30-minute history, 64 hidden units, one recurrent
  layer, and 0.1 prediction-head dropout. Every horizon and channel has equal weight in the mean
  log-input Poisson NLL, `exp(z) - y * z` for predicted log-rate `z` and realized count `y`, with
  the target-only constant omitted. Early stopping retains the checkpoint with lowest mean Poisson
  deviance on the separate stopping shifts. The study caps training at 25 epochs with patience seven.
- Epoch logs include training NLL with dropout, inference-mode deviance on a fixed training
  probe of up to 1,024 origins, stopping NLL and deviance, pre-clip gradient norms, learning
  rates and wall time. PyTorch restores the model in evaluation mode with the saved input schema
  and scaling parameters. The experiment uses CPU execution and one reproducible model seed per
  generation block.

The tabular MLP uses the engineered 1-, 2- and 5-minute aggregates and the full tabular row of
known future covariates. Its 112-unit encoding is larger than the base LSTM's hidden state to
bring parameter counts closer. The history MLP flattens the same ordered 30-minute observations
and uses a 32-unit encoding. Both controls use the same head, loss, train/stopping origins and
epoch cap as the base D LSTM. The tabular row exposes engineered summaries and the complete
future profile to its encoder. The history MLP and LSTM receive horizon-local future features
at the head. The history MLP is the closer information-matched control for recurrence.

## Comparisons

The A/B pools have 100 shifts and the C/D pools have 400. A and C use the seven familiar training
profiles. B and D replace half the shifts with the expanded training profiles. Each replication
uses the original seven stopping, 14 familiar and nine unseen development shifts. The two
generation and model seed pairs are `(25017, 171)` and `(25031, 313)`. Development results from
both Phase 2.5 and Phase 3A are research evidence.

Base fits sample 1,600 origins for A/B and 3,200 for C/D from a ten-minute grid. The sampler keeps
one origin per shift first and fills the remaining slots uniformly without replacement. This makes
quantity a joint change in shift count and fitted origin count. D variants change one architecture
setting at a time. The density experiment first refines the candidate grid to five-minute spacing
with the same 3,200 fitted origins, then raises the fit budget to 4,800 on that grid. The strongest D LSTM
is selected using mean best deviance on the stopping shifts across the two blocks. Its booking,
seating and joint ablations retrain on the same selected origins. Dense development scoring uses
identical 30-second origins for the selected LSTM, XGBoost, both MLP controls and the historical mean.

Random Forest and XGBoost use the Phase 2.5 practical D budgets of 2,000 and 1,600 fitted origins,
respectively. The UTC half-hour historical mean uses observed training labels deduplicated within
each shift. Rolling average fits no data. Exact RBF SVR results carry forward from Phase 2.5. The
common scorer evaluates Poisson deviance with a `1e-9` floor and reports 30-second and five-minute
metrics. Bias means forecast count minus realized count. A busy window has at least five realized
tickets, and the surge slice overlaps a private simulated arrival-surge interval used for scoring.
Paired intervals resample whole shifts 2,000 times within generation blocks. Their uncertainty is
conditional on the trained models and the development regime mix. Neighboring 30-second origins
have heavily overlapping label windows.

## Ten-minute development grid

Results average the two seed blocks. Each entry gives familiar / unseen values on the same 504 / 324
origins per block. Five-minute MAE and bias measure cumulative counts in each ticket or family
channel.

| Condition D model | All-cell deviance | Ticket deviance | Ticket MAE / 5 min | Family MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rolling average | 2.134 / 2.445 | 1.628 / 1.571 | 1.864 / 1.926 | 1.524 / 1.665 | +0.015 / −0.216 |
| Historical mean | 0.708 / 0.776 | 0.824 / 0.879 | 1.784 / 1.831 | 1.395 / 1.445 | +0.248 / −0.086 |
| Random Forest | 0.678 / 0.757 | 0.773 / 0.843 | 1.503 / 1.605 | 1.251 / 1.340 | +0.068 / −0.218 |
| Exact SVR, Phase 2.5 | 0.831 / 0.918 | 1.043 / 1.209 | 2.044 / 2.303 | 1.332 / 1.437 | −1.581 / −1.950 |
| XGBoost | 0.668 / 0.747 | 0.760 / 0.841 | 1.397 / 1.561 | 1.255 / 1.343 | −0.133 / −0.447 |
| Tabular MLP | 0.668 / 0.750 | 0.765 / 0.836 | 1.399 / 1.545 | 1.224 / 1.328 | +0.058 / −0.300 |
| History MLP | 0.676 / 0.754 | 0.771 / 0.843 | 1.435 / 1.574 | 1.244 / 1.354 | −0.047 / −0.234 |
| Base LSTM | **0.663 / 0.740** | **0.753 / 0.822** | **1.319 / 1.460** | **1.194 / 1.304** | +0.008 / −0.214 |

The LSTM improved cumulative ticket and family MAE relative to both controls. The tabular MLP gave
the lower deviance of the two MLPs. This suggests that a flat sequence alone offered limited help
at this capacity and training budget. Origin digests matched the Phase 2.5 Random Forest, XGBoost
and carried-forward SVR development reports in both blocks.

| Base LSTM condition | Training shifts | Fit origins per block | All-cell deviance | Ticket MAE / 5 min |
| --- | ---: | ---: | ---: | ---: |
| A | 100 | 1,600 | 0.665 / 0.744 | 1.332 / 1.505 |
| B | 100 | 1,600 | 0.667 / 0.743 | 1.366 / 1.491 |
| C | 400 | 3,200 | 0.658 / 0.740 | 1.305 / 1.455 |
| D | 400 | 3,200 | 0.663 / 0.740 | 1.319 / 1.460 |

Increasing quantity lowered deviance by 0.0054 on familiar shifts (95% interval −0.0083 to
−0.0024 for the signed change) and by 0.0036 on unseen shifts (−0.0064 to −0.0009). Expanded
diversity increased familiar deviance by 0.0041 (+0.0005 to +0.0080). Its unseen effect was
−0.0006 (−0.0040 to +0.0028). The interaction intervals included zero on both cohorts. This
supports increasing the training pool under these fit budgets. It provides little evidence of
an unseen-regime gain from expanding the mix in this particular generator.

## Temporal representation, capacity and origin density

| Condition D variant | Fit origins | Mean best stopping deviance | Development deviance, familiar / unseen | Ticket MAE / 5 min, familiar / unseen |
| --- | ---: | ---: | ---: | ---: |
| 30 minutes, 64 units, one layer, ten-minute grid | 3,200 | 0.6706 | 0.6633 / 0.7400 | 1.3186 / 1.4605 |
| 15 minutes | 3,200 | 0.6778 | 0.6660 / 0.7463 | 1.3725 / 1.5047 |
| 60 minutes | 3,200 | 0.6685 | 0.6617 / 0.7419 | 1.3119 / 1.4710 |
| 32 hidden units | 3,200 | 0.6720 | 0.6651 / 0.7402 | 1.3225 / 1.4663 |
| Two recurrent layers | 3,200 | 0.6713 | 0.6633 / 0.7398 | 1.3207 / 1.4518 |
| Five-minute candidate grid | 3,200 | 0.6706 | 0.6603 / **0.7365** | **1.2997 / 1.4282** |
| Five-minute grid with more fitted origins | 4,800 | **0.6667** | **0.6563** / 0.7387 | **1.2997** / 1.4454 |

Thirty minutes improved unseen deviance and ticket MAE relative to 15 minutes. Extending to
60 minutes gave a small familiar deviance improvement and slightly higher unseen deviance and
ticket MAE. The 32-unit variant took about half the fit time of the base D LSTM for similar
deviance. The two-layer variant took about 75 seconds to fit versus 40 for the base and had nearly
the same mean deviance. A finer candidate grid helped both development cohorts at the 3,200-origin
budget. Increasing to 4,800 fitted origins improved the stopping metric and familiar deviance.
The 3,200-origin fit on that grid had slightly better unseen deviance and ticket MAE. The stopping
rule retained the 4,800-origin variant with a 30-minute lookback and one 64-unit recurrent layer.

Against the tabular MLP at the same training and evaluation origins, the base D LSTM changed
unseen deviance by −0.0098 (95% interval −0.0188 to −0.0013) and unseen five-minute ticket MAE by
−0.085 (−0.169 to −0.004). Against the information-matched history MLP, the corresponding changes
were −0.0137 (−0.0188 to −0.0087) and −0.114 (−0.181 to −0.053). Familiar deviance decreased
by 0.0123 against the history MLP (−0.0160 to −0.0086 for the signed change). The familiar
comparison with the tabular MLP was −0.0052 (−0.0128 to +0.0016). These comparisons support a
recurrence benefit at the tested capacities. The control encoder widths and the tabular MLP's
feature representation remain different.

Against XGBoost on the ten-minute evaluation grid, the 4,800-origin LSTM changed all-cell
deviance by −0.0119 (−0.0202 to −0.0044) on familiar shifts and −0.0080 (−0.0166 to −0.0015) on unseen
shifts. Five-minute ticket MAE changed by −0.098 (−0.170 to −0.029) and −0.115 (−0.208 to −0.043).
These tree comparisons use the practical fit budgets reported above.

## Fit and inference costs

Two-thread neural fits used a 12-logical-core Windows host with an AMD Ryzen 5 5600H, Python
3.12.3, PyTorch 2.15.0 CPU, NumPy 2.5.5, scikit-learn 1.9.1 and XGBoost 3.4.1. Tree fits used one
worker. Fit time includes origin sampling and preprocessing. Single-origin latency includes
the fitted provider's input conversion, inference and construction of the forecast contract.
Feature replay and scoring occur outside the timed call. Values average both blocks.

| Condition D model | Parameters | Fit (s) | Checkpoint (KiB) | Familiar p50 / p95 (ms) | Unseen p50 / p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Random Forest | — | 6.14 | 987.6 | 9.09 / 13.72 | 8.12 / 12.20 |
| XGBoost | — | 6.86 | 70.0 | 1.74 / 2.63 | 1.59 / 3.26 |
| Tabular MLP | 19,159 | 5.64 | 84.1 | 1.45 / 2.30 | 1.46 / 2.22 |
| History MLP | 24,551 | 4.76 | 103.7 | 1.53 / 2.24 | 1.68 / 2.19 |
| Base LSTM | 25,159 | 39.67 | 107.7 | 2.02 / 2.86 | 2.49 / 3.72 |
| Selected LSTM | 25,159 | 57.19 | 107.7 | 2.17 / 2.75 | 2.42 / 4.28 |

## Learning curves

![Training-probe and early-stopping Poisson deviance by epoch in both seed blocks](../assets/charts/neural-learning-curves.png)

The selected LSTM ran 25 epochs in both blocks. For model seed 171 the training probe fell from
0.729 to 0.697 and stopping deviance fell from 0.736 to 0.701, with the best checkpoint at the cap.
For seed 313 stopping deviance fell from 0.672 to 0.632 by epoch 22 and rose to 0.635 by epoch 25
while training probe deviance continued to decrease. The flattened-history control selected epochs
5 and 6. Its training probe improved by another 0.040 and 0.034 after those checkpoints while its
stopping deviance increased by about 0.014 and 0.015. The gap suggests that this control fit the
training origins more readily than it transferred to the stopping shifts. The different shift
distributions also affect the absolute train and stopping deviance levels. The CSV includes every
variant's per-epoch NLL, deviance, learning rate, gradient norms and timing.

## Reservation and seating ablations

The following changes compare each retrained 4,800-origin LSTM with the full-input LSTM. Training
and stopping origin fingerprints match. Positive deviance changes favor retaining the feed. The
primary error uses the ten-minute development grid, and intervals resample paired shifts.

| Removed input | Familiar deviance change (95% interval) | Unseen deviance change (95% interval) | Ticket MAE / 5 min, familiar / unseen |
| --- | ---: | ---: | ---: |
| Booking counts and covers | +0.0002 (−0.0013, +0.0016) | −0.0019 (−0.0041, +0.00003) | 1.322 / 1.448 |
| Seating counts and availability | +0.0209 (+0.0156, +0.0266) | +0.0161 (+0.0092, +0.0225) | 1.429 / 1.560 |
| Both feeds | +0.0192 (+0.0143, +0.0242) | +0.0176 (+0.0112, +0.0237) | 1.427 / 1.556 |

The full model's ticket MAEs were 1.300 and 1.445. Removing seating increased deviance and
cumulative ticket MAE on both cohorts. Booking removal by itself had a small effect with intervals
that include zero. In these synthetic shifts, observed seating provided the stronger signal.

## 30-second development grid

The retained checkpoints scored the same 9,954 familiar and 6,399 unseen origins per block. Each
model produced 32,706 forecasts over 46 shifts across both blocks. These figures use the dense
grid throughout.

| Model | Deviance, familiar / unseen | Ticket MAE / 5 min | Family MAE / 5 min | Ticket bias / 5 min |
| --- | ---: | ---: | ---: | ---: |
| Historical mean | 0.7237 / 0.7642 | 1.834 / 1.815 | 1.421 / 1.434 | +0.220 / +0.003 |
| History MLP | 0.6863 / 0.7402 | 1.441 / 1.525 | 1.251 / 1.329 | −0.073 / −0.212 |
| Tabular MLP | 0.6808 / 0.7388 | 1.399 / 1.520 | 1.241 / 1.314 | +0.041 / −0.221 |
| XGBoost | 0.6802 / 0.7331 | 1.391 / 1.499 | 1.272 / 1.328 | −0.151 / −0.351 |
| Selected LSTM | **0.6695 / 0.7271** | **1.310 / 1.408** | **1.177 / 1.269** | −0.065 / −0.188 |

LSTM minus XGBoost paired deviance was −0.0107 (95% interval −0.0183 to −0.0035) familiar and
−0.0060 (−0.0104 to −0.0030) unseen. The five-minute ticket MAE differences were −0.081 (−0.152
to −0.021) and −0.091 (−0.147 to −0.050). On the dense grid the LSTM took 2.21 / 2.94 ms p50 / p95
on familiar origins and 2.22 / 3.18 ms on unseen origins. XGBoost took 1.44 / 2.24 ms and
1.46 / 2.48 ms respectively.

### Tickets, families and horizons

| Target | Familiar deviance, LSTM / XGBoost | Unseen deviance, LSTM / XGBoost | Unseen MAE / 5 min, LSTM / XGBoost |
| --- | ---: | ---: | ---: |
| Tickets | 0.7623 / 0.7693 | 0.8082 / 0.8230 | 1.408 / 1.499 |
| Blended cocktails, unattended blender | 0.6782 / 0.6811 | 0.6981 / 0.7012 | 1.256 / 1.299 |
| Bottle service | 0.6127 / 0.6352 | 0.6998 / 0.7011 | 1.244 / 1.306 |
| Built highballs | 0.6194 / 0.6342 | 0.6616 / 0.6616 | 1.172 / 1.240 |
| Draft pours | 0.5930 / 0.6080 | 0.6726 / 0.6832 | 1.192 / 1.264 |
| Shaken cocktails | 0.7062 / 0.7140 | 0.7827 / 0.7812 | 1.361 / 1.395 |
| Stirred cocktails | 0.7149 / 0.7196 | 0.7665 / 0.7805 | 1.386 / 1.468 |

Tickets account for about 35% of the unseen gain in aggregate deviance, with further reductions in
stirred cocktails and draft pours. All six families had smaller cumulative absolute errors on
unseen shifts, including blended, shaken and stirred cocktails. Cumulative signed error for total
drinks was −0.582 per unseen window for the LSTM and −0.033 for XGBoost. The LSTM therefore gave
smaller individual-family absolute errors while underforecasting total drink volume more strongly.

| Bucket end after cutoff | Familiar deviance, LSTM / XGBoost | Unseen deviance, LSTM / XGBoost |
| --- | ---: | ---: |
| 30 seconds | 0.6333 / 0.6554 | 0.7004 / 0.7149 |
| 60 seconds | 0.6376 / 0.6563 | 0.7020 / 0.7153 |
| 150 seconds | 0.6678 / 0.6779 | 0.7259 / 0.7325 |
| 300 seconds | 0.6994 / 0.7037 | 0.7483 / 0.7475 |

The gain was larger near the origin. On unseen shifts the last bucket gave nearly identical
deviance, with a small XGBoost advantage. Across the three unseen regimes, the LSTM and XGBoost
scored 0.702 / 0.707 on delayed booked service, 0.646 / 0.649 on late walk-in wave and
0.833 / 0.843 on long dinner rounds. Per-run JSON contains all ten horizons and every profile.

### Sparse counts, busy windows and surges

At unseen origins the LSTM's ticket MAE was 0.275 on zero-count buckets and 0.835 on positive
buckets. XGBoost scored 0.265 and 0.868 respectively. The LSTM's positive-bucket ticket bias was
−0.835. Its unseen family MAEs were 0.137 on zeros and 1.418 on positives, versus 0.147 and 1.419
for XGBoost. The ticket gain came from smaller misses on positive buckets alongside larger
forecasts when no tickets arrived.

| Dense slice | Origins over both blocks | Ticket MAE / 5 min, LSTM / XGBoost | Ticket bias / 5 min, LSTM / XGBoost |
| --- | ---: | ---: | ---: |
| Familiar, at least five actual tickets | 4,993 | 2.064 / 2.339 | −1.679 / −2.151 |
| Unseen, at least five actual tickets | 3,424 | 2.296 / 2.676 | −1.946 / −2.512 |
| Familiar, simulated surge overlap | 376 | 2.008 / 1.804 | −0.895 / −0.415 |
| Unseen, simulated surge overlap | 1,656 | 2.265 / 2.636 | −1.150 / −1.990 |

Busy-window improvement came with persistent underforecasting. The surge subset favored the LSTM
on unseen shifts and XGBoost on familiar shifts. Overlapping origins share much of their target
data, so these slice counts describe coverage and the paired shift intervals carry the statistical
comparison.

## Limits of the study

The synthetic generator reports POS arrivals immediately and supplies seating in both development
cohorts. The adapter's delayed-report and missing-feed cases have automated coverage. Predictive
performance under real reporting delays or partial feed coverage remains an open question. Unseen
profiles vary service behavior within the same generator, venue hours and menu. The two seed pairs
vary generation and fit initialization together, which limits estimates of training-seed variance.
The retained 4,800-origin LSTM used the same internal 30-second history resolution as all other
neural fits. Each prediction gives marginal expected counts. Calibration, uncertainty estimates
and forecast-informed scheduling require separate evaluation.

## TFT recommendation

Defer TFT development. The matched history control and dense comparisons show that recurrence adds
predictive value in these synthetic regimes. The absolute deviance gain over XGBoost was modest,
and the selected LSTM still underpredicted busy windows and total drinks on unseen shifts. The
next research comparison should establish whether these gains persist with observed venue data
and affect scheduling outcomes before investing in a larger architecture.

## Engineering verification

Ruff and the format check passed. The isolated pytest run passed all 412 tests in 46.07 seconds
and emitted the existing Starlette TestClient deprecation warning. The smoke study and checkpoint
inference completed. The full study replay reused all 48 cached evaluations. The audit checked 38
fit manifests and each saved artifact's size and SHA-256 digest. Training, stopping and development
assignments were disjoint from all 64 reserved shifts.

Phase 2.5 recorded a concurrent failure of `test_native_milp_selection_commits_through_fastapi`
under its 0.5-second planning budget. Its isolated rerun passed. The Phase 3A suite ran separately
from model fitting and dense evaluation and passed the timing-sensitive test.
