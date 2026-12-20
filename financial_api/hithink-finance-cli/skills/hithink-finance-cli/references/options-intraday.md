# `hithink-finance options intraday`

## 命令

```bash
hithink-finance options intraday --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | full futures or options thscode                                             |
| `--session <session>`    | 否   | trading session；可选: pre_market, intraday, post_market；默认: intraday    |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 仅当前交易日/今日数据；不能补历史。

## 结果与字段语义

期权行情提供合约分时和 K 线数据；端外访问分时仅支持当前交易日、K 线仅支持日 K，AI 客户端内可使用历史交易日和全部周期。

- 期权合约使用完整 `thscode`；
- Unix 时间戳均为毫秒；日期按 `Asia/Shanghai` 解释。金融数值与日期来源缺失时可为 `null`，列表无数据时返回 `[]`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "thscode": "IO2601-C-4000.CFE",
  "date": "2026-09-10",
  "session": "intraday",
  "item": [
    {
      "timestamp": 1789036860000,
      "price": 35.2,
      "volume": 12,
      "turnover": 42240
    }
  ]
}
```

### 返回字段

| 字段                           | 类型   | 说明                                                                  |
| ------------------------------ | ------ | --------------------------------------------------------------------- |
| `timestamp`                    | long   | 数据时间，毫秒时间戳。                                                |
| `thscode` / `date` / `session` | string | 合约代码、当前或最近交易日与行情阶段。                                |
| `item[]`                       | array  | 分时点列表；每项含可空的 `timestamp`、`price`、`volume`、`turnover`。 |
