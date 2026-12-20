# `hithink-finance market snapshot`

## 命令

```bash
hithink-finance market snapshot --thscodes 600519.SH,000001.SZ --output quotes.json --format json
hithink-finance market snapshot --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscodes <codes>`     | 否   | comma-separated A-share thscodes                                            |
| `--limit <number>`       | 否   | page size；默认: 100                                                        |
| `--offset <number>`      | 否   | row offset；默认: 0                                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--limit` + `--offset` 翻页；全量抓取时循环到返回条数小于 limit。

## 结果与字段语义

价格数据模块，提供 A 股行情快照与历史 K 线序列。

- 价格类字段为原始货币计价，A 股恒为 `CNY`。

获取 A 股行情快照。`thscodes` 显式传入（逗号分隔）时按入参顺序批量取数、不分页；
省略时遍历完整 A 股代码表（按 thscode 升序），并按 `limit` / `offset` 分页。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784275991000,
  "total": 2,
  "item": [
    {
      "thscode": "600519.SH",
      "ticker": "600519",
      "volume": 3098875,
      "turnover": 3937375200,
      "last_price": 1277.8,
      "price_change": 21.8,
      "price_change_ratio_pct": 1.735669,
      "open_price": 1252.08,
      "high_price": 1282,
      "low_price": 1250.21,
      "prev_price": 1256
    }
  ]
}
```

### 响应字段

`data` 为 `SnapshotData`：

| 字段        | 类型         | 说明                                                                          |
| ----------- | ------------ | ----------------------------------------------------------------------------- |
| `timestamp` | long \| null | 数据就绪时间（毫秒），为本次快照中最新的上游有效时间；无有效数据时为 `null`。 |
| `total`     | int          | 全市场代码表总数（用于分页模式估算页数）。                                    |
| `item`      | array        | 快照记录列表，单条记录也以数组返回。                                          |

`item[]` 为 `PriceSnapshotItem`：

| 字段                     | 类型   | 说明                                                |
| ------------------------ | ------ | --------------------------------------------------- |
| `thscode`                | string | 带交易所后缀的完整 thscode，如 `600519.SH`。        |
| `ticker`                 | string | 纯代码（无交易所后缀），如 `600519`。               |
| `last_price`             | number | 最新成交价（原始货币）。                            |
| `price_change`           | number | 相对前收盘价的涨跌额（原始货币）。                  |
| `price_change_ratio_pct` | number | 涨跌幅，单位为百分比数值（如 `1.74` 表示 +1.74%）。 |
| `open_price`             | number | 当日开盘价。                                        |
| `high_price`             | number | 当日最高价。                                        |
| `low_price`              | number | 当日最低价。                                        |
| `prev_price`             | number | 前收盘价。                                          |
| `volume`                 | number | 成交量（股）。                                      |
| `turnover`               | number | 成交额（原始货币）。                                |

> **note 中文名解析**
> 快照响应不返回标的中文名 `name`。如需展示中文名，请配合 [`/api/meta/tickers/search`](symbol-search.md) 或 [`/api/meta/tickers/list`](symbol-list.md) 解析。

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
