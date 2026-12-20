# `hithink-finance options session-timeline`

## 命令

```bash
hithink-finance options session-timeline --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期权交易时间轴提供合约最近交易日的交易阶段、交易所阶段与跨日时间范围。

- 期权合约使用完整 `thscode`；金融数值与日期可为 `null`，合法无数据返回空数组。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "thscode": "IO2601-C-4000.CFE",
  "trade_date": "2026-09-10",
  "timezone": "Asia/Shanghai",
  "trade_stages": [],
  "exchange_sessions": []
}
```

### 返回字段

字段结构与[期货交易时间轴](futures-session-timeline.md)一致，使用期权合约代码和最近交易日的交易时间。
