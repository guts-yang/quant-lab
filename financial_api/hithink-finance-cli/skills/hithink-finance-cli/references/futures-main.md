# `hithink-finance futures main`

## 命令

```bash
hithink-finance futures main --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货主力与指数合约提供主连、主力、次主力和商品指数能力。

- 期货合约使用完整 `thscode`，品种列表每次最多 5 项；金融数值与日期可为 `null`，合法无数据返回空数组。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "thscode": "CU2601.SHF",
      "ticker": "CU2601",
      "name": "沪铜2601",
      "variety_code": "CU",
      "variety_name": "沪铜",
      "exchange_code": "SHFE",
      "list_date": "2025-01-01",
      "end_date": "2026-01-15",
      "last_trade_date": "2026-01-15",
      "last_delivery_date": "2026-01-20",
      "margin_rate": 0.12,
      "transaction_fee": null,
      "transaction_fee_rate": null
    }
  ]
}
```

### 返回字段

| 字段                                                                              | 类型           | 说明                         |
| --------------------------------------------------------------------------------- | -------------- | ---------------------------- |
| `timestamp`                                                                       | long           | 数据时间。                   |
| `item[]`                                                                          | array          | 主力合约列表。               |
| `thscode` / `ticker` / `name` / `variety_code` / `variety_name` / `exchange_code` | string \| null | 合约、品种与交易所信息。     |
| `list_date`                                                                       | string \| null | 合约上市日期。               |
| `end_date`                                                                        | string \| null | 合约上市结束日期。           |
| `last_trade_date` / `last_delivery_date`                                          | string \| null | 最后交易日与最后交割日。     |
| `margin_rate` / `transaction_fee` / `transaction_fee_rate`                        | number \| null | 保证金率、手续费与手续费率。 |
