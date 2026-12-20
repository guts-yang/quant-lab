# `hithink-finance special anomaly-stock`

## 命令

```bash
hithink-finance special anomaly-stock --thscodes 600519.SH,000001.SZ --output result.json --format json
hithink-finance special anomaly-stock --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscodes <codes>`     | 是   | 1-50 comma-separated A-share thscodes                                       |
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

按同花顺代码批量查询当日个股异动原因，按请求代码首次出现顺序返回匹配记录；格式合法但当日无异动的代码会被忽略。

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

响应字段与 [个股异动原因列表](special-anomaly-list.md) 一致。

### 约束与错误

- 缺失或空白 `thscodes` 返回 `code=1001`。
- `thscodes` 出现空 token 或不符合 `000001.SZ` / `600519.SH` / `430001.BJ` 这类格式时返回 `code=1002`。
- 去重前 token 数超过 50 时返回 `code=1003`。
- 当日数据暂不可用时返回 `code=3002`。
- 有快照但查询无匹配时返回 `code=0`，且 `item=[]`。

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
