# `hithink-finance fund snapshot`

## 特有前提

- --thscode 接收最多 100 个原始代码的 CSV，仅支持 ETF/LOF；保留服务实际返回的平铺报价及省略行为。

## 命令

```bash
hithink-finance fund snapshot --thscode 510300.SH,159915.SZ --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | comma-separated ETF/LOF thscodes (1-100 raw tokens)                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- 标的代码须带市场后缀。快照接口使用 `thscode`（支持英文逗号分隔），历史批量接口使用 `thscodes`；快照支持 ETF/LOF，历史日线仅支持 ETF。价格字段按原始货币计价。

支持 ETF 和 LOF，`thscode` 可传单个代码或英文逗号分隔的多个代码，每次最多 100 个原始代码项。规范化后稳定去重，一次请求返回平铺行情记录。未知、不支持或缺报价的项目省略。

空段返回 `1002`，超过 100 个原始项返回 `1003`。去重后仅一个目标且不支持其类型返回 `3004`；其它零有效目标返回 `3001`；有效目标全部无报价返回 `3002`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784210584000,
  "item": [
    {
      "thscode": "510300.SH",
      "ticker": "510300",
      "last_price": 4.753,
      "open_price": 4.775,
      "high_price": 4.825,
      "low_price": 4.724,
      "prev_price": 4.838,
      "price_change_ratio_pct": -1.756924,
      "price_change": -0.085,
      "volume": 1657822800,
      "turnover": 7909234100,
      "price_amplitude_ratio_pct": 2.08764,
      "turnover_ratio_pct": 9.012068
    }
  ]
}
```

### 返回字段

`data.timestamp` 为本次快照最新的上游有效时间，使用毫秒级 Unix 时间戳；无有效数据时为 `null`。

`data.item[]` 字段：

| 字段                        | 类型   | 说明                                  |
| --------------------------- | ------ | ------------------------------------- |
| `thscode`                   | string | ETF 或 LOF 的完整同花顺代码。         |
| `ticker`                    | string | ETF 或 LOF 的纯基金代码，仅用于展示。 |
| `last_price`                | number | 最新价。                              |
| `open_price`                | number | 开盘价。                              |
| `high_price`                | number | 最高价。                              |
| `low_price`                 | number | 最低价。                              |
| `prev_price`                | number | 昨收价。                              |
| `price_change_ratio_pct`    | number | 涨跌幅，百分数原值。                  |
| `price_change`              | number | 涨跌额。                              |
| `price_amplitude_ratio_pct` | number | 振幅，百分数原值。                    |
| `volume`                    | number | 成交量。                              |
| `turnover`                  | number | 成交额。                              |
| `turnover_ratio_pct`        | number | 换手率，百分数原值。                  |

## 批量与输入

- 通过原 --thscode 传最多 100 个原始代码的 CSV；先检查上限再规范化、稳定去重。服务返回平铺报价并省略未知、不支持或缺报价目标。
