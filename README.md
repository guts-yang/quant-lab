# quant-lab

A 股研究记录。研究页展示 ETF 轮动、DCF估值、缠论分型与价格结构、PulseN 和 Fama-French 五因子模型。研究进程不下单。

在线阅读：[DCF 估值学习手册](https://guts-yang.github.io/quant-lab/dcf/)

![中国移动 DCF 估值](docs/assets/china-mobile-dcf-20261110.svg)

上图是中国移动（600941.SH）在 2026-11-10 的股权现金流估值，图文件是 [`docs/assets/china-mobile-dcf-20261110.svg`](docs/assets/china-mobile-dcf-20261110.svg)。全市场估值快照只留在本机的 `web/valuations/`，不进入 Git。现价 101.55 元。熊市每股价值 92.35 元，比现价低 9.1%；牛市每股价值 306.70 元，比现价高 202.0%。基准情景的起始增速仍待审核，正式每股价值留空，图里也不补一根基准柱。

## 中国移动这张图怎么来的

估值只用已经公告的财务报表。TTM 收入 10,358.2 亿，归母净利 1,279.4 亿，FCF 1,140.3 亿。基准折现率 6.00%。起始增速要等再投资率算出来才能写入；熊市、牛市用已经公告的历史增速，所以这两列有每股价值。牛市终值约占股权价值 85%。口径见 [DCF 估值说明](docs/valuation/dcf_methodology.md)。

重新计算一只股票：

```bash
python -m valuation.run --code 600941.SH --asof YYYYMMDD
```

## 研究页

Streamlit 入口是 `web/app.py`。标签是 ETF 轮动、DCF估值、缠论分型与价格结构、PulseN、Fama-French 五因子模型。

- **ETF 轮动。** 页面读取 `web/backtests/etf_rotation/` 里已发布的回测。每个交易日 14:50 比较创业板 ETF（159915.SZ）、纳指 ETF（513100.SS）和上证指数近 21 个交易日涨幅。创业板或纳指严格领先且涨幅大于 0.1% 时满仓对应 ETF，否则空仓。`etf_momentum_rotation_5d.py` 每 5 个交易日才允许开仓或互换，转空仓仍当天执行。规则在 [策略说明](docs/ptrade/strategy/etf_momentum_rotation.md)。
- **DCF估值。** 用中国移动已发布案例讲解。基准情景缺起始增速时每股价值留空。
- **缠论分型与价格结构。** 看一只股票的日线分型、笔、中枢和已确认买卖点。行情来自同花顺公开接口。
- **PulseN。** 看一只股票的 N 结构和涨跌停情绪。行情来自仓库内精简后的同花顺客户端。
- **Fama-French 五因子模型。** 只展示已计算和已标注来源的格子，缺数留空。说明见 [Fama-French 说明](docs/valuation/fama_french.md)。五家公司的逐步拆解见 [五因子案例](docs/valuation/fama_french_cases.md)。

## 数据来源

- **山西证券 Tushare。** DCF、五因子和 ETF 回测重建走 `sxsc_tushare`。Token 用 `SXSC_TUSHARE_TOKEN`，本机 `env=prd`，只放 `.env`。财务数字按实际公告日进入计算：优先 `f_ann_date`，否则 `ann_date`。
- **同花顺公开接口。** 缠论分型页直接请求标的检索和 A 股日线。PulseN 只调用标的检索、A 股快照、A 股日线、指数快照、指数日线、涨停统计和跌停池。Key 用 `HITHINK_FINANCE_API_KEY`。说明见 [同花顺公开接口](docs/financial_api/overview.md)。
- **账户费用。** [config/account.yaml](config/account.yaml) 按账户名记下山西证券、平安证券的本金和佣金。`rate` 留空时按公示上限收费。

## 命令

```bash
pip install -e ".[dev,web]"
python -m valuation.run --code 600941.SH --asof YYYYMMDD
python scripts/build_ff_hs300.py
python scripts/build_factor_cases.py
python -m backtest.etf_rotation_5d_verify --account 山西证券
python scripts/probe_financial_api.py
streamlit run web/app.py
```

Cloud 入口是 `web/app.py`，依赖用 `requirements.txt`，不配置 Secrets。`pytest` 使用合成数据，不访问网络。

上海代码在研究侧是 `.SH`，进 PTrade 后改成 `.SS`。两只 ETF 轮动脚本频率选分钟。日线策略在盘后触发时，实盘委托可能到下一交易日才成交。
