# `hithink-finance market auction-benchmark`

## 命令

```bash
hithink-finance market auction-benchmark --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--date <date>`          | 否   | optional trade date YYYY-MM-DD; omit for the Asia/Shanghai current date     |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

`thscode` 使用带交易所后缀的标准代码，时间戳均为毫秒级 Unix 时间戳。

- A 股标的使用带交易所后缀的完整 `thscode`；时间戳均为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "date": "2026-08-14",
  "date_ms": 1786636800000,
  "item": [
    {
      "thscode": "600519.SH",
      "ticker": "600519",
      "name": "贵州茅台",
      "auction_pct": 0.35,
      "tags": ["高开", "放量"]
    }
  ]
}
```

### 返回字段

`data` 字段：

| 字段        | 类型   | 说明                                                        |
| ----------- | ------ | ----------------------------------------------------------- |
| `timestamp` | long   | 接口响应组装时间，毫秒 Unix 时间戳。                        |
| `date`      | string | 最终查询日期，格式 `yyyy-MM-dd`。                           |
| `date_ms`   | long   | 最终查询日期在 `Asia/Shanghai` 当日零点的毫秒 Unix 时间戳。 |
| `item`      | array  | 短线风向标竞价基准明细。                                    |

`data.item[]` 字段：

| 字段          | 类型   | 说明                         |
| ------------- | ------ | ---------------------------- |
| `thscode`     | string | 完整 A 股 thscode。          |
| `ticker`      | string | 纯股票代码。                 |
| `name`        | string | 股票简称。                   |
| `auction_pct` | number | 集合竞价涨跌幅，百分数原值。 |
| `tags`        | array  | 短线风向标标签。             |
