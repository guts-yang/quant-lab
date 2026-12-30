# quant-lab

A 股研究记录。从 T-1 数据取出截面，完成排雷、打分、回测和 DCF 估值，并可以把排名清单交给 PTrade。另有创业板 / 纳指 ETF 的 14:50 动量轮动。研究进程不下单。

在线阅读：[DCF 估值学习手册](https://guts-yang.github.io/quant-lab/dcf/)

![中国移动 DCF 估值](docs/assets/china-mobile-dcf-20261110.svg)

上图是中国移动（600941.SH）在 2026-11-10 的股权现金流估值，图文件是 [`docs/assets/china-mobile-dcf-20261110.svg`](docs/assets/china-mobile-dcf-20261110.svg)。全市场估值快照只留在本机的 `web/valuations/`，不进入 Git。现价 101.55 元。熊市每股价值 92.35 元，比现价低 9.1%；牛市每股价值 306.70 元，比现价高 202.0%。基准情景的起始增速仍待审核，正式每股价值留空，图里也不补一根基准柱。

## 中国移动这张图怎么来的

估值只用已经公告的财务报表。TTM 收入 10,358.2 亿，归母净利 1,279.4 亿，FCF 1,140.3 亿。基准折现率 6.00%。起始增速要等再投资率算出来才能写入；熊市、牛市用已经公告的历史增速，所以这两列有每股价值。牛市终值约占股权价值 85%。口径见 [DCF 估值说明](docs/valuation/dcf_methodology.md)。

重新计算一只股票：

```bash
python -m valuation.run --code 600941.SH --asof YYYYMMDD
```

## 研究流程

- **取数。** `sxsc_tushare` 读取山西证券网关的 T-1 历史，结果缓存在 `data/cache/`。Token 用 `SXSC_TUSHARE_TOKEN`，本机 `env=prd`，只放 `.env`。公开版 token 不能打这个网关。
- **排雷。** 财务数字按实际公告日进入股票池：优先 `f_ann_date`，否则 `ann_date`。去掉上市未满 180 天、已退市、ST、名称含「退」、全天停牌、成交不足、没有可用资产负债表、净资产不为正、商誉过高、负债率过高、最近年报扣非为负的股票。名称用截面日的 `namechange`。
- **打分。** 只在排雷后的股票里做截面百分位。质量 40%（扣非 ROE、ROIC、毛利率波动），价值 30%（扣非利润 / 总市值、净资产 / 总市值、股息率），成长 30%（单季扣非同比、单季营收同比、披露后开盘跳空）。毛利率波动越低越好。默认取出综合分最高的 5–8 只。
- **回测。** 月末调仓，跌出前 15 名卖出。日频使用 8% 硬止损和 2 倍 ATR 移动止损。沪深 300 跌破 20 日或 60 日均线时总仓位降到 50%，两条都跌破降到 30%。初始资金 4 万元，计入卖出印花税、最低 5 元佣金和买卖滑点。
- **展示。** Streamlit 研究页只读已发布文件，标签是 ETF 轮动、DCF估值、缠论分型与价格结构、PulseN、Fama-French 五因子模型。DCF估值用中国移动已发布案例讲解；基准情景缺起始增速时每股价值留空。缠论分型与价格结构看一只股票的日线分型、笔、中枢和已确认买卖点。「Fama-French 五因子模型」只展示已计算和已标注来源的格子，缺数留空。五因子怎么看一家公司或一个行业，见 [Fama-French 说明](docs/valuation/fama_french.md)。五家公司的逐步拆解见 [五因子案例](docs/valuation/fama_french_cases.md)。
- **ETF 轮动。** 每个交易日 14:50 比较创业板 ETF（159915.SZ）、纳指 ETF（513100.SS）和上证指数近 21 个交易日涨幅。创业板或纳指严格领先且涨幅大于 0.1% 时满仓对应 ETF，否则空仓。`etf_momentum_rotation_5d.py` 每 5 个交易日才允许开仓或互换，转空仓仍当天执行。规则在 [策略说明](docs/ptrade/strategy/etf_momentum_rotation.md)。
- **账户费用。** [config/account.yaml](config/account.yaml) 按账户名记下山西证券、平安证券的本金和佣金。`rate` 留空时按公示上限收费。
- **交给 PTrade。** `export_book.py` 写出排名清单。`fundamental_low_turnover.py` 做整手调仓和止损；`hs300_tenths_ladder.py` 只交易沪深 300 ETF（510300.SS）。两只 ETF 轮动脚本频率选分钟。终端手册在 [`docs/ptrade/`](docs/ptrade/)。
- **同花顺公开数据。** [`financial_api/`](financial_api/) 是同花顺金融数据服务（`fuyao.aicubes.cn`）的浅克隆，来源是 [Hithink-Tech-Org/Financial-API](https://github.com/Hithink-Tech-Org/Financial-API)。它提供 A 股行情、财报、估值、特色数据、指数、基金、期货期权、港股新股、资讯，以及全市场日 K 的 Parquet 导出。Key 用 `HITHINK_FINANCE_API_KEY`。现有山西证券取数链路保持不变。能力、实测和接入位置见 [同花顺 Financial-API](docs/financial_api/overview.md)。

## 命令

```bash
pip install -e ".[dev,web]"
python -m core.universe --asof YYYYMMDD
python -m strategy.scorer --asof YYYYMMDD --top 8
python -m strategy.publish --asof YYYYMMDD --top 8
python -m backtest.engine --start YYYYMMDD --end YYYYMMDD
python -m valuation.run --code 600941.SH --asof YYYYMMDD
python -m ptrade.export_book --asof YYYYMMDD --top 8 --out fundamental_book.json
python -m backtest.etf_rotation_5d_verify --account 山西证券
python scripts/probe_financial_api.py
streamlit run web/app.py
```

Cloud 入口是 `web/app.py`，依赖用 `requirements.txt`，不配置 Secrets。`pytest` 使用合成数据，不访问网络。

上海代码在研究侧是 `.SH`，进 PTrade 后改成 `.SS`。日线 `handle_data` 在盘后触发，实盘委托可能到下一交易日才成交。
