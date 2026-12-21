"""Pick the paper broker from settings."""

from __future__ import annotations

from stockagent.config import Settings
from stockagent.trading.broker import AlpacaBroker, Broker
from stockagent.trading.sim import SimulatedBroker


def make_broker(settings: Settings) -> Broker:
    if settings.broker == "alpaca":
        return AlpacaBroker(settings)
    return SimulatedBroker(settings.data_dir / "paper" / "account.json", settings.sim_start_cash)
