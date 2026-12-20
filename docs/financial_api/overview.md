# 同花顺 Financial-API

`financial_api/` 是同花顺官方公开 Open API「同花顺金融数据服务」的浅克隆，来源是 [Hithink-Tech-Org/Financial-API](https://github.com/Hithink-Tech-Org/Financial-API)，服务地址是 `https://fuyao.aicubes.cn`。目录里的 REST 契约、Python SDK、CLI、MCP 说明和示例都保持上游原样。quant-lab 现有的 `sxsc_tushare`、`DataProvider` 和 `TushareProvider` 调用方式没有改。

Key 放在仓库根 `.env` 的 `HITHINK_FINANCE_API_KEY`。管理页是 <https://fuyao.aicubes.cn/admin/>。

## 怎么调用

公开数据端点都是 `GET`。请求头用 `X-api-key`。一次调用要同时满足 HTTP 200 和响应体 `code == 0` 才算成功。标的用完整 `thscode`，例如 `600519.SH`。时间戳是毫秒，日期按 `Asia/Shanghai`。`null` 表示未披露，调用方不要补零。

本仓库的探测脚本会自己读根目录 `.env`：

```bash
python scripts/probe_financial_api.py
```

上游 Python CLI 不读 quant-lab 的 `.env`。它按这个顺序找 Key：环境变量 `HITHINK_FINANCE_API_KEY`，然后是 macOS 上的 `~/Library/Application Support/hithink-finance/credentials.env`，最后才是旧变量 `FUYAO_TOKEN` / `API_KEY`。在仓库根导出环境变量后，可以不安装包直接跑：

```bash
export HITHINK_FINANCE_API_KEY
PYTHONPATH=financial_api/python python financial_api/python/toolkit/fuyao/scripts/fuyao.py prices-snapshot --thscodes 600519.SH
PYTHONPATH=financial_api/python python financial_api/python/bootstrap.py --help
```

`fuyao.py --help` 在 Python 3.12、并把 `financial_api/python` 放进 `PYTHONPATH` 之后可以列出全部子命令。`bootstrap.py --help` 在系统 Python 3.9 上也能打开。`bootstrap.py` 默认会安装 `marketdb` 并同步 DuckDB，这次没有执行同步。

另外三条上游入口保持原文档：

- REST 契约在 [financial_api/docs/api/README.md](../../financial_api/docs/api/README.md)，在线文档是 <https://fuyao.aicubes.cn/docs/>。
- MCP 的 A 股入口是 `https://fuyao.aicubes.cn/mcp/a-share`，请求头同样是 `X-api-key`。
- Node CLI 是 `npm install -g @hithink-tech/hithink-finance-cli`，登录用 `hithink-finance auth login --method oauth`。

## 公开数据能拿到什么

接口正文在 `financial_api/docs/api/`。下表只列公开范围；每条的参数以对应文档页为准。

| 领域 | 能拿到的数据 | 文档 |
| --- | --- | --- |
| 标的与日历 | 标的检索、代码表、A 股近一年交易日、期货交易日和交易时段、期权交易时段 | [meta](../../financial_api/docs/api/meta/README.md) |
| A 股行情 | 快照、单只与最多 10 只的历史 K 线。日 K 窗口最长约 10 年。复权可选 `none` / `forward` / `backward` | [prices](../../financial_api/docs/api/a-share/prices.md) |
| A 股财报 | 利润表、资产负债表、现金流量表，以及三张表的批量接口。金额是原币元。单只也可按报告期取成长、盈利、偿债、营运、现金流五类指标 | [financials](../../financial_api/docs/api/a-share/financials.md) |
| A 股估值与公司行动 | `pe_ttm`、`pe_mrq`、`pb_mrq`、`ps_ttm`、`pcf_ttm`；除权除息和复权因子 | [valuations](../../financial_api/docs/api/a-share/valuations-snapshot.md) |
| A 股特色 | 集合竞价、涨停/跌停/炸板池、连板天梯、龙虎榜和营业部记录、热股榜、异动原因、新股申购日历 | [a-share](../../financial_api/docs/api/a-share/README.md) |
| 指数与板块 | 同花顺指数目录、成分股、指数快照和历史 K 线 | [index](../../financial_api/docs/api/index/README.md) |
| 公募基金 | 档案、公司、经理、持仓、净值、区间收益、回撤、场内行情、分红、诊断、QDII 额度 | [fund](../../financial_api/docs/api/fund/README.md) |
| 期货与期权 | 品种、合约、分时和日 K；期货还有持仓、仓单、基差、交易日程 | [futures](../../financial_api/docs/api/futures/README.md)、[options](../../financial_api/docs/api/options/README.md) |
| 港股新股与资讯 | 递表、认购和上市日历；快讯、公告列表与解读、专题、异动解读、个股分时新闻 | [hk-share](../../financial_api/docs/api/hk-share/README.md)、[news](../../financial_api/docs/api/news/README.md) |
| 全市场导出 | 三次签名下载：约 10 年日 K、近 10 个交易日日 K、全市场复权事件。文件是未复权 Parquet | [market-dumps](../../financial_api/docs/api/market-dumps.md) |

本地研究可以继续用上游的 `marketdb`：DuckDB 读上述 Parquet，增量走 `marketdb auto-sync`。库文件落在 `data/market.duckdb`，根目录和 `financial_api/.gitignore` 都会忽略 `data/`、`*.duckdb` 和 `*.parquet`。

## 公开范围之外

这些能力出现在接口文档里，标记为端内专用。API Key 不能调用，入口是同花顺 AI 客户端：

- A 股资金流向快照、历史和分钟序列
- A 股高频历史和单日分时
- 筹码形态日期与筛选
- 市场成交额预测
- 指数主力资金分时
- 同花顺新增概念
- 宽基 ETF 申购净流入
- 期货 F10 宏观指标
- 资讯事件库检索

上游 README 还写明：分钟 K、tick、Level-2、港股和美股行情、宏观数据、新闻公告和研报原文不在这个公开服务里。

## 2026-12-20 实测

当晚用根目录 `.env` 里的 Key 跑了 `scripts/probe_financial_api.py`。每个端点只请求一只标的或一页，Market Dumps 只核对签名、不下载文件。预签名 URL 没有写入输出。九个端点都是 HTTP 200、`code == 0`、`message == success`。没有出现 `2003`、`2004` 或 `4001`。

| 探测 | 路径 | 结果 |
| --- | --- | --- |
| 标的检索 | `/api/meta/tickers/search?q=600519&limit=1` | 1 条。字段含 `thscode`、`name`、`exchange`、`asset_type`、`list_date`。数据时间 2026-12-20 16:00:20 CST |
| A 股快照 | `/api/a-share/prices/snapshot?thscodes=600519.SH` | 1 条。字段含 `last_price`、`open_price`、`high_price`、`low_price`、`prev_price`、`volume`、`turnover`。数据时间 2026-12-20 23:38:30 CST |
| 历史日 K | `/api/a-share/prices/historical`，`600519.SH`，`interval=1d`，`adjust=none`，约 14 天 | 10 根。最新 K 线日期 2026-12-18 |
| 财务指标 | `/api/a-share/financials/indicators?thscode=600519.SH&report=2025-4` | 5 个能力块：`growth`、`profitability`、`solvency`、`operation`、`cash-flow`。响应没有单独的数据时间 |
| 估值快照 | `/api/a-share/valuations/snapshot?thscodes=600519.SH` | 1 条。字段为 `pe_ttm`、`pe_mrq`、`pb_mrq`、`ps_ttm`、`pcf_ttm`。数据时间 2026-12-20 23:38:32 CST |
| 交易日历 | `/api/a-share/calendar/trading-days` | 241 个交易日，字段 `date`、`date_ms`。响应时间 2026-12-20 23:38:33 CST |
| 基金净值 | `/api/fund/performance/nav-snapshot?thscodes=510300.SH` | 1 条。字段 `thscode`、`unit_nav`、`adj_nav`。这条记录没有净值日期 |
| 涨停池 | `/api/a-share/special-data/limit-up-pool?page=1&size=3` | 接口成功，`item` 为 0 条。2026-12-20 是周日 |
| 近 10 日全市场日 K 签名 | `/api/dump/market-dumps/daily-k-10d/download-url` | 返回了预签名 URL 和 `expires_in_seconds`。URL 未保存，文件未下载 |

这次账号可以访问上表里的公开行情、财务指标、估值、交易日历、基金净值和全市场日 K 签名。端内专用接口没有请求。

## 对现有架构有什么用

现有研究链路仍以山西证券网关为准。[core/tushare_provider.py](../../core/tushare_provider.py) 把单个接口限制在滚动一小时 3200 次，给券商的 4000 次上限留余量。全市场日线和复权因此要按交易日或按股票逐次拉取，并写入 `data/cache/`。同花顺的 Market Dumps 用三次签名拿到约 10 年日 K、近 10 日增量和全市场复权事件，适合作为离线底库，减轻网关配额压力。这次只确认了近 10 日签名可用，没有把 Parquet 灌进 `data/cache/`。

现有 [core/provider.py](../../core/provider.py) 已经把供应商和表结构分开。以后如果要让排雷、打分或 DCF 读同花顺，应新增一个平行的 provider，把同花顺字段映射到现有列，而不是改 `TushareProvider` 或 `financial_api/` 里的客户端。两边的字段名并不相同：同花顺利润表用 `operating_income`、`parent_holder_net_profit`、`report_date_ms`，现有归一列是 `total_revenue`、`n_income_attr`、`ann_date`。估值快照给的是市盈率、市净率、市销率和市现率，现有 `daily_basic` 用的是收盘价和总市值。研究侧和同花顺的上海代码都是 `.SH`；交给 PTrade 时上海代码仍要改成 `.SS`。

同花顺还能补上当前网关流程里没有的当日信息：行情快照、集合竞价、涨跌停和连板、龙虎榜、热榜、公告解读，以及基金净值、持仓和场内行情。ETF 轮动用的 159915.SZ、510300 和 513100 可以走基金行情接口做对照，分钟级实盘仍由 PTrade 自己的行情负责。资讯和特色数据适合以后加到 Streamlit，当前页面继续只读 `web/snapshots/`。
