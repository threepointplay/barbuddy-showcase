"""Adapt PyTorch Forecasting's TFT to cutoff-safe tensors and Poisson log-rates."""

import torch
from pytorch_forecasting import TemporalFusionTransformer
from pytorch_forecasting.metrics import PoissonLoss
from torch import Tensor, nn

from .contract import BUCKET_COUNT
from .neural import LOG_RATE_MAX, LOG_RATE_MIN, NeuralConfig
from .sequential import SequenceSchema


class _LogRateTFT(TemporalFusionTransformer):
    def transform_output(self, prediction: Tensor, *args: object, **kwargs: object) -> Tensor:
        # The shared trainer consumes raw log-rates. Targets never enter forward().
        return prediction


class TFTModel(nn.Module):
    def __init__(self, config: NeuralConfig, schema: SequenceSchema) -> None:
        super().__init__()
        tabular = schema.tabular
        groups = tabular.groups
        self.history_names = (
            "in_service",
            *(("observed_seconds",) if "calendar" in groups else ()),
            *(tabular.channels if "pos" in groups else ()),
            *(
                ("seated_covers", "seating_observed")
                if {"seating", "reservations"} & set(groups)
                else ()
            ),
        )
        self.future_names = (
            *tabular.local_covariates,
            *(name for name in tabular.feature_names if name.startswith("weekday_")),
            "horizon_fraction",
        )
        encoder = [f"history_{i}" for i in range(len(self.history_names))]
        decoder = [f"known_{i}" for i in range(len(self.future_names))]
        self.network = _LogRateTFT(
            hidden_size=config.hidden_size,
            attention_head_size=config.attention_heads,
            lstm_layers=config.layers,
            dropout=config.dropout,
            hidden_continuous_size=min(8, config.hidden_size),
            max_encoder_length=schema.steps,
            output_size=len(tabular.channels),
            loss=PoissonLoss(),
            time_varying_reals_encoder=encoder,
            time_varying_reals_decoder=decoder,
            x_reals=encoder + decoder,
        )
        self.register_buffer("horizons", torch.arange(1, BUCKET_COUNT + 1).float() / BUCKET_COUNT)

    @property
    def output_layer(self) -> nn.Linear:
        return self.network.output_layer

    def _output(self, context: Tensor, future: Tensor):
        n, steps, history_width = context.shape
        horizons = self.horizons.view(1, -1, 1).expand(n, -1, -1)
        known = torch.cat((future, horizons), dim=-1)
        # Pack only service rows. At opening a single zero row represents empty history.
        length = (context[..., 0] > 0).sum(dim=1).clamp(min=1)
        index = (torch.arange(steps, device=context.device) + (steps - length[:, None])) % steps
        context = context.gather(1, index[..., None].expand(-1, -1, history_width))
        steps = int(length.max())
        context = context[:, :steps]
        return self.network(
            {
                "encoder_cont": torch.cat(
                    (context, context.new_zeros(n, steps, known.size(-1))), -1
                ),
                "decoder_cont": torch.cat(
                    (future.new_zeros(n, BUCKET_COUNT, history_width), known), -1
                ),
                "encoder_cat": context.new_empty((n, steps, 0), dtype=torch.long),
                "decoder_cat": context.new_empty((n, BUCKET_COUNT, 0), dtype=torch.long),
                "encoder_lengths": length,
                "decoder_lengths": torch.full_like(length, BUCKET_COUNT),
                "target_scale": None,
            }
        )

    def forward(self, context: Tensor, future: Tensor) -> Tensor:
        return self._output(context, future).prediction.clamp(LOG_RATE_MIN, LOG_RATE_MAX)

    def diagnostics(self, context: Tensor, future: Tensor) -> dict:
        out = self._output(context, future)
        length = int(out.encoder_lengths[0])
        return {
            "encoder_variable_weights": dict(
                zip(
                    self.history_names,
                    out.encoder_variables[0, :length, 0].mean(0).tolist(),
                    strict=True,
                )
            ),
            "decoder_variable_weights": dict(
                zip(self.future_names, out.decoder_variables[0, :, 0].mean(0).tolist(), strict=True)
            ),
            "encoder_attention_by_horizon": out.encoder_attention[0, :, :, :length]
            .mean(1)
            .tolist(),
            "preceding_decoder_attention_by_horizon": out.decoder_attention[0].mean(1).tolist(),
        }
