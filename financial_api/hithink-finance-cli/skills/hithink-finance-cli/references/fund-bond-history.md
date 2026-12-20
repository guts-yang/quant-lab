# `hithink-finance fund bond-history`

## 命令

```bash
hithink-finance fund bond-history --thscode <code> --report-type <type> --end-date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--report-type <type>`   | 是   | report type returned by the report-dates capability；上游参数: report_type  |
| `--end-date <date>`      | 是   | report end date returned by the report-dates capability；上游参数: end_date |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

本页接口使用完整 `thscode` 唯一定位基金。历史持仓来自定期披露，不代表实时持仓。

- `thscode` 是基金唯一标识，必须保留市场后缀。持仓来自定期披露，不代表实时持仓。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "item": [
    {
      "thscode": "019547.SH",
      "ticker": "019547",
      "name": "示例国债",
      "asset_type": "bond",
      "hold_ratio": 2.35,
      "market_value": 62500000,
      "period_increase_pct": -0.08,
      "rank": 1,
      "report_type": "quarter",
      "end_date_ms": 1782748800000
    }
  ]
}
```

### 返回字段

字段结构与“基金历史股票持仓”一致；债券记录的 `asset_type` 为 `bond`。`rank` 仅前十大持仓返回 `1`–`10`，其余持仓返回 `null`。
