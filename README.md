# Explosive Breakout

**A doji, a volume explosion, and a rising 20-day average — three conditions, one list.**

The screen looks for a session where all three happen at once:

```
1. doji     body > 0, and upper shadow > 2 × body  or  lower shadow > 2 × body
2. volume   today's volume > the maximum of the previous 10 sessions
3. trend    the 20-day SMA rose more than 3% over the last 5 sessions
```

Each one says something different. The long shadow says the session was fought
over and one side got absorbed at the extreme; the volume says the fight was
real; the rising average says it happened inside an advance rather than in a
bounce inside a downtrend.

[English](README.md) | [中文](README.zh-CN.md)

![Anatomy of a signal](examples/figures/anatomy.png)

---

## The idea in one picture

![Two axes of the screen](examples/figures/scatter.png)

Every session lands somewhere in the shadow × volume plane. The upper-right
quadrant is where both tests pass — but the list is only complete when the
trend test also agrees, which is why the dots that pass still need the SMA
check.

![Each condition removes most of what is left](examples/figures/funnel.png)

---

## Quick start

```bash
pip install -r requirements.txt

# Offline: 2,000 synthetic sessions with planted patterns, five figures
python examples/demo_signals.py

# Live, against baostock (free, no registration)
python -m src.explosive.baostock_source scan --pool stock_list.csv --date 2026-12-05
```

As a library:

```python
from src.explosive import Bar, Config, evaluate, scan

signal = evaluate(bars, index=len(bars) - 1)
signal.selected          # all three conditions
signal.stage             # "selected" or the first one that failed
signal.shadow_ratio, signal.volume_multiple, signal.trend_rise
```

---

## What the demo shows

```
sessions        2000
signals         25
  short_shadow      1531
  volume             319
  insufficient_history 59
  trend               57
  selected            25
  flat_body            9
```

Twenty-five signals in eight years — about one every three months. The screen
is sparse by design; most days fail on the shadow test before anything else is
computed.

![When the tape offers the pattern](examples/figures/timeline.png)

![What happened next](examples/figures/forward_returns.png)

---

## Repository layout

```
.
├── src/explosive/
│   ├── model.py              # the three conditions (pure)
│   └── baostock_source.py    # adapter + CLI
├── examples/
│   ├── demo_signals.py       # synthetic tape, five figures
│   └── figures/
├── legacy/wb_selector_v1.py  # the original notebook cell, unmodified
├── notebooks/爆量进攻1.0.ipynb
├── docs/算法总结.md
└── requirements.txt
```

---

## Scope

- **No validation claim.** The demo tape is synthetic and the generator plants
  the pattern it screens for, so the forward-return panel describes that tape,
  not the rule's edge.
- **Unadjusted prices** (`adjustflag="3"`), as in the source module: the
  conditions are about the day's own candle, and a split inside the window
  would distort them.
- **One day at a time.** The screen answers "does today qualify", not "when
  should I sell".
- **Hard thresholds.** 2× body, 10 sessions, 3% over 5 sessions — the source
  module's own numbers, exposed as `Config`.

---

## Data & disclaimer

Market data from [baostock](http://baostock.com). For research and education
only — **not investment advice**.

## License

MIT
