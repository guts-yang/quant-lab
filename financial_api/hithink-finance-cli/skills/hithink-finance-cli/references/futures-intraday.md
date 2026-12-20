# `hithink-finance futures intraday`

## 命令

```bash
hithink-finance futures intraday --thscode <code> --format json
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

期货行情提供合约分时和 K 线数据；端外访问分时仅支持当前交易日、K 线仅支持日 K，AI 客户端内可使用历史交易日和全部周期。

- 期货合约与期货商品指数使用完整 `thscode`（例如 `CU2601.SHF`、`850002.TI`）；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

商品指数行情可直接传入对应 `thscode`，例如 `850002.TI`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1767922260000,
  "thscode": "CU2601.SHF",
  "date": "2026-01-09",
  "session": "intraday",
  "item": [
    {
      "timestamp": 1767922260000,
      "price": 78200,
      "volume": 12,
      "turnover": 4692000
    }
  ]
}
```

### 返回字段

| 字段                           | 类型   | 说明                                                              |
| ------------------------------ | ------ | ----------------------------------------------------------------- |
| `timestamp`                    | long   | 数据时间。                                                        |
| `thscode` / `date` / `session` | string | 行情标的代码、当前或最近交易日与行情阶段。                        |
| `item[]`                       | array  | 分时点；每项含可空的 `timestamp`、`price`、`volume`、`turnover`。 |
