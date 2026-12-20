# `hithink-finance special limit-up-pool`

## 命令

```bash
hithink-finance special limit-up-pool --format json
```

## 参数

| 参数                       | 必填 | 说明                                                                                                              |
| -------------------------- | ---- | ----------------------------------------------------------------------------------------------------------------- |
| `--date-ms <milliseconds>` | 否   | trade date at Asia/Shanghai midnight；上游参数: date_ms                                                           |
| `--page <number>`          | 否   | page number；默认: 1                                                                                              |
| `--size <number>`          | 否   | page size (1-200)；默认: 50                                                                                       |
| `--sort-field <field>`     | 否   | sort field；可选: last_price, continue_day_cnt, seal_money, limit_up_time；默认: last_price；上游参数: sort_field |
| `--sort-dir <direction>`   | 否   | sort direction；可选: asc, desc；默认: desc；上游参数: sort_dir                                                   |
| `--output <path>`          | 否   | write the response or data rows to a file                                                                         |
| `--file-format <format>`   | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                       |

## 窗口与分页

- 使用 `--page` + `--size` 翻页；全量抓取时逐页推进。

## 结果与字段语义

涨跌停与炸板数据提供 A 股涨停、跌停、炸板股票池与连板天梯能力，适合盘面复盘、短线情绪分析和连板梯队观察。

**接口列表**

| API        | 方法与路径                                       | 说明                                 |
| ---------- | ------------------------------------------------ | ------------------------------------ |
| 涨停股票池 | `GET /api/a-share/special-data/limit-up-pool`    | 按交易日返回 A 股涨停 / 连板股票池。 |
| 跌停股票池 | `GET /api/a-share/special-data/limit-down-pool`  | 按交易日返回 A 股跌停股票池。        |
| 炸板股票池 | `GET /api/a-share/special-data/limit-break-pool` | 按交易日返回 A 股涨停炸板股票池。    |
| 连板天梯   | `GET /api/a-share/special-data/limit-up-ladder`  | 返回近 30 个交易日的连板梯队矩阵。   |

按交易日返回 A 股涨停 / 连板股票池，后端固定取全部连板与 `main,chinext,ssestar,north` 四类板块，支持分页与排序。
返回字段聚焦涨停语义（涨停时间、原因、连板天数、封单额等），不含资金流 / 行业 / 分时预览等通用字段。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1748102400000,
  "pagination": {
    "total": 126,
    "pages": 3,
    "size": 50,
    "page": 1
  },
  "item": [
    {
      "thscode": "603986.SH",
      "ticker": "603986",
      "name": "兆易创新",
      "is_st": false,
      "is_new": false,
      "last_price": 118.23,
      "price_change_ratio_pct": 10.0008,
      "limit_up_time": "09:34",
      "limit_up_reason": "存储芯片",
      "continue_day_text": "2连板",
      "continue_day_cnt": 2,
      "seal_money": 123456789.12,
      "max_seal_money": 234567890.12
    }
  ]
}
```

### 响应字段

`data` 为 `LimitUpPoolData`：

| 字段         | 类型   | 说明                   |
| ------------ | ------ | ---------------------- |
| `timestamp`  | long   | 数据就绪时间（毫秒）。 |
| `pagination` | object | 分页信息。             |
| `item`       | array  | 涨停股票列表。         |

`pagination` 字段：

| 字段    | 类型    | 说明                         |
| ------- | ------- | ---------------------------- |
| `total` | integer | 总条数。                     |
| `pages` | integer | 总页数。                     |
| `size`  | integer | 当前分页大小，回显请求参数。 |
| `page`  | integer | 当前页码，回显请求参数。     |

`item[]` 字段：

| 字段                     | 类型           | 说明                                       |
| ------------------------ | -------------- | ------------------------------------------ |
| `thscode`                | string         | 带交易所后缀的标准代码，例如 `603986.SH`。 |
| `ticker`                 | string         | 6 位股票代码。                             |
| `name`                   | string         | 股票简称。                                 |
| `is_st`                  | boolean        | 是否 ST，仅展示，不作为筛选入参。          |
| `is_new`                 | boolean        | 是否未开板新股，仅展示。                   |
| `last_price`             | decimal        | 当前价格，单位元。                         |
| `price_change_ratio_pct` | decimal        | 涨跌幅百分比，已乘以 100。                 |
| `limit_up_time`          | string         | 涨停时间，格式 `HH:MM`。                   |
| `limit_up_reason`        | string \| null | 涨停原因；上游空字符串会标准化为 `null`。  |
| `continue_day_text`      | string         | 连板文本，例如 `首板`、`5天4板`。          |
| `continue_day_cnt`       | integer        | 连板计数。                                 |
| `seal_money`             | decimal        | 当前封单额，单位元。                       |
| `max_seal_money`         | decimal        | 峰值封单额，单位元。                       |

### 约束与错误

- `sort_field` 仅接受白名单值，否则返回 `code=1002`。
- `sort_dir` 仅接受 `asc` / `desc`。
- `page < 1` 或 `size` 不在 `1..200` 时返回 `code=1003`。
