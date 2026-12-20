# `hithink-finance special anomaly-list`

## 命令

```bash
hithink-finance special anomaly-list --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--tag-codes <codes>`    | 否   | comma-separated anomaly tags；上游参数: tag_codes                           |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 仅当前交易日/今日数据；不能补历史。

## 结果与字段语义

个股异动原因提供当日 A 股异动解读查询能力，支持按异动标签过滤，也支持按股票代码批量查询。

**接口列表**

| API                    | 方法与路径                                             | 说明                                       |
| ---------------------- | ------------------------------------------------------ | ------------------------------------------ |
| 个股异动原因列表       | `GET /api/a-share/special-data/anomaly-analysis-list`  | 查询当日个股异动原因，可选按异动标签过滤。 |
| 按股票查询个股异动原因 | `GET /api/a-share/special-data/anomaly-analysis-stock` | 按同花顺代码批量查询当日个股异动原因。     |

查询当日个股异动原因，可选按异动标签过滤；不传 `tag_codes` 时返回全部当日记录。
该接口仅提供 REST API，不同步为 MCP 工具。

`tag_codes` 合法值：

| 值              | 含义     |
| --------------- | -------- |
| `LIMIT_UP`      | 涨停     |
| `LIMIT_DOWN`    | 跌停     |
| `SHARP_RISE`    | 大涨     |
| `SHARP_FALL`    | 大跌     |
| `RAPID_RALLY`   | 快速拉升 |
| `RAPID_DECLINE` | 快速下挫 |

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1751260800000,
  "item": [
    {
      "stock_name": "贵州茅台",
      "analysis_content": "公司股价出现异动，相关解读内容以服务端快照为准。",
      "keyword_list": ["白酒", "消费"],
      "thscode": "600519.SH",
      "tag_name": "大涨"
    }
  ]
}
```

### 响应字段

`data` 为 `AnomalyAnalysisData`：

| 字段        | 类型  | 说明                             |
| ----------- | ----- | -------------------------------- |
| `timestamp` | long  | 数据时间戳，毫秒级 Unix 时间戳。 |
| `item`      | array | 个股异动原因列表。               |

`item[]` 字段：

| 字段               | 类型     | 说明                                         |
| ------------------ | -------- | -------------------------------------------- |
| `stock_name`       | string   | 股票名称。                                   |
| `analysis_content` | string   | 异动解读内容。                               |
| `keyword_list`     | string[] | 关键词列表；无关键词时返回空数组。           |
| `thscode`          | string   | 带交易所后缀的同花顺代码，例如 `600519.SH`。 |
| `tag_name`         | string   | 异动标签展示名。                             |

### 约束与错误

- `tag_codes` 中出现未知值、连续逗号或尾逗号导致的空 token 时返回 `code=1002`。
- 当日数据暂不可用时返回 `code=3002`。
- 有快照但查询无匹配时返回 `code=0`，且 `item=[]`。
