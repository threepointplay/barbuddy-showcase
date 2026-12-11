# Synthetic demand and forecasting

The Phase 2 guide covers training-only analysis, model fitting, and measured comparisons.
[Classical forecasting experiments](classical-forecasting.md)

The Phase 3A guide covers the optional PyTorch LSTM, report-time histories and development
results. [Direct multi-horizon neural forecasting](forecasting-phase3a.md)

The forecasting foundation estimates arriving POS tickets and drinks by preparation family over five
minutes. Synthetic shifts provide both simulator traces and supervised examples. All arrival rates,
probabilities, delays, and drink preferences below are simulation assumptions. The example measures
pipeline behavior on synthetic data. Real-world forecast accuracy and operational improvements
remain unvalidated.

## Generate a shift and run the smoke test

From the repository root after an editable installation (`python -m pip install -e .`), run either
example. The defaults use a six-hour UTC service window beginning at 17:00. `--origin-minutes` is
elapsed time from opening.

```text
python examples/forecast_smoke.py
python examples/forecast_smoke.py --profile unexpected-walk-in-surge --date 2026-11-28 --seed 63 --origin-minutes 185
```

The default run generates 405 POS tickets with seed 42. An excerpt follows. The command prints all
ten buckets and drink counts in the displayed family order.

```text
Sample realized POS ticket {"arrived_at": "2026-11-27T17:00:23.934501+00:00", "drinks": ["rum-coke"]}
Observation cutoff 2026-11-27T19:40:00+00:00 | 166 visible POS tickets
Bucket end UTC | predicted tickets | realized tickets | predicted drinks | realized drinks
19:40:30 | 1.10 | 0 | [1.1, 0.5, 0.4, 0.3, 0.1, 0.5] | [0, 0, 0, 0, 0, 0]
19:41:00 | 1.10 | 1 | [1.1, 0.5, 0.4, 0.3, 0.1, 0.5] | [0, 0, 2, 0, 0, 0]
```

`barbuddy.simulation.demand.generate_shift(catalog, service_date, seed=..., venue=..., profile=...)`
returns the seed, generator version, public service hours, scenario configuration,
observed event log, simulated reservation outcomes, and actual ticket trace. Forecasting
uses this generator independently of the operational scheduler.

## Demand assumptions and profiles

`VenueConfig` takes local opening and closing clock times and a time zone. A closing clock time
earlier than opening ends service on the next day. Demand rates use the weekday on which service
opened. Forecast calendar features use the actual local forecast time. Timestamps and elapsed
durations use UTC internally.

Independent exponential gaps place walk-in parties and scheduled reservations within configurable
service bands. The rate in each band is the base parties per hour times the band multiplier, weekday
multiplier, and a shift-wide uniform activity draw. Bounded surges add parties per hour with
configurable start and jitter in minutes. Extra booked parties create observable reservations once
communicated. Walk-in surges first become visible through confirmed seating or POS intake. Pass
explicit `bookings` with announcement times and party sizes to replace generated reservations and
keep walk-ins. An empty tuple removes reservations entirely.

Party sizes are weighted integers. By default, initial rounds occur 0.5 to 4 minutes after seating
and each cover has an 87% chance of ordering a drink. A party continues to another round with 55%
probability, up to two further rounds. Repeat rounds are 14 to 42 minutes apart, with a 66%
per-cover drink probability. Every nonempty round becomes one ticket. Drink weights receive
independent shift-wide multipliers, then each party draws a favorite. Each drink has a configurable
probability of taking that favorite when ordered, which makes drink choices within a party and
across its rounds correlated. Orders at or after close are dropped. The model assumes seating
capacity is unconstrained.

| Preset                     | Variation                                                                |
| -------------------------- | ------------------------------------------------------------------------ |
| `quiet-weekday`            | Low walk-in and reservation rates                                        |
| `typical-dinner`           | Mixed traffic with a dinner peak                                         |
| `reservation-heavy-friday` | More reservations, fewer disruptions, and shorter initial order delays   |
| `busy-saturday`            | Higher base traffic from both streams                                    |
| `cocktail-heavy`           | Higher menu weights for shaken, stirred, and blended drinks              |
| `bursty-event`             | An early burst partly visible through bookings and a later walk-in burst |
| `unexpected-walk-in-surge` | A jittered walk-in burst without a corresponding rise in bookings        |
| `reservation-disruptions`  | More cancellations, no-shows, and later seatings                         |

Presets live in `barbuddy.simulation.demand_profiles`. They are parameter sets usable on any date.
Use `dataclasses.replace` on a preset or construct a `DemandProfile` to vary the parameters within a
regime. Use distinct seeds or profile names for variants on the same venue and date.

## Information available at forecast time

