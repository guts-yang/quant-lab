# `hithink-finance futures warehouse-receipts`

## 命令

```bash
hithink-finance futures warehouse-receipts --thscode <code> --start-date <date> --end-date <date> --format json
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

查询指定期货合约在日期范围内的仓单数据。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "date": "2026-09-10",
      "amount": 12000,
      "amount_change": 300,
      "equivalent_lots": 2400
    }
  ]
}
```

### 返回字段

| 字段        | 类型  | 说明                                                                            |
| ----------- | ----- | ------------------------------------------------------------------------------- |
| `timestamp` | long  | 数据时间。                                                                      |
| `item[]`    | array | 仓单列表；每项含 `date` 与可空的 `amount`、`amount_change`、`equivalent_lots`。 |
