# `hithink-finance options daily`

## 命令

```bash
hithink-finance options daily --thscode <code> --format json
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

期权行情提供合约分时和 K 线数据；端外访问分时仅支持当前交易日、K 线仅支持日 K，AI 客户端内可使用历史交易日和全部周期。

- 期权合约使用完整 `thscode`；
- Unix 时间戳均为毫秒；日期按 `Asia/Shanghai` 解释。金融数值与日期来源缺失时可为 `null`，列表无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1797419000000,
  "thscode": "IO2701-C-4000.CFE",
  "interval": "1d",
  "item": [
    {
      "timestamp": 1797350400000,
      "open_price": 53.2,
      "high_price": 68.2,
      "low_price": 49.2,
      "close_price": 59.4,
      "volume": 3894,
      "turnover": 22840260,
      "open_interest": 4663
    }
  ]
}
```

### 返回字段

| 字段        | 类型   | 说明                                                                                                                                 |
| ----------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| `timestamp` | long   | 数据时间，毫秒时间戳。                                                                                                               |
| `thscode`   | string | 期权合约代码。                                                                                                                       |
| `interval`  | string | 实际返回的 K 线周期；端外调用固定为 `day_1`。                                                                                        |
| `item[]`    | array  | 日 K 列表；每项含可空的 `timestamp`、`open_price`、`high_price`、`low_price`、`close_price`、`volume`、`turnover`、`open_interest`。 |
