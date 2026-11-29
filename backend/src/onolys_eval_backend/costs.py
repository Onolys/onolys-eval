"""Load backend pricing configuration and project pinned cell usage."""

from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path

import yaml
from onolys_eval.metrics.prices import CostEstimate
from onolys_eval.metrics.prices import PriceBook as TokenPriceBook


class PriceBook(TokenPriceBook):
    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> 'PriceBook':
        if path is None:
            resource = files('onolys_eval_backend').joinpath('prices.yaml')
            # Editable source checkouts keep the hand-maintained file at backend root.
            text = (resource.read_text() if resource.is_file()
                    else Path(__file__).resolve().parents[2].joinpath('prices.yaml').read_text())
        else:
            text = Path(path).read_text()
        data = yaml.safe_load(text) or {}
        return cls(data.get('models', {}))



def estimate_route_cost(prices: PriceBook, run_doc: Mapping) -> CostEstimate:
    """Price saved cell usage with its pinned route; provider cost (even 0) wins."""
    usage = run_doc.get('usage') or {}
    route = run_doc['route_snapshot']['route']
    return prices.estimate(usage, route.get('litellm_id', ''))
