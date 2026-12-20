# `hithink-finance futures varieties`

## 命令

```bash
hithink-finance futures varieties --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货品种资料提供期货品种目录及交易属性。

- 品种代码使用大写形式；
- Unix 时间戳均为毫秒；金融数值来源缺失时可为 `null`，列表无数据时返回 `[]`。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "variety_code": "CU",
      "quote_code": "CU",
      "name": "沪铜",
      "exchange_code": "SHFE",
      "exchange_name": "上海期货交易所",
      "has_night_session": true,
      "margin_rate": 0.12,
      "main_contract_thscode": "CU2601.SHF",
      "trade_amount": 5,
      "price_coefficient": 1,
      "price_unit": "元/吨",
      "trade_unit": "吨/手",
      "tick_size": 10,
      "contract_multiplier": 5,
      "capital_flow": null,
      "long_short_ratio": null,
      "transaction_fee": null,
      "transaction_fee_rate": null,
      "trade_sessions": []
    }
  ]
}
```

### 返回字段

| 字段                                                             | 类型            | 说明                                                        |
| ---------------------------------------------------------------- | --------------- | ----------------------------------------------------------- |
| `timestamp`                                                      | long            | 数据时间，毫秒时间戳。                                      |
| `item[]`                                                         | array           | 品种列表。                                                  |
| `item[].variety_code` / `quote_code` / `name`                    | string \| null  | 品种代码、行情代码与名称。                                  |
| `item[].exchange_code` / `exchange_name`                         | string \| null  | 交易所代码与名称。                                          |
| `item[].has_night_session`                                       | boolean \| null | 是否包含夜盘。                                              |
| `item[].margin_rate` / `capital_flow` / `long_short_ratio`       | number \| null  | 保证金率、资金流与多空比。                                  |
| `item[].trade_amount`                                            | number \| null  | 品种交易单位数量，单位由 `trade_unit` 字段给出。            |
| `item[].price_coefficient` / `tick_size` / `contract_multiplier` | number \| null  | 价格系数、最小变动价位与合约乘数。                          |
| `item[].price_unit` / `trade_unit` / `main_contract_thscode`     | string \| null  | 价格单位、交易单位与主力合约代码。                          |
| `item[].transaction_fee` / `transaction_fee_rate`                | number \| null  | 手续费与手续费率。                                          |
| `item[].trade_sessions[]`                                        | array           | 交易时段；每项含 `start_time`、`end_time`、`session_type`。 |
