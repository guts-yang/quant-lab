# `hithink-finance symbol search`

## 命令

```bash
hithink-finance symbol search --q <query> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                                                                                         |
| ------------------------ | ---- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `--q <query>`            | 是   | name, ticker, or thscode                                                                                                                     |
| `--exchange <exchange>`  | 否   | exchange filter；可选: SH, SZ, BJ                                                                                                            |
| `--asset-type <type>`    | 否   | comma-separated asset types: a-share, a-share-index, forex, fund-otc, fund-etf, fund-lof, fund-reits, futures, options；上游参数: asset_type |
| `--limit <number>`       | 否   | maximum matches (1-50)；默认: 10                                                                                                             |
| `--output <path>`        | 否   | write the response or data rows to a file                                                                                                    |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                                                  |

## 结果与字段语义

元信息域的标的检索接口，用于按关键词（thscode / ticker / 中英文名称）跨市场消歧，
返回完整标的信息及可用的上市、到期、最后交易和最后交割日期。

按关键词（thscode / ticker / 中英文名称）跨市场消歧，支持子串匹配。

`asset_type` 可选值：`a-share`、`a-share-index`、`fund-otc`、`fund-etf`、
`fund-lof`、`fund-reits`、`forex`、`futures`、`futures-commodity-index`、`options`。传入任一非法值返回 `code=1003`。

| `asset_type`              | 含义                       |
| ------------------------- | -------------------------- |
| `a-share`                 | A 股股票                   |
| `a-share-index`           | A 股指数、同花顺指数或板块 |
| `fund-otc`                | 场外公募基金               |
| `fund-etf`                | ETF 基金                   |
| `fund-lof`                | LOF 基金                   |
| `fund-reits`              | 公募 REITs                 |
| `forex`                   | 外汇                       |
| `futures`                 | 期货                       |
| `futures-commodity-index` | 期货商品指数合约           |
| `options`                 | 期权                       |

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1716105600000,
  "item": [
    {
      "thscode": "601318.SH",
      "ticker": "601318",
      "name": "中国平安",
      "exchange": "SH",
      "asset_type": "a-share",
      "currency": "CNY",
      "list_date": "2007-03-01",
      "end_date": null,
      "last_trade_date": null,
      "last_delivery_date": null
    }
  ]
}
```

### 响应字段

| 字段        | 类型  | 说明                                                   |
| ----------- | ----- | ------------------------------------------------------ |
| `timestamp` | long  | 数据就绪时间（毫秒），为当前代码表快照的上游加载时间。 |
| `item`      | array | 标的列表。                                             |

`item[]` 为 `TickerItem`：

| 字段                 | 类型           | 说明                                                                    |
| -------------------- | -------------- | ----------------------------------------------------------------------- |
| `thscode`            | string         | 完整 thscode，如 `600519.SH`。                                          |
| `ticker`             | string         | 纯代码，如 `600519`。                                                   |
| `name`               | string         | 展示名称。                                                              |
| `exchange`           | string \| null | 交易所后缀（`SH` / `SZ` / `BJ`）；场外基金为 `null`，`.OF` 不是交易所。 |
| `asset_type`         | string         | 规范化资产类型；每条记录仅返回一个叶子类型，含义同请求参数枚举表。      |
| `currency`           | string         | 币种代码；当前基金统一为 `CNY`。                                        |
| `list_date`          | string \| null | 上市日期，格式 `yyyy-MM-dd`。                                           |
| `end_date`           | string \| null | 合约到期日，格式 `yyyy-MM-dd`。                                         |
| `last_trade_date`    | string \| null | 最后交易日，格式 `yyyy-MM-dd`。                                         |
| `last_delivery_date` | string \| null | 最后交割日，格式 `yyyy-MM-dd`。                                         |
