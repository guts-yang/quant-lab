# `hithink-finance futures contract-positions`

## 命令

```bash
hithink-finance futures contract-positions --thscode <code> --variety <code> --date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--variety <code>`       | 是   | uppercase futures variety code                                              |
| `--date <date>`          | 是   | trading date (YYYY-MM-DD)                                                   |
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
  "date": "2026-09-10",
  "position_item": [],
  "average_item": []
}
```

### 返回字段

| 字段                 | 类型                  | 说明                                                                                             |
| -------------------- | --------------------- | ------------------------------------------------------------------------------------------------ |
| `timestamp` / `date` | long / string \| null | 数据时间与查询交易日。                                                                           |
| `position_item[]`    | array                 | 公司持仓；每项含 `date`、`thscode`、`ticker`、`company_name`、成交量、多空与净持仓及其变化。     |
| `average_item[]`     | array                 | 独立均价序列；每项含 `date`、`company_long_avg`、`company_short_avg`，不得与持仓数组按位置关联。 |
