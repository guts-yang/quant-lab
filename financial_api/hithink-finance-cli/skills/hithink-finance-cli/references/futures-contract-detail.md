# `hithink-finance futures contract-detail`

## 命令

```bash
hithink-finance futures contract-detail --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货合约基础资料提供单个合约详情与分页合约目录。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，列表无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "thscode": "CU2601.SHF",
  "ticker": "CU2601",
  "name": "沪铜2601",
  "variety_code": "CU",
  "variety_name": "沪铜",
  "exchange_code": "SHFE",
  "list_date": "2025-01-01",
  "end_date": "2026-01-15",
  "last_trade_date": "2026-01-15",
  "last_delivery_date": "2026-01-20"
}
```

### 返回字段

| 字段                                              | 类型           | 说明                                          |
| ------------------------------------------------- | -------------- | --------------------------------------------- |
| `timestamp`                                       | long           | 数据时间，毫秒时间戳。                        |
| `thscode` / `ticker` / `name`                     | string \| null | 完整代码、纯代码与合约名称。                  |
| `variety_code` / `variety_name` / `exchange_code` | string \| null | 品种代码、品种名称与交易所代码。              |
| `list_date`                                       | string \| null | 合约上市日期；来源缺失时为 `null`。           |
| `end_date`                                        | string \| null | 合约上市结束日期。                            |
| `last_trade_date` / `last_delivery_date`          | string \| null | 最后交易日与最后交割日；来源缺失时为 `null`。 |
