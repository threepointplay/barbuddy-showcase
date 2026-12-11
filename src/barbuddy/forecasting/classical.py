"""Optional scikit-learn and XGBoost providers for direct forecasting."""

from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from platform import python_version
from typing import TYPE_CHECKING, ClassVar, Literal, Protocol, Self

import joblib
import numpy as np
from numpy.typing import NDArray

from .contract import (
    BUCKET_COUNT,
    DemandBucket,
    DemandCounts,
    DemandForecast,
    ForecastComputation,
    bucket_ends,
)
from .dataset import ForecastExample
from .features import FeatureFrame
from .tabular import FEATURE_GROUPS, Float32Array, TabularSchema

if TYPE_CHECKING:
    from xgboost import XGBRegressor

MODEL_VERSION = "1"


@dataclass(frozen=True, slots=True)
class RandomForestConfig:
    model_id: ClassVar[str] = "random-forest"
    n_estimators: int = 80
    max_depth: int | None = 9
    min_samples_leaf: int = 5
    max_features: float = 0.8
    criterion: Literal["squared_error", "poisson"] = "squared_error"
    seed: int = 42
    n_jobs: int = 2
    origin_limit: int = 5_000


@dataclass(frozen=True, slots=True)
class SVRConfig:
    model_id: ClassVar[str] = "svr"
    c: float = 2.0
    epsilon: float = 0.1
    gamma: float | Literal["scale", "auto"] = "scale"
    kernel: Literal["rbf", "linear", "poly", "sigmoid"] = "rbf"
    cache_size_mb: float = 128
    seed: int = 42
    origin_limit: int = 160


@dataclass(frozen=True, slots=True)
class XGBoostConfig:
    model_id: ClassVar[str] = "xgboost"
    n_estimators: int = 110
    learning_rate: float = 0.08
    max_depth: int = 5
    min_child_weight: float = 4.0
    subsample: float = 0.85
    colsample_bytree: float = 0.85
    reg_alpha: float = 0.0
    reg_lambda: float = 2.0
    early_stopping_rounds: int | None = 10
    seed: int = 42
    n_jobs: int = 2
    origin_limit: int = 2_000
    validation_origin_limit: int = 384


type ClassicalConfig = RandomForestConfig | SVRConfig | XGBoostConfig


class _Estimator(Protocol):
    def predict(self, features: Float32Array) -> NDArray: ...


@dataclass(frozen=True, slots=True)
class TrainingMetadata:
    model_id: str
    model_version: str
    training_origins: int
    training_rows: int
    validation_origins: int
    validation_rows: int
    active_outputs: int
    best_boosting_round: int | None
    versions: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class _Fitted:
    schema: TabularSchema
    active_outputs: NDArray[np.bool_]
    estimator: _Estimator | None
    metadata: TrainingMetadata


def _versions(config: ClassicalConfig) -> tuple[tuple[str, str], ...]:
    library = "xgboost" if isinstance(config, XGBoostConfig) else "scikit-learn"
    return (
        ("python", python_version()),
        *((name, version(name)) for name in ("numpy", "joblib", library)),
    )


def _fit_forest(config: RandomForestConfig, x: Float32Array, y: Float32Array) -> _Estimator:
    from sklearn.ensemble import RandomForestRegressor

    forest = RandomForestRegressor(
        n_estimators=config.n_estimators,
        max_depth=config.max_depth,
        min_samples_leaf=config.min_samples_leaf,
        max_features=config.max_features,
        criterion=config.criterion,
        random_state=config.seed,
        n_jobs=config.n_jobs,
    )
    forest.fit(x, y[:, 0] if y.shape[1] == 1 else y)
    # A single-origin prediction is faster without per-call thread scheduling.
    forest.n_jobs = 1
    return forest


def _fit_svr(config: SVRConfig, x: Float32Array, y: Float32Array) -> _Estimator:
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVR

    svr = make_pipeline(
        StandardScaler(),
        SVR(
            C=config.c,
            epsilon=config.epsilon,
            gamma=config.gamma,
            kernel=config.kernel,
            cache_size=config.cache_size_mb,
        ),
    )
    return svr.fit(x, y)


def _fit_xgboost(
    config: XGBoostConfig,
    x: Float32Array,
    y: Float32Array,
    validation: list[tuple[Float32Array, Float32Array]],
) -> "XGBRegressor":
    from xgboost import XGBRegressor

    model = XGBRegressor(
        objective="count:poisson",
        tree_method="hist",
        device="cpu",
        eval_metric="poisson-nloglik",
        n_estimators=config.n_estimators,
        learning_rate=config.learning_rate,
        max_depth=config.max_depth,
        min_child_weight=config.min_child_weight,
        subsample=config.subsample,
        colsample_bytree=config.colsample_bytree,
        reg_alpha=config.reg_alpha,
        reg_lambda=config.reg_lambda,
        early_stopping_rounds=config.early_stopping_rounds,
        random_state=config.seed,
        n_jobs=config.n_jobs,
        importance_type="gain",
    )
    return model.fit(x, y, eval_set=validation or None, verbose=False)


