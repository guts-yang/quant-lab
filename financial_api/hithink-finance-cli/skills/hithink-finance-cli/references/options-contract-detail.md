# `hithink-finance options contract-detail`

## 命令

```bash
hithink-finance options contract-detail --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期权合约基础资料提供单个合约详情与分页合约目录。

- 期权合约使用完整 `thscode`；
- Unix 时间戳均为毫秒；日期按 `Asia/Shanghai` 解释。金融数值与日期来源缺失时可为 `null`，列表无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "thscode": "IO2601-C-4000.CFE",
  "ticker": "IO2601-C-4000",
  "display_code": "IO2601-C-4000",
  "name": "沪深300股指期权",
  "variety_code": "IO",
  "pinyin": null,
  "list_date": "2026-01-01",
  "end_date": "2026-01-16",
  "last_trade_date": "2026-01-16",
  "last_delivery_date": "2026-01-16",
  "margin_rate": null,
  "underlying_code": "IF2601",
  "strike_price": 4000,
  "exercise_style": "european",
  "option_type": "call",
  "trade_amount": 100
}
```

### 返回字段

| 字段                                     | 类型           | 说明                                             |
| ---------------------------------------- | -------------- | ------------------------------------------------ |
| `timestamp`                              | long           | 数据时间，毫秒时间戳。                           |
| `thscode` / `ticker` / `display_code`    | string \| null | 完整代码、纯代码与展示代码。                     |
| `name` / `variety_code` / `pinyin`       | string \| null | 合约名称、品种代码与拼音。                       |
| `list_date`                              | string \| null | 合约上市日期；来源缺失时为 `null`。              |
| `end_date`                               | string \| null | 合约上市结束日期。                               |
| `last_trade_date` / `last_delivery_date` | string \| null | 最后交易日与最后交割日；来源缺失时为 `null`。    |
| `margin_rate` / `strike_price`           | number \| null | 保证金率与行权价。                               |
| `trade_amount`                           | number \| null | 合约交易单位数量。                               |
| `underlying_code`                        | string \| null | 上游标的代码，不保证为规范 `thscode`。           |
| `exercise_style`                         | string \| null | 行权方式：`bermudan`、`american` 或 `european`。 |
| `option_type`                            | string \| null | 期权方向：`call` 或 `put`。                      |
