# `hithink-finance futures main-continuous`

## 命令

```bash
hithink-finance futures main-continuous --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货主力与指数合约提供主连、主力、次主力和商品指数能力。

- 期货合约使用完整 `thscode`，品种列表每次最多 5 项；金融数值与日期可为 `null`，合法无数据返回空数组。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "thscode": "CU.L8",
      "ticker": "CU",
      "name": "沪铜主连",
      "variety_code": "CU",
      "variety_name": "沪铜",
      "exchange_code": "SHFE",
      "minute_visit_count": 1200,
      "kline_visit_count": 300,
      "statistics_date": "2026-09-10"
    }
  ]
}
```

### 返回字段

| 字段                                                                              | 类型            | 说明                               |
| --------------------------------------------------------------------------------- | --------------- | ---------------------------------- |
| `timestamp`                                                                       | long            | 数据时间。                         |
| `item[]`                                                                          | array           | 主连列表。                         |
| `thscode` / `ticker` / `name` / `variety_code` / `variety_name` / `exchange_code` | string \| null  | 主连代码、名称、品种与交易所信息。 |
| `minute_visit_count` / `kline_visit_count`                                        | integer \| null | 分时与 K 线访问次数。              |
| `statistics_date`                                                                 | string \| null  | 统计日期。                         |