`barbuddy.forecasting.observations` defines immutable POS observations, reservation updates,
confirmed seating, and public service hours. `ObservationHistory.snapshot_at(t)` copies only records
with an observation timestamp at or before `t`. POS arrivals may be reported late. The snapshot
includes them once visible. A reservation's first update says when it was booked, when the party is
scheduled, and how many covers were booked. A new time or party size supersedes the older values
when the update becomes visible. Synthetic cancellations are observed at notification, no-shows at
the configured grace time or closing, and seated status at confirmation. A late arrival that would
occur outside service is recorded as a no-show at closing. `observe_seating=False` removes the
separate seating feed. Reservation status updates can still arrive through the reservations feed.

The private shift contains realized events for simulation and labeling. Runtime callers pass only an
as-of snapshot to feature extraction and then pass only the resulting `FeatureFrame` to the
provider. These inputs exclude the shift ID, generator seed, regime, unseen orders and seating, and
the simulator event queue. A future booking time in a visible reservation is an input. The actual
future seating time and drink selections become available only through their respective observed
events.

## Features and targets

`barbuddy.forecasting.features` builds one temporal frame. The history sequence uses disjoint bins
with configurable duration, defaulting to 30 seconds. Each bin carries elapsed service seconds, POS
ticket and drink counts, and confirmed seated covers. Bins before opening have zero exposure. The
separate seating-feed flag distinguishes missing seating data from zero observed covers. Recent
aggregates default to 60, 120, and 300 seconds with total drinks, drink family counts, and mean
drinks per ticket. Ticket arrival-rate change is the latest shortest-window rate less the
immediately preceding equal-width window rate, in tickets per minute. The feature uses zero when
either window lacks elapsed service exposure. Service exposure currently assumes a continuous POS
feed during opening hours.

Local time uses sine and cosine over the 24-hour cycle. `FeatureFrame.tabular()` emits those values,
one-hot weekdays, recent aggregates, and upcoming context in deterministic column order. Sequential
models can use the ordered history and upcoming arrays from the same frame. Upcoming buckets contain
the latest pending reservations and reserved covers by scheduled time, together with scheduled open
seconds. Pending bookings past their scheduled times remain in the snapshot and fall outside the
upcoming buckets.

The dataset uses ten consecutive 30-second target buckets `(start, end]`. The cutoff itself is
historical. A ticket on a bucket's right edge belongs to that bucket and contributes its full drink
mix. Targets use actual POS arrival timestamps, including tickets received late. Arrivals are
restricted to `[opening, closing)`. `build_shift_dataset` walks a grid starting at opening and emits
only origins whose full five minutes fit inside service. Opening examples retain the available
history and identify elapsed exposure explicitly. A shift shorter than five minutes yields no
examples. Closing exactly at the horizon end is allowed.

`DrinkFamilies` uses each catalog entry's preparation family and distinguishes additional equipment
kinds and manual versus unattended processing when present. Category order is lexical and shared by
historical features, forecast buckets, and targets. The sample catalog maps as follows.

| Catalog ID      | Forecast family                        |
| --------------- | -------------------------------------- |
| `pina-colada`   | `blended-cocktail[unattended:blender]` |
| `bottled-beer`  | `bottle-service`                       |
| `rum-coke`      | `built-highball`                       |
| `draft-beer`    | `draft-pour`                           |
| `margarita`     | `shaken-cocktail`                      |
| `old-fashioned` | `stirred-cocktail`                     |

## Experimental splits and model contract

`barbuddy.forecasting.dataset` builds labeled examples and splits whole shifts. `split_shifts` sorts
by service start, groups overlapping service windows, and assigns chronological training,
validation, and test partitions. The defaults reserve 20% of groups for validation and 20% for test,
rounded down with at least one group each. Pass `held_out_regimes=frozenset({...})` to start the
test suffix at or before the earliest group with a held-out regime. Supply enough earlier groups for
training and validation.

For a reproducible nine-day experiment, generate one default-hours shift per day from November 20
through 28, 2026, with seeds 42 through 50. Use `typical-dinner` except on day seven, which uses
`unexpected-walk-in-surge`. Use a 30-second `origin_step` and hold out `unexpected-walk-in-surge`.
Days one through five train, day six validates, and days seven through nine test. Use training
examples to fit the model and any preprocessing, validation to choose settings, and test only for
final evaluation.

`barbuddy.forecasting.contract.ForecastProvider` defines `predict(features, generated_at=...)`. It
returns an immutable `DemandForecast` with model identity and version, observation cutoff,
generation timestamp, horizon and bucket duration, ordered category names and bucket end timestamps,
and the final valid timestamp. Expected ticket and family counts are finite, nonnegative, and may be
fractional. Optional per-count quantiles share the same grid. `TrainableForecastProvider` adds
`fit`, `save`, and `load` for providers that learn parameters. The dependency-free baseline,
`barbuddy.forecasting.baseline.RollingAverageProvider`, divides recent counts by elapsed open
seconds and scales by each future bucket's open seconds. At opening with zero elapsed exposure it
returns zero. It uses the preceding five minutes by default and is stateless. Runtime forecasts
crossing close retain the full grid with closed buckets contributing zero expected demand under this
baseline.
