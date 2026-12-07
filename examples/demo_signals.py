"""Offline demo: a synthetic tape with planted doji-and-volume sessions, five figures.

No network. The generator switches between quiet, trending and hot regimes and
plants the pattern the screen looks for inside the hot ones, so the figures have
something to show.

    python examples/demo_signals.py
"""

from __future__ import annotations

import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from src.explosive.model import Bar, Config, evaluate, scan  # noqa: E402

FIG_DIR = Path(__file__).resolve().parent / "figures"
SESSIONS = 2000
SEED = 11
START = date(2018, 1, 2)

SURFACE, INK, SECOND, MUTED = "#fcfcfb", "#0b0b0b", "#52514e", "#898781"
GRID, BASELINE = "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, AQUA, RED, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#d03b3b", "#eda100"

STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": SECOND,
    "text.color": INK,
    "xtick.color": MUTED,
    "ytick.color": SECOND,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
}


# --------------------------------------------------------------------- data
def build_tape(seed: int = SEED, sessions: int = SESSIONS) -> list[Bar]:
    rng = random.Random(seed)
    days, day = [], START
    while len(days) < sessions:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)

    bars: list[Bar] = []
    price = 20.0
    base_volume = 2.0e6
    for i, day in enumerate(days):
        regime = (i // 70) % 5
        drift, vol = [(0.0012, 0.013), (0.0002, 0.010), (0.0070, 0.024),
                      (-0.0010, 0.016), (0.0035, 0.018)][regime]
        hot = regime in (2, 4)

        planted = hot and i % 11 == 3 and i > 60
        if planted:
            open_ = price * (1 + rng.gauss(0, 0.004))
            close = open_ * (1 + rng.gauss(0, 0.0012))
            body = abs(close - open_)
            reach = max(0.03, body / max(open_, 1e-9)) * 3.2
            if rng.random() < 0.5:
                high = max(open_, close) * (1 + reach)
                low = min(open_, close) * (1 - rng.uniform(0.002, 0.006))
            else:
                high = max(open_, close) * (1 + rng.uniform(0.002, 0.006))
                low = min(open_, close) * (1 - reach)
            volume = base_volume * rng.uniform(3.0, 7.0)
            price = close
        else:
            open_ = price * (1 + rng.gauss(0, vol * 0.3))
            close = open_ * math.exp(drift + vol * rng.gauss(0, 1))
            span = abs(rng.gauss(0, vol * 0.6))
            high = max(open_, close) * (1 + span)
            low = min(open_, close) * (1 - span * 0.8)
            volume = base_volume * math.exp(rng.gauss(0, 0.35))
            price = close

        bars.append(Bar(day.isoformat(), round(open_, 2), round(high, 2),
                        round(low, 2), round(close, 2), round(volume, 0)))
    return bars


# ------------------------------------------------------------------ figures
def _fig(w, h):
    plt.rcParams.update(STYLE)
    return plt.figure(figsize=(w, h), dpi=170)


def _clean(ax, axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if axis:
        ax.grid(True, axis=axis, color=GRID, linewidth=0.7)
        ax.set_axisbelow(True)


def _header(fig, title, subtitle, meta, x=0.065, y=0.955):
    fig.text(x, y, title, fontsize=17, fontweight="semibold", color=INK, ha="left", va="top")
    fig.text(x, y - 0.055, subtitle, fontsize=9.7, color=SECOND, ha="left", va="top")
    fig.text(0.985, y, meta, fontsize=8.2, color=MUTED, ha="right", va="top",
             family="DejaVu Sans Mono")


def fig_anatomy(bars, signals, path, half=20):
    selected = [i for i, s in enumerate(signals) if s.selected
                and half <= i < len(bars) - half]
    if not selected:
        return
    # prefer a textbook example, then the flattest surrounding window so the
    # candles fill the panel instead of being squashed by a steep rally
    candidates = [i for i in selected if signals[i].shadow_ratio >= 4
                  and signals[i].volume_multiple >= 2]
    candidates = candidates or selected
    center = min(candidates, key=lambda i: abs(bars[i + half].close / bars[i - half].close - 1))
    lo, hi = center - half, center + half
    window = list(range(lo, hi + 1))

    sma = [sum(b.close for b in bars[i - 19: i + 1]) / 20 if i >= 19 else None
           for i in window]

    fig = _fig(12.6, 6.8)
    ax = fig.add_axes([0.07, 0.42, 0.90, 0.34])
    axv = fig.add_axes([0.07, 0.13, 0.90, 0.22], sharex=ax)
    plt.setp(ax.get_xticklabels(), visible=False)

    for i in window:
        bar = bars[i]
        color = RED if bar.close >= bar.open else AQUA
        ax.plot([i, i], [bar.low, bar.high], color=color, linewidth=1.0, zorder=2)
        ax.plot([i - 0.30, i + 0.30], [bar.open, bar.open], color=color,
                linewidth=1.0, zorder=2)
        ax.plot([i - 0.30, i + 0.30], [bar.close, bar.close], color=color,
                linewidth=1.8, zorder=3)

    ax.plot(window, sma, color=ORANGE, linewidth=1.4, zorder=4)

    low = min(b.low for b in bars[lo: hi + 1])
    high = max(b.high for b in bars[lo: hi + 1])
    pad = (high - low) * 0.08
    ax.set_ylim(low - pad, high + pad * 2.6)

    bar = bars[center]
    ax.annotate("signal day", xy=(center + 0.4, bar.high), xytext=(center + 5, high + pad * 1.4),
                fontsize=8.2, color=SECOND,
                arrowprops=dict(arrowstyle="-", color=BASELINE, linewidth=0.8))
    ax.set_ylabel("price", fontsize=8.6)
    _clean(ax)
    ax.legend(handles=[Line2D([], [], color=ORANGE, linewidth=1.4, label="SMA 20")],
              loc="upper left", frameon=False, fontsize=7.8)

    prior = bars[center - 10: center]
    prior_max = max(b.volume for b in prior)
    volumes = [bars[i].volume / 1e6 for i in window]
    colors = [ORANGE if i == center else BASELINE for i in window]
    axv.bar(window, volumes, width=0.7, color=colors, edgecolor="none")
    axv.axhline(prior_max / 1e6, color=MUTED, linewidth=1.0, linestyle=(0, (4, 3)))
    axv.text(hi - 1, prior_max / 1e6 * 1.06, "max of the prior 10 sessions",
             fontsize=7.8, color=SECOND, ha="right")
    axv.set_ylabel("volume, millions", fontsize=8.6)
    _clean(axv)

    ticks = [lo, lo + (hi - lo) // 3, lo + 2 * (hi - lo) // 3, hi]
    axv.set_xticks(ticks)
    axv.set_xticklabels([bars[i].date[2:10] for i in ticks], fontsize=7.8)

    _header(fig, "A doji, a volume explosion, a rising average",
            "the long shadow says control changed hands; the bar says it was real; the SMA says it happened in an advance",
            f"synthetic · window around {bars[center].date}")
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_scatter(signals, path):
    rows = [s for s in signals if s.stage not in ("insufficient_history", "flat_body")]
    x = [min(s.shadow_ratio, 60) for s in rows]
    y = [max(min(s.volume_multiple, 25), 0.01) for s in rows]
    passed = [s.selected for s in rows]

    fig = _fig(9.8, 6.4)
    ax = fig.add_axes([0.10, 0.14, 0.82, 0.64])
    ax.axvspan(2.0, 70, color=AQUA, alpha=0.05, linewidth=0)
    ax.axhline(1.0, color=BASELINE, linewidth=1.0)
    ax.axvline(2.0, color=BASELINE, linewidth=1.0)

    failed = [(xi, yi) for xi, yi, ok in zip(x, y, passed) if not ok]
    hits = [(xi, yi) for xi, yi, ok in zip(x, y, passed) if ok]
    ax.scatter([p[0] for p in failed], [p[1] for p in failed], s=8, color=MUTED,
               alpha=0.25, edgecolor="none", zorder=2)
    ax.scatter([p[0] for p in hits], [p[1] for p in hits], s=34, color=ORANGE,
               edgecolor=SURFACE, linewidth=0.6, zorder=4)

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(0.2, 70)
    ax.set_ylim(0.02, 30)
    ax.set_xlabel("shadow ÷ body  (log)", fontsize=8.8)
    ax.set_ylabel("volume ÷ prior-10-day max  (log)", fontsize=8.8)
    ax.text(0.985, 0.965, "pass region", transform=ax.transAxes, ha="right", va="top",
            fontsize=8.6, color=SECOND)
    _clean(ax, "both")

    ax.legend(handles=[
        Line2D([], [], marker="o", markersize=7, linestyle="none", color=ORANGE,
               label="selected"),
        Line2D([], [], marker="o", markersize=5, linestyle="none", color=MUTED,
               label="rejected by one of the three"),
    ], loc="lower left", frameon=False, fontsize=7.8)

    _header(fig, "Two axes of the screen",
            "each dot is a session; the upper-right quadrant is where the shadow and the volume tests both pass",
            f"synthetic · {len(rows):,} sessions")
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_timeline(bars, signals, path):
    closes = [b.close for b in bars]
    hits = [(i, b.close) for i, (b, s) in enumerate(zip(bars, signals)) if s.selected]

    months: dict[str, list[int]] = {}
    for i, bar in enumerate(bars):
        months.setdefault(bar.date[:7], []).append(i)
    ordered = sorted(months)
    counts = {m: 0 for m in ordered}
    for i, _ in hits:
        counts[bars[i].date[:7]] += 1
    centers = [sum(months[m]) / len(months[m]) for m in ordered]
    widths = [max(len(months[m]) * 0.85, 1.0) for m in ordered]

    fig = _fig(13.2, 5.8)
    ax = fig.add_axes([0.07, 0.34, 0.90, 0.45])
    ax.semilogy(range(len(bars)), closes, color=INK, linewidth=1.1)
    ax.scatter([i for i, _ in hits], [c for _, c in hits], marker="v", s=44,
               color=ORANGE, edgecolor=SURFACE, linewidth=0.6, zorder=5)
    ax.set_ylabel("price (log)", fontsize=8.6)
    ax.set_xlim(0, len(bars))
    _clean(ax)
    first_of_year: dict[str, int] = {}
    for i, bar in enumerate(bars):
        first_of_year.setdefault(bar.date[:4], i)
    years = [first_of_year[y] for y in sorted(first_of_year)]
    ax.set_xticks(years)
    ax.set_xticklabels(sorted(first_of_year), fontsize=7.8)

    ax2 = fig.add_axes([0.07, 0.10, 0.90, 0.17], sharex=ax)
    ax2.bar(centers, [counts[m] for m in ordered], width=widths, color=BLUE,
            edgecolor="none")
    ax2.set_ylabel("signals / month", fontsize=8.0)
    ax2.set_xlim(0, len(bars))
    plt.setp(ax.get_xticklabels(), visible=False)
    _clean(ax2)

    _header(fig, "When the tape offers the pattern",
            "signals cluster inside hot stretches and disappear for months at a time",
            f"synthetic · {len(hits)} signals in {len(bars):,} sessions", x=0.065)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_funnel(signals, path):
    usable = [s for s in signals if s.stage not in ("insufficient_history", "flat_body")]
    total = len(usable)
    trend = sum(1 for s in usable if s.trend_rise >= 0.03)
    trend_shadow = sum(1 for s in usable if s.trend_rise >= 0.03 and s.shadow_ratio >= 2.0)
    selected = sum(1 for s in usable if s.selected)

    rows = [
        ("sessions examined", total, MUTED),
        ("+ SMA20 rising ≥ 3%", trend, MUTED),
        ("+ long shadow", trend_shadow, MUTED),
        ("+ volume above the prior max", selected, ORANGE),
    ]

    fig = _fig(9.8, 4.4)
    ax = fig.add_axes([0.33, 0.16, 0.60, 0.54])
    y = list(range(len(rows)))[::-1]
    values = [r[1] for r in rows]
    ax.barh(y, values, height=0.58, color=[r[2] for r in rows], edgecolor="none")
    for yi, (_, value, _) in zip(y, rows):
        ax.text(value + 25, yi, f"{value:,}", va="center", fontsize=9.0, color=SECOND)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.6)
    ax.set_xlim(0, total * 1.1)
    ax.set_xlabel("sessions still standing", fontsize=8.6)
    _clean(ax, "x")
    ax.tick_params(axis="y", length=0)

    _header(fig, "Each condition removes most of what is left",
            "stacked: an uptrend, then a long shadow inside it, then the volume",
            f"synthetic · {total:,} sessions", x=0.065)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_forward(bars, signals, path):
    closes = [b.close for b in bars]
    horizons = (1, 3, 5, 10)

    def forward(indices, h):
        out = []
        for i in indices:
            if i + h < len(closes):
                out.append((closes[i + h] / closes[i] - 1.0) * 100)
        return out

    hit_idx = [i for i, s in enumerate(signals) if s.selected and i + 10 < len(closes)]
    all_idx = list(range(60, len(closes) - 10))

    fig = _fig(9.8, 5.6)
    ax = fig.add_axes([0.10, 0.14, 0.82, 0.62])
    positions = np.arange(len(horizons))
    width = 0.34

    signal_data = [forward(hit_idx, h) for h in horizons]
    base_data = [forward(all_idx, h) for h in horizons]

    bp1 = ax.boxplot(signal_data, positions=positions - width / 2, widths=width * 0.85,
                     patch_artist=True, showfliers=False,
                     medianprops=dict(color=INK, linewidth=1.1),
                     boxprops=dict(facecolor=ORANGE, alpha=0.55, edgecolor=ORANGE),
                     whiskerprops=dict(color=ORANGE, linewidth=0.8),
                     capprops=dict(color=ORANGE, linewidth=0.8))
    bp2 = ax.boxplot(base_data, positions=positions + width / 2, widths=width * 0.85,
                     patch_artist=True, showfliers=False,
                     medianprops=dict(color=INK, linewidth=1.1),
                     boxprops=dict(facecolor=BASELINE, alpha=0.45, edgecolor=BASELINE),
                     whiskerprops=dict(color=MUTED, linewidth=0.8),
                     capprops=dict(color=MUTED, linewidth=0.8))
    ax.axhline(0, color=BASELINE, linewidth=0.9)
    ax.set_xticks(positions)
    ax.set_xticklabels([f"+{h}d" for h in horizons], fontsize=8.4)
    ax.set_ylabel("forward return, %", fontsize=8.8)
    ax.set_xlabel("trading days after the session", fontsize=8.6)
    _clean(ax)
    ax.legend(handles=[Patch(facecolor=ORANGE, alpha=0.55, label="signal days"),
                       Patch(facecolor=BASELINE, alpha=0.45, label="all sessions")],
              loc="upper left", frameon=False, fontsize=7.8)

    _header(fig, "What happened next, in this synthetic tape",
            "descriptive only: the same generator plants the pattern, so this is not a test of the rule",
            f"synthetic · {len(hit_idx)} signals")
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# --------------------------------------------------------------------- main
def main() -> int:
    bars = build_tape()
    config = Config()
    signals = scan(bars, config)
    selected = [s for i, s in enumerate(signals) if s.selected and i + 10 < len(bars)]

    print("Explosive breakout screen — offline demo")
    print(f"  sessions        {len(bars)}")
    print(f"  signals         {len(selected)}")
    stages: dict[str, int] = {}
    for signal in signals:
        stages[signal.stage] = stages.get(signal.stage, 0) + 1
    for key, value in sorted(stages.items(), key=lambda item: -item[1]):
        print(f"    {key:<22}{value:>6}")

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig_anatomy(bars, signals, FIG_DIR / "anatomy.png")
    fig_scatter(signals, FIG_DIR / "scatter.png")
    fig_timeline(bars, signals, FIG_DIR / "timeline.png")
    fig_funnel(signals, FIG_DIR / "funnel.png")
    fig_forward(bars, signals, FIG_DIR / "forward_returns.png")
    print(f"\n  five figures written to {FIG_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
