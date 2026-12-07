# Legacy: the original notebook, verbatim

`wb_selector_v1.py` is the single code cell of
`notebooks/爆量进攻1.0.ipynb`, extracted without a single edit. The first line
still says `#中枢2.0.txt` — it was written as part of another file.

It is a `WBSelector` class: login with retries and a warm-up query, fetch one
200-day window per code, evaluate the three conditions, checkpoint every 20
codes, and write `十字星放量选股_<timestamp>.csv`.

What this repo keeps exactly:

- the doji test (`upper > 2×body or lower > 2×body`, body must be non-zero)
- the volume test against the maximum of the previous 10 sessions
- the SMA20 slope over 5 sessions with a 3% floor
- unadjusted prices (`adjustflag="3"`)
- the 60-bar minimum history

What this repo adds around it: the conditions as pure functions with all three
metrics computed before gating, an adapter + CLI, and a synthetic demo with
five figures.
