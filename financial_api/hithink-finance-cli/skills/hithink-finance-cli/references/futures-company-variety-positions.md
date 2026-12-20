# `hithink-finance futures company-variety-positions`

## 命令

```bash
hithink-finance futures company-variety-positions --date <date> --varieties <codes> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--date <date>`          | 是   | trading date (YYYY-MM-DD)                                                   |
| `--varieties <codes>`    | 是   | 1 to 5 comma-separated variety codes                                        |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货持仓提供品种、公司和合约维度的日持仓与历史持仓数据。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "date": "2026-09-10",
      "variety_code": "CU",
      "company_name": "示例期货",
      "volume": 1200,
      "volume_change": 30,
      "long_position": 800,
      "long_position_change": 10,
      "short_position": 700,
      "short_position_change": -5,
      "net_position": 100,
      "net_position_change": 15,
      "price_spread_contract": null,
      "day_profit": null,
      "year_profit": null,
      "week_win_rate": null,
      "day_mood": null,
      "three_day_mood": null,
      "five_day_mood": null,
      "three_day_net_change": null,
      "five_day_net_change": null,
      "max_funds": null,
      "year_profit_days": null
    }
  ]
}
```

### 返回字段

| 字段                                                                                                                                                        | 类型            | 说明                                             |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- | ------------------------------------------------ |
| `timestamp`                                                                                                                                                 | long            | 数据时间。                                       |
| `item[]`                                                                                                                                                    | array           | 各期货公司的品种持仓列表。                       |
| `date` / `variety_code` / `company_name`                                                                                                                    | string \| null  | 交易日期（`yyyy-MM-dd`）、品种代码与公司名称。   |
| `volume` / `volume_change` / `long_position` / `long_position_change` / `short_position` / `short_position_change` / `net_position` / `net_position_change` | number \| null  | 成交量、多空与净持仓及其变化。                   |
| `price_spread_contract`                                                                                                                                     | string \| null  | 价差合约代码文本；多个代码按上游原值以逗号分隔。 |
| `day_profit` / `year_profit` / `week_win_rate`                                                                                                              | number \| null  | 日收益、年收益与周胜率。                         |
| `day_mood` / `three_day_mood` / `five_day_mood`                                                                                                             | number \| null  | 不同周期情绪值。                                 |
| `three_day_net_change` / `five_day_net_change` / `max_funds`                                                                                                | number \| null  | 净变化与最大资金。                               |
| `year_profit_days`                                                                                                                                          | integer \| null | 年度盈利天数。                                   |
