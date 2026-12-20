# `hithink-finance market auction-snapshot`

## 命令

```bash
hithink-finance market auction-snapshot --thscodes <codes> --format json
hithink-finance market auction-snapshot --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscodes <codes>`     | 是   | comma-separated A-share thscodes (at most 100 raw tokens)                   |
| `--stage <stage>`        | 否   | auction stage；可选: live, final；默认: final                               |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 仅当前交易日/今日数据；不能补历史。

## 结果与字段语义

`thscode` 使用带交易所后缀的标准代码，时间戳均为毫秒级 Unix 时间戳。

- A 股标的使用带交易所后缀的完整 `thscode`；时间戳均为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786689000000,
  "auction_phase": "final",
  "data_status": "ready",
  "total": 1,
  "item": [
    {
      "thscode": "600519.SH",
      "ticker": "600519",
      "name": "贵州茅台",
      "auction_price": 1421,
      "auction_pct": 0.35,
      "auction_volume": 12600,
      "auction_amount": 17904600,
      "auction_unmatched": 800,
      "auction_turnover_pct": 0.01,
      "auction_yesterday_ratio_pct": 82.4,
      "auction_volume_ratio": 1.12,
      "pre_close_price": 1416.04,
      "open_price": 1421,
      "last_price": 1421,
      "float_market_cap": 1785000000000
    }
  ]
}
```

### 返回字段

| 字段                 | 类型    | 说明                                                                                                                    |
| -------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------- |
| `data.timestamp`     | long    | 接口响应组装时间，毫秒 Unix 时间戳；实时、终态、停牌及 `not_ready` 场景均会返回。上游竞价行情时间仅用于判断数据新鲜度。 |
| `data.auction_phase` | string  | 集合竞价阶段。                                                                                                          |
| `data.data_status`   | string  | 数据状态。                                                                                                              |
| `data.total`         | integer | 返回标的数量。                                                                                                          |
| `data.item`          | array   | 集合竞价明细列表。                                                                                                      |

`data.item[]` 字段：

| 字段                                                                            | 类型   | 说明                                       |
| ------------------------------------------------------------------------------- | ------ | ------------------------------------------ |
| `thscode` / `ticker` / `name`                                                   | string | 标准代码、纯代码与股票简称。               |
| `auction_price` / `auction_pct`                                                 | number | 竞价价格与竞价涨跌幅百分数原值。           |
| `auction_volume` / `auction_amount` / `auction_unmatched`                       | number | 竞价成交量、成交额与未匹配量。             |
| `auction_turnover_pct` / `auction_yesterday_ratio_pct` / `auction_volume_ratio` | number | 竞价换手率、相对昨日成交量比例与竞价量比。 |
| `pre_close_price` / `open_price` / `last_price`                                 | number | 前收盘价、开盘价与最新价。                 |
| `float_market_cap`                                                              | number | 流通市值。                                 |

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
