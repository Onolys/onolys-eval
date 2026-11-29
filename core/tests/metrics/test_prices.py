"""Price calculation preserves reported provider costs and counts cached input once."""

import pytest

from onolys_eval.metrics.prices import CostEstimate, PriceBook


def test_reported_zero_wins_over_unknown_model():
    assert PriceBook({}).estimate({"cost_usd": 0, "input_tokens": 100}, "unknown") == (
        CostEstimate(0.0, False, "usage.cost_usd"))


def test_token_cost_preserves_rate_provenance_without_adding_cache_twice():
    book = PriceBook({"model": {"input_usd_per_million": 2, "output_usd_per_million": 4,
                                "source": "test rates", "rate_as_of": "2026-11-01"}})
    assert book.estimate({"input_tokens": 1_000_000, "output_tokens": 500_000,
                          "cached_input_tokens": 300_000}, "model") == (
        CostEstimate(4.0, True, "test rates", "2026-11-01"))
    assert book.estimate({}, "unknown").cost_usd is None


@pytest.mark.parametrize("rate", [-1, float("inf"), float("nan")])
def test_invalid_rates_are_rejected(rate):
    with pytest.raises(ValueError, match="finite and non-negative"):
        PriceBook({"model": {"input_usd_per_million": rate,
                              "output_usd_per_million": 1}}).estimate({}, "model")
