# 爆量进攻

**一根十字星、一次放量、一条上行的 20 日均线——三个条件同时成立，才进名单。**

筛选器找的是同一根 K 线上三件事同时发生的日子：

```
1. 十字星   实体 > 0，且 上影线 > 2×实体 或 下影线 > 2×实体
2. 放量     当日成交量 > 前 10 个交易日的最大成交量
3. 趋势     20 日均线在最近 5 个交易日的涨幅 > 3%
```

三件事各说各的：长影线说明这一天多空打得很凶、某一方在极值被吃掉了；
成交量说明这场打斗是真的；上行的均线说明它发生在上涨途中，而不是下跌中的反抽。

[English](README.md) | [中文](README.zh-CN.md)

![信号的解剖](examples/figures/anatomy.png)

---

## 一图看懂

![筛选的两个轴](examples/figures/scatter.png)

每个点是一个交易日，横轴是影线与实体的比值，纵轴是相对前 10 日最大量的倍数。
右上角是这两个条件同时成立的地方——但名单还要等趋势条件点头。

![每道条件都筛掉大部分](examples/figures/funnel.png)

---

## 快速开始

```bash
pip install -r requirements.txt

# 离线：2,000 个合成交易日（含人工植入的形态），五张图
python examples/demo_signals.py

# 联网（baostock，免费、无需注册）
python -m src.explosive.baostock_source scan --pool stock_list.csv --date 2026-12-05
```

当成纯库用：

```python
from src.explosive import Bar, Config, evaluate, scan

signal = evaluate(bars, index=len(bars) - 1)
signal.selected          # 三个条件都成立
signal.stage             # "selected"，或第一个没通过的条件
signal.shadow_ratio, signal.volume_multiple, signal.trend_rise
```

---

## 离线 demo 的输出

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

八年 25 个信号——大约三个月一次。这个筛选器本来就是稀疏的：
大多数日子在第一道影线条件上就被刷掉了。

![什么时候出现这种形态](examples/figures/timeline.png)

![之后发生了什么](examples/figures/forward_returns.png)

---

## 目录结构

```
.
├── src/explosive/
│   ├── model.py              # 三个条件（纯函数）
│   └── baostock_source.py    # 适配层 + CLI
├── examples/
│   ├── demo_signals.py       # 合成行情，五张图
│   └── figures/
├── legacy/wb_selector_v1.py  # 原始 notebook cell，未改动
├── notebooks/爆量进攻1.0.ipynb
├── docs/算法总结.md
└── requirements.txt
```

---

## 范围说明

- **不做有效性背书。** demo 用的是合成行情，而且生成器会刻意植入它要筛的形态，
  所以"之后发生了什么"那张图描述的是这段合成行情，不是规则的优势。
- **不复权价格**（`adjustflag="3"`），与原模块一致：条件看的是当天的 K 线本身，
  窗口内若有除权会把影线和实体都扭曲。
- **一次只看一天。** 筛选器回答"今天这根 K 线合不合格"，不回答"什么时候卖"。
- **阈值是硬编码的。** 2 倍实体、10 个交易日、5 日 3%——原模块自己的数字，
  现在作为 `Config` 暴露出来。

---

## 数据与声明

行情来自 [baostock](http://baostock.com)。仅供研究与学习，**不构成投资建议**。

## 许可证

MIT
