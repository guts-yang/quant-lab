# `hithink-finance options contracts`

## 命令

```bash
hithink-finance options contracts --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--limit <number>`       | 否   | page size (1-1000)；默认: 100                                               |
| `--offset <number>`      | 否   | row offset；默认: 0                                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--limit` + `--offset` 翻页；全量抓取时循环到返回条数小于 limit。

## 结果与字段语义

期权合约基础资料提供单个合约详情与分页合约目录。

- 期权合约使用完整 `thscode`；
- Unix 时间戳均为毫秒；日期按 `Asia/Shanghai` 解释。金融数值与日期来源缺失时可为 `null`，列表无数据时返回 `[]`。

从完整期权目录快照分页获取合约基础信息。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "total": 1,
  "item": [
    {
      "thscode": "IO2601-C-4000.CFE",
      "ticker": "IO2601-C-4000",
      "name": "沪深300股指期权",
      "exchange_code": "CFFEX",
      "variety_code": "IO",
      "list_date": "2026-01-01",
      "end_date": "2026-01-16",
      "last_trade_date": "2026-01-16",
      "last_delivery_date": "2026-01-16"
    }
  ]
}
```

### 返回字段

| 字段        | 类型    | 说明                   |
| ----------- | ------- | ---------------------- |
| `timestamp` | long    | 数据时间，毫秒时间戳。 |
| `total`     | integer | 合约总数。             |
| `item[]`    | array   | 合约基础信息列表。     |

响应 `data.item[]` 的每项包含 `thscode`、`ticker`、`name`、`exchange_code`、
`variety_code`、`list_date`、`end_date`、`last_trade_date` 与 `last_delivery_date`；
日期和来源缺失字段可为 `null`。
