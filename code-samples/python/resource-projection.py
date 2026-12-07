# BarBuddy proprietary source excerpt with omissions. For evaluation only. See NOTICE.md.
# Adapted excerpt of the inner calculation for a single arrival cohort. The venue, recipe mix and coefficients
# are supplied by the private projector. The projection result and diagnostics are omitted.
from __future__ import annotations

from math import fsum


class ResourceProjector:
    def _project_first_cohort(
        self,
        source: ForecastInput,
        known: tuple[tuple[int, tuple[float, ...], tuple[tuple[int, float], ...]], ...],
    ) -> tuple[tuple[float, ...], tuple[float, ...]]:
        forecast = source.forecast
        for bucket in forecast.buckets:
            counts = bucket.counts.drinks
            by_recipe = [0.0] * len(self._recipes)
            for i, _, weights in known:
                for index, weight in weights:
                    by_recipe[index] = counts[i] * weight
            workload = tuple(
                fsum(counts[i] * coeff[j] for i, coeff, _ in known)
                for j in range(len(self._resources))
            )
            # Editorial return for this one-cohort excerpt. Projection assembly is omitted.
            return tuple(by_recipe), workload
        return (), ()
