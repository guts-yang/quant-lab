# `hithink-finance fund manager-experience`

## 命令

```bash
hithink-finance fund manager-experience --manager-id <id> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--manager-id <id>`      | 是   | fund manager identifier；上游参数: manager_id                               |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

基金经理接口使用从基金基本资料中取得的 `manager_id`。

- `manager_id` 是基金经理 ID，可从基金基本资料返回值获取；收益率和占比字段为百分数原值。
- 下方示例于 2026-08-19 使用真实远端响应验证，选用宽基的沪深300ETF华泰柏瑞（`510300.SH`）及其管理人柳军（`H000200384`）；数据与时间戳会随数据源更新而变化。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1787140798437,
  "item": [
    {
      "awards": null,
      "heavy_assets": {
        "stock": [
          {
            "trade_name": "贵州茅台",
            "trade_code": "600519",
            "market_value": 2403228884.47,
            "scale": 1.92
          }
        ]
      },
      "investment_history": {
        "460300": {
          "code": "460300",
          "name": "华泰柏瑞沪深300ETF联接A",
          "start": "2012-05-29",
          "end": "至今"
        }
      }
    }
  ]
}
```

### 返回字段

| 字段                 | 类型                    | 说明                                         |
| -------------------- | ----------------------- | -------------------------------------------- |
| `awards`             | array \| object \| null | 获奖经历，保留上游结构；已验证样例返回数组。 |
| `heavy_assets`       | object                  | 代表性重仓资产，保留上游结构。               |
| `investment_history` | object                  | 投资与从业经历，保留上游结构。               |

`data.timestamp` 为接口响应时间戳。
