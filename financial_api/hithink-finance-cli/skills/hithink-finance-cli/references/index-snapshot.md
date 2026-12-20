# `hithink-finance index snapshot`

## 命令

```bash
hithink-finance index snapshot --thscodes 000300.SH,399001.SZ --output indexes.json --format json
hithink-finance index snapshot --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscodes <codes>`     | 是   | comma-separated index thscodes                                              |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

指数数据域，承载同花顺指数列表浏览、成分股清单、指数行情快照与历史 K 线。
典型调用顺序：先用 catalog 或 meta 拿到目标指数的 `thscode`，再按场景取成分股、快照或历史 K 线。

- `thscode` 入参均会被 `trim().toUpperCase()` 标准化，**不接受逗号**，单次仅支持一个指数。
- 指数行情覆盖上证交易所指数（如 `000001.SH`）、深证交易所指数（如 `399001.SZ`）、同花顺板块（如 `886042.TI`）与同花顺行业指数（如 `881101.TI`）。

按 `thscodes` 批量获取指数最新行情。与 A 股行情快照不同，本接口**必须传 `thscodes`**，
不支持空入参枚举全指数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784275991000,
  "total": 4,
  "item": [
    {
      "thscode": "000001.SH",
      "ticker": "000001",
      "last_price": 3388.06,
      "price_change": 12.21,
      "price_change_ratio_pct": 0.3617,
      "open_price": 3370.25,
      "high_price": 3392.18,
      "low_price": 3365.4,
      "prev_price": 3375.85,
      "volume": 321000000,
      "turnover": 420000000000
    }
  ]
}
```

### 响应字段

`data` 为 `SnapshotData`，`item[]` 为 `PriceSnapshotItem`，字段结构与
A 股行情快照 一致。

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
