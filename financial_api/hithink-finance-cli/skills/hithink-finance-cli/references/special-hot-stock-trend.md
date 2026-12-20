# `hithink-finance special hot-stock-trend`

## 命令

```bash
hithink-finance special hot-stock-trend --thscode <code> --start-date <date> --end-date <date> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single A-share thscode                                                      |
| `--start-date <date>`    | 是   | start date YYYY-MM-DD；上游参数: start_date                                 |
| `--end-date <date>`      | 是   | end date YYYY-MM-DD；上游参数: end_date                                     |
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

查询单只 A 股在一段自然日窗口内的热榜排名走势。窗口和日期都限制在一年内，返回点位与上游日线序列对齐。
该接口返回的是走势点位，不做 Top30 截断。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1781971200000,
  "item": [
    {
      "thscode": "300034.SZ",
      "ticker": "300034",
      "date": "2026-06-21",
      "date_ms": 1781971200000,
      "rank": 1740
    }
  ]
}
```

### 响应字段

`data` 为 `DataPayload<HotListRankTrendItem>`：

| 字段        | 类型  | 说明                                          |
| ----------- | ----- | --------------------------------------------- |
| `timestamp` | long  | 起始自然日 `Asia/Shanghai` 00:00 毫秒时间戳。 |
| `item`      | array | 日线排名走势点位。                            |

`item[]` 字段：

| 字段      | 类型    | 说明                                        |
| --------- | ------- | ------------------------------------------- |
| `thscode` | string  | 入参标准代码。                              |
| `ticker`  | string  | 6 位股票代码。                              |
| `date`    | string  | 自然日，格式 `yyyy-MM-dd`。                 |
| `date_ms` | long    | 该自然日 `Asia/Shanghai` 00:00 毫秒时间戳。 |
| `rank`    | integer | 当日热榜排名。                              |

### 约束与错误

- `start_date` / `end_date` 必须为 `yyyy-MM-dd`，否则返回 `code=1002`。
- 日期不在一年内，或查询窗口超过一年时返回 `code=1003`。
- `start_date > end_date` 时返回 `code=1004`。
- `thscode` 无法映射到上游代码时返回业务错误。
