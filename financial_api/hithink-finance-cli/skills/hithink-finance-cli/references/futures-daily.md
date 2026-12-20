# `hithink-finance futures daily`

## 命令

```bash
hithink-finance futures daily --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--start <milliseconds>` | 否   | range start in Unix milliseconds                                            |
| `--end <milliseconds>`   | 否   | range end in Unix milliseconds                                              |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货行情提供合约分时和 K 线数据；端外访问分时仅支持当前交易日、K 线仅支持日 K，AI 客户端内可使用历史交易日和全部周期。

- 期货合约与期货商品指数使用完整 `thscode`（例如 `CU2601.SHF`、`850002.TI`）；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

商品指数 K 线同样使用对应 `thscode`，例如 `850002.TI`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1767922260000,
  "thscode": "CU2601.SHF",
  "interval": "1d",
  "item": [
    {
      "timestamp": 1767888000000,
      "open_price": 78000,
      "high_price": 78400,
      "low_price": 77800,
      "close_price": 78200,
      "volume": 120000,
      "turnover": 46920000000
    }
  ]
}
```

### 返回字段

| 字段        | 类型   | 说明                                                                                                           |
| ----------- | ------ | -------------------------------------------------------------------------------------------------------------- |
| `timestamp` | long   | 数据时间。                                                                                                     |
| `thscode`   | string | 期货合约或期货商品指数代码。                                                                                   |
| `interval`  | string | 实际返回的 K 线周期；端外调用固定为 `day_1`。                                                                  |
| `item[]`    | array  | 日 K；每项含可空的 `timestamp`、`open_price`、`high_price`、`low_price`、`close_price`、`volume`、`turnover`。 |
