# `hithink-finance special skyrocket`

## 命令

```bash
hithink-finance special skyrocket --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--limit <number>`       | 否   | ranking rows (1-100)；默认: 30                                              |
| `--period <period>`      | 否   | ranking period；可选: day, hour；默认: day                                  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

同花顺热榜提供 A 股热度排名飙升榜、热股榜单、历史热股排行与个股排名走势。

**接口列表**

| API          | 方法与路径                                             | 说明                                                                     |
| ------------ | ------------------------------------------------------ | ------------------------------------------------------------------------ |
| 飙升榜       | `GET /api/a-share/special-data/skyrocket-list`         | 查询 A 股热度排名飙升榜，默认30条、可选最多100条，支持日榜与小时榜。     |
| A股热股榜单  | `GET /api/a-share/special-data/hot-stock-list`         | 查询 A 股热股榜单，默认30条、可选最多100条，支持 24 小时级别与小时级别。 |
| 历史热股排行 | `GET /api/a-share/special-data/hot-stock-list-history` | 按自然日返回历史热股榜排行。                                             |
| 个股排名走势 | `GET /api/a-share/special-data/hot-stock-rank-trend`   | 查询单只 A 股一段时间内的热榜排名走势。                                  |

查询 A 股热度排名飙升榜，默认30条、可选最多100条。`period=day` 返回日榜，`period=hour` 返回小时榜；省略 `period` 时默认返回日榜。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1748102400000,
  "item": [
    {
      "thscode": "603822.SH",
      "ticker": "603822",
      "name": "嘉澳环保",
      "rank": 1,
      "heat": "1941909",
      "rank_change": 7,
      "rank_trend": "up"
    }
  ]
}
```

### 响应字段

`data` 元数据：

| 字段        | 类型  | 说明                                                                         |
| ----------- | ----- | ---------------------------------------------------------------------------- |
| `timestamp` | long  | 榜单时间戳，毫秒级 Unix 时间戳。                                             |
| `item`      | array | 榜单股票条目，按limit返回，默认30条、最多100条，不足请求条数时返回实际条数。 |

`item[]` 字段：

| 字段          | 类型            | 说明                                                        |
| ------------- | --------------- | ----------------------------------------------------------- |
| `thscode`     | string          | 带交易所后缀的标准代码，例如 `603822.SH`。                  |
| `ticker`      | string          | 6 位股票代码。                                              |
| `name`        | string          | 股票简称。                                                  |
| `rank`        | integer         | 当前排名。                                                  |
| `heat`        | string          | 热度值，保留上游原始字符串。                                |
| `rank_change` | integer \| null | 排名变化，正数表示上升，负数表示下降；上游缺失时为 `null`。 |
| `rank_trend`  | string          | 排名趋势：`up` / `down` / `flat` / `unknown`。              |

### 约束与错误

- `period` 仅接受 `day` / `hour`，否则返回 `code=1002`。
