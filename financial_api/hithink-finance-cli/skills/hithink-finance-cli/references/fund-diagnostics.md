# `hithink-finance fund diagnostics`

## 命令

```bash
hithink-finance fund diagnostics --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- `thscode` 是基金唯一标识，必须保留市场后缀。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "item": [
    {
      "thscode": "510300.SH",
      "ticker": "510300",
      "fund_type": "exchange",
      "peer_code": "ETF-INDEX",
      "dimensions": {},
      "peer_dimensions": {},
      "probabilities": {},
      "ranges": {},
      "resilience": {},
      "peer_resilience": {}
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段                             | 类型   | 说明                                       |
| -------------------------------- | ------ | ------------------------------------------ |
| `thscode`                        | string | 完整基金 thscode。                         |
| `ticker`                         | string | 纯基金代码。                               |
| `fund_type`                      | string | 基金类型。                                 |
| `peer_code`                      | string | 同类比较分组代码。                         |
| `dimensions` / `peer_dimensions` | object | 基金诊断维度及同类对比数据，保留上游结构。 |
| `probabilities` / `ranges`       | object | 概率与区间数据，保留上游结构。             |
| `resilience` / `peer_resilience` | object | 基金韧性及同类韧性数据，保留上游结构。     |
