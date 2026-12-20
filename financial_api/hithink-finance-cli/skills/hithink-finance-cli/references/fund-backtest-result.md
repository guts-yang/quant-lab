# `hithink-finance fund backtest-result`

## 特有前提

- 先运行 fund backtest-indicators，按 indicator_code、support_operation、value_kind、unit 与 state_rules 核对用户指定的回测条件。示例仅用于说明参数结构，实际规则由用户给定。

## 命令

```bash
hithink-finance fund backtest-result --thscode 000001.OF --buy-conditions '{"indicator_code":"rsi_pct","operator":">","value":0.5}' --sell-conditions '{"indicator_code":"rsi_pct","operator":"<","value":0.3}' --buy-frequency-type WEEKLY --max-buy-times 5 --per-buy-amount 100 --output fund-backtest.json --format json
```

## 参数

| 参数                          | 必填 | 说明                                                                        |
| ----------------------------- | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`            | 是   | single fund thscode                                                         |
| `--buy-conditions <json>`     | 是   | buy condition JSON object or array；上游参数: buy_conditions                |
| `--sell-conditions <json>`    | 是   | sell condition JSON object or array；上游参数: sell_conditions              |
| `--buy-frequency-type <type>` | 是   | upstream buy frequency type；上游参数: buy_frequency_type                   |
| `--max-buy-times <number>`    | 是   | maximum buy count；上游参数: max_buy_times                                  |
| `--per-buy-amount <number>`   | 是   | amount for each buy；上游参数: per_buy_amount                               |
| `--output <path>`             | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`      | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- 回测基金使用含市场后缀的完整 `thscode`，例如 `000001.OF`；裸代码和上游市场代码不是公开入参。
- 回测条件以 URL 编码的 JSON 字符串传递；具体指标、操作符和阈值以“回测可用指标”返回结果为准。
- 回测日期使用 `yyyy-MM-dd` 字符串；数值和动态曲线键值保持上游语义，不进行单位换算。
- 示例参数已通过真实上游调用验证；返回数据会随上游更新，响应示例仅展示部分交易和曲线点。

### 业务数据示例（CLI data）

```json
{
  "start_date": "2023-09-08",
  "end_date": "2026-09-08",
  "metrics": {
    "strategy_return": 0.422452870829321,
    "fund_return": 0.4099340336826627,
    "excess_return": 0.0125188371466583,
    "win_rate": 0,
    "max_drawdown": 0.2700061087331572
  },
  "trade_count": 726,
  "trades": [
    {
      "trade_date": "2023-09-11",
      "type": "BUY",
      "price": 5.8066057624,
      "amount": 100,
      "shares": 17.22176501934028,
      "profit": null
    }
  ],
  "curve_points": [
    {
      "2023-09-08": 0
    }
  ]
}
```

### 返回字段

`data` 字段：

| 字段           | 类型   | 说明                                 |
| -------------- | ------ | ------------------------------------ |
| `start_date`   | string | 回测开始日期。                       |
| `end_date`     | string | 回测结束日期。                       |
| `metrics`      | object | 回测指标。                           |
| `trade_count`  | number | 交易次数。                           |
| `trades`       | array  | 交易明细。                           |
| `curve_points` | JSON   | 收益曲线点集合，兼容数组或对象结构。 |

`data.metrics` 字段：

| 字段              | 类型   | 说明       |
| ----------------- | ------ | ---------- |
| `strategy_return` | number | 策略收益。 |
| `fund_return`     | number | 基金收益。 |
| `excess_return`   | number | 超额收益。 |
| `win_rate`        | number | 胜率。     |
| `max_drawdown`    | number | 最大回撤。 |

`data.trades[]` 字段：

| 字段         | 类型           | 说明       |
| ------------ | -------------- | ---------- |
| `trade_date` | string         | 交易日期。 |
| `type`       | string         | 交易类型。 |
| `price`      | number         | 交易价格。 |
| `amount`     | number         | 交易金额。 |
| `shares`     | number         | 交易份额。 |
| `profit`     | number \| null | 交易收益。 |
