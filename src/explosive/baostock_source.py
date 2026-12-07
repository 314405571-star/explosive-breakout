"""baostock adapter and CLI.

One daily fetch per code, the three conditions evaluated on the analysis day,
and a CSV of what passed. Unadjusted prices (``adjustflag="3"``) are used, as
in the source module: the conditions are about the day's own candle.

    python -m src.explosive.baostock_source scan --pool stock_list.csv --date 2026-12-05
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

from .model import Bar, Config, Signal, evaluate

__all__ = ["BaoStockSource", "scan_pool", "main"]

log = logging.getLogger("explosive")

FIELDS = "date,open,high,low,close,volume"


class BaoStockSource:
    def __init__(self, *, delay: float = 0.25, retries: int = 3, bars: int = 200) -> None:
        self.delay = delay
        self.retries = retries
        self.bars = bars
        self.logged_in = False
        self._bs = None

    @property
    def bs(self):
        if self._bs is None:
            import baostock as bs

            self._bs = bs
        return self._bs

    def login(self) -> bool:
        for attempt in range(self.retries):
            try:
                res = self.bs.login()
                if res.error_code == "0":
                    self.logged_in = True
                    today = datetime.now().strftime("%Y-%m-%d")
                    try:
                        self.bs.query_trade_dates(start_date=today, end_date=today)
                    except Exception:
                        pass
                    return True
                log.warning("login failed: %s", res.error_msg)
            except Exception as exc:  # pragma: no cover - network
                log.warning("login raised: %s", exc)
            time.sleep(2 ** attempt)
        return False

    def logout(self) -> None:
        if self.logged_in:
            try:
                self.bs.logout()
            except Exception:  # pragma: no cover - network
                pass
            self.logged_in = False

    def bars(self, code: str, end: str) -> list[Bar]:
        start = (datetime.strptime(end, "%Y-%m-%d")
                 - timedelta(days=self.bars * 2)).strftime("%Y-%m-%d")
        for attempt in range(self.retries):
            try:
                time.sleep(self.delay)
                rs = self.bs.query_history_k_data_plus(
                    code, FIELDS, start_date=start, end_date=end,
                    frequency="d", adjustflag="3",
                )
                if rs.error_code != "0":
                    time.sleep(2 ** attempt)
                    continue
                rows = []
                while rs.error_code == "0" and rs.next():
                    rows.append(rs.get_row_data())
                out = []
                for row in rows:
                    try:
                        out.append(Bar(row[0], float(row[1]), float(row[2]),
                                       float(row[3]), float(row[4]), float(row[5])))
                    except (TypeError, ValueError):
                        continue
                return out[-self.bars:]
            except Exception as exc:  # pragma: no cover - network
                log.warning("[%s] %s", code, type(exc).__name__)
                time.sleep(2 ** attempt)
        return []

    def name(self, code: str) -> str:
        try:
            rs = self.bs.query_stock_basic(code=code)
            if rs.error_code == "0" and rs.next():
                return rs.get_row_data()[1]
        except Exception:  # pragma: no cover - network
            pass
        return ""


def _read_pool(path: Path) -> list[tuple[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = reader.fieldnames or []
        code_col = "code" if "code" in cols else cols[0]
        name_col = "name" if "name" in cols else None
        out = []
        for row in reader:
            code = str(row.get(code_col, "")).strip()
            if code:
                out.append((code, str(row.get(name_col, "")).strip() if name_col else ""))
        return out


def scan_pool(*, pool: str | Path, day: str, out_dir: str | Path = "output",
              config: Config = Config(), limit: int | None = None,
              source: BaoStockSource | None = None) -> list[dict]:
    source = source or BaoStockSource()
    if not source.login():
        log.error("login failed")
        return []
    try:
        universe = _read_pool(Path(pool))
        if limit:
            universe = universe[:limit]
        log.info("pool %d · analysis day %s", len(universe), day)

        rows = []
        for i, (code, name) in enumerate(universe, 1):
            bars = source.bars(code, day)
            if not bars:
                continue
            index = next((j for j, b in enumerate(bars) if b.date == day), None)
            if index is None:
                continue
            signal = evaluate(bars, index, config)
            if not signal.selected:
                continue
            rows.append({
                "代码": code,
                "名称": name or source.name(code),
                "日期": day,
                "收盘价": round(bars[index].close, 2),
                "成交量": bars[index].volume,
                "影线/实体": round(signal.shadow_ratio, 2),
                "量比(前10日最大)": round(signal.volume_multiple, 2),
                "SMA20五日涨幅": f"{signal.trend_rise * 100:.1f}%",
            })
            log.info("selected %s %s", code, name)
            if i % 100 == 0:
                log.info("scanned %d/%d", i, len(universe))
    finally:
        source.logout()

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"爆量进攻_{day}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["代码"])
        writer.writeheader()
        writer.writerows(rows)
    log.info("%d selected · wrote %s", len(rows), path.name)
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Doji + volume explosion + rising SMA20")
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("scan")
    scan.add_argument("--pool", required=True)
    scan.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    scan.add_argument("--out", default="output")
    scan.add_argument("--volume-window", type=int, default=10)
    scan.add_argument("--trend-window", type=int, default=5)
    scan.add_argument("--trend-rise", type=float, default=0.03)
    scan.add_argument("--limit", type=int, default=None)
    scan.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if args.cmd != "scan":
        return 1
    rows = scan_pool(pool=args.pool, day=args.date, out_dir=args.out,
                     config=Config(volume_window=args.volume_window,
                                   trend_window=args.trend_window,
                                   trend_rise=args.trend_rise),
                     limit=args.limit)
    for row in rows:
        print(f"{row['代码']} {row['名称']}  影线/实体 {row['影线/实体']}  "
              f"量比 {row['量比(前10日最大)']}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
