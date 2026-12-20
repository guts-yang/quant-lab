# `hithink-finance futures contract-position-history`

## 命令

```bash
hithink-finance futures contract-position-history --thscode <code> --variety <code> --company <name> --start-date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--variety <code>`       | 是   | uppercase futures variety code                                              |
| `--company <name>`       | 是   | futures company name                                                        |
| `--start-date <date>`    | 是   | start date within the last year；上游参数: start_date                       |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 单次请求窗口最多 1 年；超过时拆分或缩小范围。

## 结果与字段语义

期货持仓提供品种、公司和合约维度的日持仓与历史持仓数据。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "start_date": "2026-01-01",
  "end_date": "2026-09-10",
  "position_item": [],
  "average_item": []
}
```

### 返回字段

字段与[期货公司合约日持仓](futures-contract-positions.md)一致；`position_item[]` 与 `average_item[]` 是独立序列。
