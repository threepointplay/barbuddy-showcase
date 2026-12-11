from math import log, sqrt

import pytest


def test_common_metrics_include_zero_and_missed_counts():
    pytest.importorskip("numpy")
    from barbuddy.forecasting.evaluation import POISSON_MEAN_FLOOR, count_metrics

    score = count_metrics([0, 2, 0], [0, 0, 1])
    assert score["count"] == 3
    assert score["mae"] == 1
    assert score["rmse"] == pytest.approx(sqrt(5 / 3))
    assert score["bias"] == pytest.approx(-1 / 3)
    expected = 2 * (2 * POISSON_MEAN_FLOOR - 2 + 2 * log(2 / POISSON_MEAN_FLOOR) + 1) / 3
    assert score["mean_poisson_deviance"] == pytest.approx(expected)
    assert score["fraction_floored"] == pytest.approx(2 / 3)
    assert count_metrics(0, 0)["mean_poisson_deviance"] == 2 * POISSON_MEAN_FLOOR
    for invalid in ([1], [1, -1], [float("nan"), 2]):
        with pytest.raises(ValueError, match="finite nonnegative counts"):
            count_metrics([0, 1], invalid)
