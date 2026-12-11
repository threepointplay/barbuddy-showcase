"""CPU PyTorch providers for direct multi-horizon expected counts."""

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from time import perf_counter
from typing import Literal, Self

import numpy as np
import torch
from torch import Tensor, nn

from .contract import (
    BUCKET_COUNT,
    BUCKET_DURATION,
    HORIZON,
    DemandBucket,
    DemandCounts,
    DemandForecast,
    bucket_ends,
)
from .dataset import ForecastExample
from .evaluation import count_metrics
from .features import FeatureFrame
from .sequential import (
    NeuralInputs,
    NeuralPreprocessing,
    SequenceSchema,
    Standardizer,
    history_steps,
)
from .tabular import FEATURE_GROUPS, Float32Array, TabularSchema

MODEL_VERSION = "1"
LOG_RATE_MIN = -20.0
LOG_RATE_MAX = 8.0
Architecture = Literal["lstm", "tabular-mlp", "history-mlp", "tft"]


@dataclass(frozen=True, slots=True)
class NeuralConfig:
    architecture: Architecture = "lstm"
    lookback_minutes: int = 30
    hidden_size: int = 64
    layers: int = 1
    dropout: float = 0.1
    learning_rate: float = 0.001
    batch_size: int = 128
    weight_decay: float = 0.0001
    gradient_clip: float = 1.0
    max_epochs: int = 100
    patience: int = 10
    seed: int = 171
    attention_heads: int = 4

    def __post_init__(self) -> None:
        history_steps(self.lookback_minutes)
        if self.architecture not in ("lstm", "tabular-mlp", "history-mlp", "tft"):
            raise ValueError("Unknown neural forecasting architecture")
        for count in (
            self.hidden_size,
            self.layers,
            self.batch_size,
            self.max_epochs,
            self.patience,
            self.attention_heads,
        ):
            if type(count) is not int or count < 1:
                raise ValueError("Neural model sizes and training limits must be positive integers")
        if self.architecture.endswith("mlp") and self.layers != 1:
            raise ValueError("MLP controls require one layer")
        if self.architecture == "tft" and self.hidden_size % self.attention_heads:
            raise ValueError("TFT hidden size must be divisible by attention heads")
        if not (
            0 <= self.dropout < 1
            and all(isfinite(x) and x > 0 for x in (self.learning_rate, self.gradient_clip))
            and isfinite(self.weight_decay)
            and self.weight_decay >= 0
        ):
            raise ValueError("Invalid neural optimization settings")


class _DirectModel(nn.Module):
    def __init__(
        self, config: NeuralConfig, context_shape: tuple[int, ...], future_width: int, channels: int
    ) -> None:
        super().__init__()
        hidden = config.hidden_size
        self.recurrent = config.architecture == "lstm"
        if self.recurrent:
            self.encoder = nn.LSTM(context_shape[-1], hidden, config.layers, batch_first=True)
        else:
            self.encoder = nn.Sequential(
                nn.Flatten(1), nn.Linear(int(np.prod(context_shape)), hidden), nn.SiLU()
            )
        self.head = nn.Sequential(
            nn.Linear(hidden + future_width + 1, 64),
            nn.SiLU(),
            nn.Dropout(config.dropout),
            nn.Linear(64, channels),
        )
        self.register_buffer("horizons", torch.arange(1, BUCKET_COUNT + 1).float() / BUCKET_COUNT)

    def forward(self, context: Tensor, future: Tensor) -> Tensor:
        if self.recurrent:
            _, (hidden, _) = self.encoder(context)
            encoding = hidden[-1]
        else:
            encoding = self.encoder(context)
        rows = encoding[:, None, :].expand(-1, BUCKET_COUNT, -1)
        horizons = self.horizons[None, :, None].expand(len(context), -1, -1)
        return self.head(torch.cat((rows, future, horizons), dim=-1)).clamp(
            LOG_RATE_MIN, LOG_RATE_MAX
        )

    @property
    def output_layer(self) -> nn.Linear:
        return self.head[-1]


def _make_model(
    config: NeuralConfig, schema: SequenceSchema, context_shape: tuple[int, ...], future_width: int
) -> nn.Module:
    if config.architecture == "tft":
        from .tft import TFTModel

        return TFTModel(config, schema)
    return _DirectModel(config, context_shape, future_width, len(schema.tabular.channels))


@dataclass(frozen=True, slots=True)
class EpochMetrics:
    epoch: int
    training_nll: float
    training_probe_deviance: float
    validation_nll: float
    validation_deviance: float
    learning_rate: float
    mean_gradient_norm: float
    max_gradient_norm: float
    seconds: float


@dataclass(frozen=True, slots=True)
class NeuralTraining:
    training_origins: int
    validation_origins: int
    training_probe_origins: int
    parameter_count: int
    selected_epoch: int
    epochs: tuple[EpochMetrics, ...]


