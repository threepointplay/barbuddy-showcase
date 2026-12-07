# BarBuddy proprietary source excerpts. For evaluation only. See NOTICE.md.
# The recurrent branch uses a recent history tensor. The MLP controls share the head.
# Config, preprocessing, fit loop and checkpoint management are omitted.
from __future__ import annotations

import numpy as np
import torch
from torch import Tensor, nn

BUCKET_COUNT = 10
# Private log-rate bounds and count_metrics are supplied by the application.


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