class ClassicalProvider:
    """Fit one shared estimator and expose the existing ForecastProvider contract."""

    def __init__(
        self, config: ClassicalConfig, *, feature_groups: tuple[str, ...] = FEATURE_GROUPS
    ):
        self._config = config
        self._feature_groups = feature_groups
        self._fitted: _Fitted | None = None

    @property
    def config(self) -> ClassicalConfig:
        return self._config

    @property
    def metadata(self) -> TrainingMetadata:
        return self._state().metadata

    def support_vector_count(self) -> int | None:
        """Return the size of the exact SVR kernel expansion, when applicable."""
        if not isinstance(self.config, SVRConfig):
            return None
        estimator = self._state().estimator
        return len(estimator.named_steps["svr"].support_) if estimator is not None else 0

    def _state(self) -> _Fitted:
        if self._fitted is None:
            raise ValueError("Fit or load the provider before using it")
        return self._fitted

    def fit(
        self, training: tuple[ForecastExample, ...], *, validation: tuple[ForecastExample, ...] = ()
    ) -> Self:
        config = self.config
        n = len(training)
        if not 0 < n <= config.origin_limit:
            raise ValueError("Training origins must be nonempty and within the configured budget")
        if validation and (
            not isinstance(config, XGBoostConfig) or config.early_stopping_rounds is None
        ):
            raise ValueError("Validation is only used for XGBoost early stopping")
        if validation and min(e.origin for e in validation) < max(
            e.targets[-1].ends_at for e in training
        ):
            raise ValueError("Validation origins must follow the training target windows")

        schema = TabularSchema.from_frame(training[0].features, self._feature_groups)
        x, y = schema.native(training)
        active = (y > 0).any(axis=0)
        active.setflags(write=False)
        estimator = None
        best_round = None
        validation_rows = 0
        if isinstance(config, XGBoostConfig) and len(validation) > config.validation_origin_limit:
            raise ValueError("Validation origins exceed the XGBoost budget")
        if active.any():
            if isinstance(config, RandomForestConfig):
                estimator = _fit_forest(config, x, y[:, active])
            elif isinstance(config, SVRConfig):
                estimator = _fit_svr(config, schema.pooled_features(x), y.reshape(-1))
            else:
                evaluation = []
                if config.early_stopping_rounds is not None:
                    if not validation:
                        raise ValueError("XGBoost early stopping requires a validation partition")
                    vx, vy = schema.native(validation)
                    validation_rows = vy.size
                    evaluation.append((schema.pooled_features(vx), vy.reshape(-1)))
                boosted = _fit_xgboost(config, schema.pooled_features(x), y.reshape(-1), evaluation)
                if evaluation:
                    best_round = boosted.best_iteration + 1
                estimator = boosted
        metadata = TrainingMetadata(
            config.model_id,
            MODEL_VERSION,
            n,
            (n if isinstance(config, RandomForestConfig) else y.size)
            if estimator is not None
            else 0,
            len(validation) if validation_rows else 0,
            validation_rows,
            int(active.sum()),
            best_round,
            _versions(config),
        )
        self._fitted = _Fitted(schema, active, estimator, metadata)
        return self

    def predict_detailed(
        self, features: FeatureFrame, *, generated_at: datetime
    ) -> ForecastComputation:
        state = self._state()
        schema = state.schema
        x = schema.features((features,))
        prediction = np.zeros(schema.output_size, dtype=float)
        if state.estimator is not None:
            native = isinstance(self.config, RandomForestConfig)
            raw = np.asarray(state.estimator.predict(x if native else schema.pooled_features(x)))
            size = state.metadata.active_outputs if native else schema.output_size
            expected_shape = (1, size) if native and size > 1 else ((1,) if native else (size,))
            if raw.shape != expected_shape or not np.isfinite(raw).all():
                raise ValueError("Provider returned an invalid shape or nonfinite estimate")
            if native:
                prediction[state.active_outputs] = raw.reshape(-1)
            else:
                prediction[:] = raw
        clipped = int(np.count_nonzero(prediction < 0))
        raw_counts = tuple(
            tuple(row) for row in prediction.reshape(BUCKET_COUNT, len(schema.channels)).tolist()
        )
        np.maximum(prediction, 0, out=prediction)
        prediction[~state.active_outputs] = 0
        matrix = prediction.reshape(BUCKET_COUNT, len(schema.channels))
        for row, bucket in zip(matrix, features.upcoming, strict=True):
            if bucket.open_seconds == 0:
                row.fill(0)
        buckets = tuple(
            DemandBucket(end, DemandCounts(float(row[0]), tuple(float(value) for value in row[1:])))
            for end, row in zip(bucket_ends(features.cutoff), matrix, strict=True)
        )
        return ForecastComputation(
            DemandForecast(
                generated_at,
                features.cutoff,
                state.metadata.model_id,
                state.metadata.model_version,
                schema.categories,
                buckets,
            ),
            clipped,
            raw_counts,
        )

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        return self.predict_detailed(features, generated_at=generated_at).forecast

    def feature_importance(self) -> dict[str, float] | None:
        """Return impurity importance for the forest or normalized gain for XGBoost."""
        state = self._state()
        if isinstance(self.config, SVRConfig):
            return None
        names = (
            state.schema.pooled_names
            if isinstance(self.config, XGBoostConfig)
            else state.schema.feature_names
        )
        weights = getattr(state.estimator, "feature_importances_", np.zeros(len(names)))
        return {name: float(weight) for name, weight in zip(names, weights, strict=True)}

    def save(self, path: Path) -> None:
        state = self._state()
        joblib.dump((MODEL_VERSION, self.config, state), path, compress=3)

    @classmethod
    def load(cls, path: Path) -> Self:
        """Load a trusted local artifact in the same dependency environment."""
        artifact_version, config, state = joblib.load(path)
        if artifact_version != MODEL_VERSION:
            raise ValueError("Incompatible forecasting artifact format")
        provider = cls(config, feature_groups=state.schema.groups)
        provider._fitted = state
        return provider
