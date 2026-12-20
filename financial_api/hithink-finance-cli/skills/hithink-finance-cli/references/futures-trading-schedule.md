# `hithink-finance futures trading-schedule`

## 命令

```bash
hithink-finance futures trading-schedule --thscode <code> --start-date <date> --end-date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--start-date <date>`    | 是   | range start (YYYY-MM-DD)；上游参数: start_date                              |
| `--end-date <date>`      | 是   | range end (YYYY-MM-DD)；上游参数: end_date                                  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

查询指定期货合约在日期范围内的交易日列表及对应交易时间安排。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1767888000000,
  "thscode": "CU2601.SHF",
  "trade_dates": ["2026-01-09"],
  "regular_schedules": [],
  "special_schedules": [],
  "timezone": "Asia/Shanghai",
  "daylight_saving_periods": []
}
```

### 返回字段

| 字段                                 | 类型          | 说明                                                                                                                      |
| ------------------------------------ | ------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `timestamp` / `thscode` / `timezone` | long / string | 数据时间、合约代码与时区。                                                                                                |
| `trade_dates[]`                      | array         | ISO 交易日期。                                                                                                            |
| `regular_schedules[]`                | array         | 常规日程；含 `start_date`、`end_date`、`times[]`，时间项含 `start_time`、`end_time`、`offset`、`trans_day_type`、`type`。 |
| `special_schedules[]`                | array         | 特殊日程；含 `date`、`times[]`，时间项含毫秒 `start_time`、`end_time` 与 `type`。                                         |
| `daylight_saving_periods[]`          | array         | 夏令时原值；每项含 `start`、`end`、`offset`。                                                                             |
