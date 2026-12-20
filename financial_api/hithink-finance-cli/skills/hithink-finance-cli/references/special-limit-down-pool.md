# `hithink-finance special limit-down-pool`

## 命令

```bash
hithink-finance special limit-down-pool --format json
```

## 参数

| 参数                       | 必填 | 说明                                                                                                                                                     |
| -------------------------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--date-ms <milliseconds>` | 否   | trade date at Asia/Shanghai midnight；上游参数: date_ms                                                                                                  |
| `--page <number>`          | 否   | page number；默认: 1                                                                                                                                     |
| `--size <number>`          | 否   | page size (1-200)；默认: 50                                                                                                                              |
| `--sort-field <field>`     | 否   | sort field；可选: last_limit_time, first_limit_time, last_price, price_change_ratio_pct, turnover_ratio_pct；默认: last_limit_time；上游参数: sort_field |
| `--sort-dir <direction>`   | 否   | sort direction；可选: asc, desc；默认: desc；上游参数: sort_dir                                                                                          |
| `--output <path>`          | 否   | write the response or data rows to a file                                                                                                                |
| `--file-format <format>`   | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                                                              |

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

按交易日返回 A 股跌停股票池，首次与最后跌停时间统一为上海时区 `HH:mm`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "pagination": {
    "total": 1,
    "pages": 1,
    "size": 50,
    "page": 1
  },
  "item": [
    {
      "thscode": "600000.SH",
      "ticker": "600000",
      "name": "示例股票",
      "last_price": 9.8,
      "price_change_ratio_pct": -10,
      "first_limit_time": "09:35",
      "last_limit_time": "14:56",
      "turnover_ratio_pct": 4.2
    }
  ]
}
```

### 响应字段

`data.timestamp` 与 `data.pagination` 的定义同涨停股票池；`data.item[]` 字段：

| 字段                                   | 类型    | 说明                                   |
| -------------------------------------- | ------- | -------------------------------------- |
| `thscode` / `ticker` / `name`          | string  | 标准代码、纯代码与股票简称。           |
| `last_price`                           | decimal | 最新价。                               |
| `price_change_ratio_pct`               | decimal | 涨跌幅，百分数原值。                   |
| `first_limit_time` / `last_limit_time` | string  | 首次与最后跌停时间，上海时区 `HH:mm`。 |
| `turnover_ratio_pct`                   | decimal | 换手率，百分数原值。                   |

### 约束与错误

- `sort_field` 仅接受本接口列出的白名单值，否则返回 `code=1002`。
- `sort_dir` 仅接受 `asc` / `desc`。
- `page < 1` 或 `size` 不在 `1..200` 时返回 `code=1003`。
