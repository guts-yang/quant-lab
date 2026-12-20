# `hithink-finance futures session-timeline`

## 命令

```bash
hithink-finance futures session-timeline --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货交易时间轴提供合约最近交易日的交易阶段、交易所阶段与跨日时间范围。

- 期货合约使用完整 `thscode`；金融数值与日期可为 `null`，合法无数据返回空数组。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "thscode": "CU2601.SHF",
  "trade_date": "2026-09-10",
  "timezone": "Asia/Shanghai",
  "trade_stages": [],
  "exchange_sessions": []
}
```

### 返回字段

| 字段                                                | 类型          | 说明                                                                                       |
| --------------------------------------------------- | ------------- | ------------------------------------------------------------------------------------------ |
| `timestamp` / `thscode` / `trade_date` / `timezone` | long / string | 数据时间、合约代码、最近交易日与时区。                                                     |
| `trade_stages[]`                                    | array         | 交易阶段；每项含 `trade_period` 与 `trade_ranges[]`，范围含毫秒 `begin_time`、`end_time`。 |
| `exchange_sessions[]`                               | array         | 交易所阶段；每项含 `trade_phase` 与 `phase_range[]`，范围结构同上。                        |
