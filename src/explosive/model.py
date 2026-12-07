"""The three conditions — pure, standard library only.

On the analysis day:

    1. doji      |close − open| > 0  and  (upper shadow > 2 × body
                                          or lower shadow > 2 × body)
    2. volume    today's volume > the maximum of the previous `volume_window` days
    3. trend     the 20-day SMA rose more than `trend_rise` over `trend_window` days

The three are an AND. A long shadow says the session was fought over and the
losers were absorbed; the volume says the fight was real; the rising average
says it happened inside an advance rather than a bounce in a downtrend.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

__all__ = ["Bar", "Config", "Signal", "evaluate", "scan"]


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def entity(self) -> float:
        return abs(self.close - self.open)

    @property
    def upper(self) -> float:
        return self.high - max(self.open, self.close)

    @property
    def lower(self) -> float:
        return min(self.open, self.close) - self.low


@dataclass(frozen=True)
class Config:
    volume_window: int = 10
    trend_window: int = 5
    trend_rise: float = 0.03
    sma_window: int = 20
    shadow_multiple: float = 2.0
    min_history: int = 60


@dataclass(frozen=True)
class Signal:
    date: str
    selected: bool
    stage: str                      # "selected" or the first condition that failed
    body: float = 0.0
    shadow_ratio: float = 0.0       # max(upper, lower) / body
    volume_multiple: float = 0.0    # volume / max of the previous window
    trend_rise: float = 0.0
    sma: float = 0.0
    reasons: tuple[str, ...] = ()

    @property
    def metrics(self) -> dict:
        return {
            "body": self.body,
            "shadow_ratio": self.shadow_ratio,
            "volume_multiple": self.volume_multiple,
            "trend_rise": self.trend_rise,
            "sma": self.sma,
        }


def _sma(closes: Sequence[float], window: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    total = 0.0
    for i, value in enumerate(closes):
        total += value
        if i >= window:
            total -= closes[i - window]
        if i >= window - 1:
            out[i] = total / window
    return out


def evaluate(bars: Sequence[Bar], index: int, config: Config = Config()) -> Signal:
    """Run the three conditions on ``bars[index]``.

    All three metrics are computed before any gate is applied, so a rejected
    session still carries its shadow ratio, volume multiple and SMA slope —
    that is what makes the funnel and the scatter honest.
    """
    bar = bars[index]
    if index < config.min_history - 1:
        return Signal(bar.date, False, "insufficient_history")

    body = bar.entity
    if body == 0:
        return Signal(bar.date, False, "flat_body", body=0.0)

    shadow_ratio = max(bar.upper, bar.lower) / body

    window = bars[index - config.volume_window: index]
    prior_max = max((b.volume for b in window), default=0.0)
    multiple = bar.volume / prior_max if prior_max else 0.0

    closes = [b.close for b in bars[: index + 1]]
    sma = _sma(closes, config.sma_window)
    start = index - config.trend_window
    trend = 0.0
    sma_now = sma[index] or 0.0
    if start >= 0 and sma[start] and sma[index]:
        trend = (sma[index] - sma[start]) / sma[start]

    metrics = dict(body=body, shadow_ratio=shadow_ratio,
                   volume_multiple=multiple, trend_rise=trend, sma=sma_now)

    if not (bar.upper > config.shadow_multiple * body
            or bar.lower > config.shadow_multiple * body):
        return Signal(bar.date, False, "short_shadow", **metrics)
    if len(window) < config.volume_window:
        return Signal(bar.date, False, "insufficient_history", **metrics)
    if bar.volume <= prior_max:
        return Signal(bar.date, False, "volume", **metrics)
    if trend < config.trend_rise:
        return Signal(bar.date, False, "trend", **metrics)

    return Signal(bar.date, True, "selected", **metrics)


def scan(bars: Sequence[Bar], config: Config = Config()) -> list[Signal]:
    """Evaluate every session with enough history."""
    return [evaluate(bars, i, config) for i in range(len(bars))]
