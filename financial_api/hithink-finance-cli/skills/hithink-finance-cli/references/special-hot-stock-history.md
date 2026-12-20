# `hithink-finance special hot-stock-history`

## 命令

```bash
hithink-finance special hot-stock-history --date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--date <date>`          | 是   | trade date YYYY-MM-DD                                                       |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 单次请求窗口最多 1 年；超过时拆分或缩小范围。

## 结果与字段语义

同花顺热榜提供 A 股热度排名飙升榜、热股榜单、历史热股排行与个股排名走势。

**接口列表**

| API          | 方法与路径                                             | 说明                                                                     |
| ------------ | ------------------------------------------------------ | ------------------------------------------------------------------------ |
| 飙升榜       | `GET /api/a-share/special-data/skyrocket-list`         | 查询 A 股热度排名飙升榜，默认30条、可选最多100条，支持日榜与小时榜。     |
| A股热股榜单  | `GET /api/a-share/special-data/hot-stock-list`         | 查询 A 股热股榜单，默认30条、可选最多100条，支持 24 小时级别与小时级别。 |
| 历史热股排行 | `GET /api/a-share/special-data/hot-stock-list-history` | 按自然日返回历史热股榜排行。                                             |
| 个股排名走势 | `GET /api/a-share/special-data/hot-stock-rank-trend`   | 查询单只 A 股一段时间内的热榜排名走势。                                  |

按自然日返回历史热股榜排行。日期参数为 `date=yyyy-MM-dd`，按北京时间自然日查询。

### 业务数据示例（CLI data）

```json
{
  "date": "2026-06-21",
  "date_ms": 1781971200000,
  "item": [
    {
      "thscode": "000725.SZ",
      "ticker": "000725",
      "name": "京东方A",
      "rank": 1
    }
  ]
}
```

### 响应字段

`data` 为 `DataPayload<HotListHistoryItem>`：

| 字段      | 类型   | 说明                                          |
| --------- | ------ | --------------------------------------------- |
| `date`    | string | 查询自然日，格式 `yyyy-MM-dd`。               |
| `date_ms` | long   | 查询自然日 `Asia/Shanghai` 00:00 毫秒时间戳。 |
| `item`    | array  | 历史热股榜股票条目，最多 30 条。              |

`item[]` 字段：

| 字段      | 类型    | 说明                                       |
| --------- | ------- | ------------------------------------------ |
| `thscode` | string  | 带交易所后缀的标准代码，例如 `000725.SZ`。 |
| `ticker`  | string  | 6 位股票代码。                             |
| `name`    | string  | 股票简称。                                 |
| `rank`    | integer | 当日热榜排名。                             |

### 约束与错误

- `date` 必须为 `yyyy-MM-dd`，否则返回 `code=1002`。
- `date` 不在一年内时返回 `code=1003`。
