# `hithink-finance futures basis-history`

## 命令

```bash
hithink-finance futures basis-history --thscode <code> --format json
```

## 参数

| 参数                       | 必填 | 说明                                                                        |
| -------------------------- | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`         | 是   | full futures or options thscode                                             |
| `--spot-indicator-id <id>` | 否   | optional spot indicator identifier；上游参数: spot_indicator_id             |
| `--output <path>`          | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`   | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货基差提供主连合约最新基差快照与指定区间历史数据。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "date": "2026-09-10",
      "spot_price": 78000,
      "converted_spot_price": 78000,
      "close_price": 78200,
      "settle_price": 77900,
      "close_basis": 200,
      "settle_basis": -100,
      "close_basis_rate": 0.0026,
      "settle_basis_rate": -0.0013
    }
  ]
}
```

### 返回字段

| 字段                                                                             | 类型           | 说明                             |
| -------------------------------------------------------------------------------- | -------------- | -------------------------------- |
| `timestamp`                                                                      | long           | 数据时间。                       |
| `item[].date`                                                                    | string \| null | 记录日期。                       |
| `item[].spot_price` / `converted_spot_price` / `close_price` / `settle_price`    | number \| null | 现货、折算现货、收盘与结算价格。 |
| `item[].close_basis` / `settle_basis` / `close_basis_rate` / `settle_basis_rate` | number \| null | 收盘/结算基差及其比例。          |

现货走势按记录日期比较同一现货指标的 spot_price；省略 spot_indicator_id 使用默认口径。按返回日期筛选所需区间，现货参考价不能替代企业实际采购报价。