@dataclass(frozen=True, slots=True)
class _Fitted:
    schema: SequenceSchema
    preprocessing: NeuralPreprocessing
    model: nn.Module
    context_shape: tuple[int, ...]
    future_width: int
    training: NeuralTraining


def _tensors(inputs: NeuralInputs) -> tuple[Tensor, Tensor]:
    if not (np.isfinite(inputs.context).all() and np.isfinite(inputs.future).all()):
        raise ValueError("Normalized model inputs must be finite")
    return torch.from_numpy(inputs.context), torch.from_numpy(inputs.future)


@torch.inference_mode()
def _score(
    model: nn.Module, context: Tensor, future: Tensor, targets: Tensor, batch_size: int
) -> tuple[float, float]:
    logits = torch.cat(
        [
            model(x, f)
            for x, f in zip(context.split(batch_size), future.split(batch_size), strict=True)
        ]
    )
    nll = nn.functional.poisson_nll_loss(logits, targets, log_input=True)
    return float(nll), count_metrics(targets.numpy(), logits.exp().numpy())["mean_poisson_deviance"]


class NeuralDemandProvider:
    """Train or load direct Poisson neural models behind ForecastProvider."""

    def __init__(
        self,
        config: NeuralConfig = NeuralConfig(),
        *,
        feature_groups: tuple[str, ...] = FEATURE_GROUPS,
    ) -> None:
        self.config = config
        self.feature_groups = feature_groups
        self._fitted: _Fitted | None = None

    def _state(self) -> _Fitted:
        if self._fitted is None:
            raise RuntimeError("Fit or load the neural demand provider before use")
        return self._fitted

    @property
    def metadata(self) -> NeuralTraining:
        return self._state().training

    def fit(
        self, training: tuple[ForecastExample, ...], *, validation: tuple[ForecastExample, ...]
    ) -> Self:
        if not training or not validation:
            raise ValueError("Neural training needs a separate early-stopping partition")
        if max(e.origin for e in training) + HORIZON > min(e.origin for e in validation):
            raise ValueError("Early-stopping origins must follow the training horizons")
        if any(
            bucket.open_seconds != BUCKET_DURATION.total_seconds()
            for partition in (training, validation)
            for e in partition
            for bucket in e.features.upcoming
        ):
            raise ValueError("Neural fitting requires complete in-service horizons")
        config = self.config
        schema = SequenceSchema.from_frame(
            training[0].features,
            lookback_minutes=config.lookback_minutes,
            uses_history=config.architecture != "tabular-mlp",
            groups=self.feature_groups,
        )
        raw_train, y = schema.labeled(training)
        raw_validation, val_y = schema.labeled(validation)
        preprocessing = NeuralPreprocessing.fit(raw_train)
        x, f = _tensors(preprocessing.transform(raw_train))
        val_x, val_f = _tensors(preprocessing.transform(raw_validation))
        context_shape = tuple(x.shape[1:])
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(config.seed)
            model, metadata = self._train(
                schema,
                context_shape,
                (x, f, torch.from_numpy(y)),
                (val_x, val_f, torch.from_numpy(val_y)),
            )
        self._fitted = _Fitted(schema, preprocessing, model, context_shape, f.shape[-1], metadata)
        return self

    def _train(
        self,
        schema: SequenceSchema,
        context_shape: tuple[int, ...],
        training: tuple[Tensor, Tensor, Tensor],
        validation: tuple[Tensor, Tensor, Tensor],
    ) -> tuple[nn.Module, NeuralTraining]:
        config = self.config
        x, f, y = training
        model = _make_model(config, schema, context_shape, f.shape[-1])
        with torch.no_grad():
            # Start near the marginal training rate, with half a pseudo-count per channel.
            mean = (y.sum(dim=(0, 1)) + 0.5) / (len(y) * BUCKET_COUNT + 1)
            model.output_layer.bias.copy_(mean.log().clamp(LOG_RATE_MIN, LOG_RATE_MAX))
        optimizer = torch.optim.AdamW(
            model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
        )
        criterion = nn.PoissonNLLLoss(log_input=True)
        rng = torch.Generator().manual_seed(config.seed)
        probe_indices = torch.randperm(len(y), generator=rng)[: min(1024, len(y))]
        probe = (x[probe_indices], f[probe_indices], y[probe_indices])
        best_score = float("inf")
        epochs = []
        for epoch in range(1, config.max_epochs + 1):
            started = perf_counter()
            model.train()
            total_loss = 0.0
            gradients = []
            for indices in torch.randperm(len(y), generator=rng).split(config.batch_size):
                optimizer.zero_grad(set_to_none=True)
                loss = criterion(model(x[indices], f[indices]), y[indices])
                loss.backward()
                norm = nn.utils.clip_grad_norm_(
                    model.parameters(), config.gradient_clip, error_if_nonfinite=True
                )
                optimizer.step()
                gradients.append(float(norm))
                total_loss += float(loss.detach()) * len(indices)
            model.eval()
            validation_nll, validation_deviance = _score(model, *validation, config.batch_size)
            _, train_deviance = _score(model, *probe, config.batch_size)
            epochs.append(
                EpochMetrics(
                    epoch,
                    total_loss / len(y),
                    train_deviance,
                    validation_nll,
                    validation_deviance,
                    config.learning_rate,
                    sum(gradients) / len(gradients),
                    max(gradients),
                    perf_counter() - started,
                )
            )
            if validation_deviance < best_score:
                best_score = validation_deviance
                best_epoch = epoch
                best_weights = deepcopy(model.state_dict())
            if epoch - best_epoch >= config.patience:
                break
        model.load_state_dict(best_weights)
        return model, NeuralTraining(
            len(y),
            len(validation[-1]),
            len(probe_indices),
            sum(p.numel() for p in model.parameters()),
            best_epoch,
            tuple(epochs),
        )

    @torch.inference_mode()
    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        return self.predict_many((features,), generated_at=(generated_at,))[0]

    @torch.inference_mode()
    def predict_many(
        self, features: tuple[FeatureFrame, ...], *, generated_at: tuple[datetime, ...]
    ) -> tuple[DemandForecast, ...]:
        """Score independent origins together. Each origin gets its own initial state."""
        state = self._state()
        if not features:
            if generated_at:
                raise ValueError("Each origin requires a generation time")
            return ()
        inputs = state.preprocessing.transform(state.schema.inputs(features))
        rates: Float32Array = state.model(*_tensors(inputs)).exp().numpy()
        exposure = np.asarray([[b.open_seconds for b in frame.upcoming] for frame in features])
        rates = rates * np.clip(exposure[..., None] / BUCKET_DURATION.total_seconds(), 0, 1)
        return tuple(
            DemandForecast(
                at,
                frame.cutoff,
                self.config.architecture,
                MODEL_VERSION,
                frame.categories,
                tuple(
                    DemandBucket(end, DemandCounts(float(row[0]), tuple(map(float, row[1:]))))
                    for end, row in zip(bucket_ends(frame.cutoff), origin_rates, strict=True)
                ),
            )
            for frame, origin_rates, at in zip(features, rates, generated_at, strict=True)
        )

    def save(self, path: Path) -> None:
        state = self._state()
        torch.save(
            {
                "version": MODEL_VERSION,
                "config": asdict(self.config),
                "tabular": asdict(state.schema.tabular),
                "context_shape": state.context_shape,
                "future_width": state.future_width,
                "training": asdict(state.training),
                "preprocessing": {
                    name: {"mean": scale.mean.tolist(), "scale": scale.scale.tolist()}
                    for name, scale in (
                        ("context", state.preprocessing.context),
                        ("future", state.preprocessing.future),
                    )
                },
                "weights": state.model.state_dict(),
            },
            path,
        )

    @torch.inference_mode()
    def tft_diagnostics(self, features: FeatureFrame) -> dict:
        """Return one origin's TFT variable weights and temporal attention."""
        if self.config.architecture != "tft":
            raise ValueError("TFT diagnostics require a fitted TFT")
        state = self._state()
        inputs = state.preprocessing.transform(state.schema.inputs((features,)))
        return state.model.diagnostics(*_tensors(inputs))

    @classmethod
    def load(cls, path: Path) -> Self:
        payload = torch.load(path, map_location="cpu", weights_only=True)
        if payload["version"] != MODEL_VERSION:
            raise ValueError("Unsupported neural forecasting checkpoint version")
        config = NeuralConfig(**payload["config"])
        tabular = TabularSchema(**payload["tabular"])
        schema = SequenceSchema(
            tabular, history_steps(config.lookback_minutes), config.architecture != "tabular-mlp"
        )
        preprocessing = NeuralPreprocessing(
            **{
                name: Standardizer(
                    np.asarray(entry["mean"], np.float32), np.asarray(entry["scale"], np.float32)
                )
                for name, entry in payload["preprocessing"].items()
            }
        )
        context_shape, future_width = payload["context_shape"], payload["future_width"]
        with torch.random.fork_rng(devices=[]):
            model = _make_model(config, schema, context_shape, future_width)
        model.load_state_dict(payload["weights"])
        model.eval()
        history = payload["training"]
        history["epochs"] = tuple(EpochMetrics(**epoch) for epoch in history["epochs"])
        provider = cls(config, feature_groups=tabular.groups)
        provider._fitted = _Fitted(
            schema, preprocessing, model, context_shape, future_width, NeuralTraining(**history)
        )
        return provider
