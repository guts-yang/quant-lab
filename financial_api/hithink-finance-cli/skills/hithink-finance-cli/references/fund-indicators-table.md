# `hithink-finance fund indicators-table`

## 特有前提

- 已知基金集合用 code_selectors.include 的 fund_code + thscodes 显式选择；indexes 每项包含 index_id，排序 sort 每项包含 idx 与 type。

## 命令

```bash
hithink-finance fund indicators-table --code-selectors '{"include":[{"type":"fund_code","thscodes":["000001.OF"]}]}' --indexes '[{"index_id":"maxDrawDownWeek"}]' --page-info '{"page_begin":0,"page_size":20,"code_begin":0,"code_page_size":20}' --output fund-indicators.json --format json
```

## 参数

| 参数                      | 必填 | 说明                                                                                                                                  |
| ------------------------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `--code-selectors <json>` | 否   | JSON object with include[]; fund_code/stock_code selectors use thscodes[], other types use values[]；上游参数: code_selectors         |
| `--indexes <json>`        | 否   | JSON array: required index_id; optional timestamp and attribute                                                                       |
| `--page-info <json>`      | 否   | JSON object: optional integer page_begin/page_size/code_begin/code_page_size; verify progress from returned rows；上游参数: page_info |
| `--sort <json>`           | 否   | JSON array with required integer idx and string type                                                                                  |
| `--output <path>`         | 否   | write the response or data rows to a file                                                                                             |
| `--file-format <format>`  | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                                           |

## 窗口与分页

- 通过 `--page-info` 传 JSON 对象：page_begin、page_size、code_begin、code_page_size 为可选整数，起点为 0。是否实际推进须核对返回的唯一代码与 total；不能仅凭页码变化认定翻页成功。

## 结果与字段语义

画线和表格指标保留动态 JSON 原值。按请求的 index_id 与 indexes 元数据核对指标及口径；value_type 表示类型，单位以所选指标定义或明确元数据为准，无法确认时说明。

### 返回字段

| 字段                       | 类型            | 语义                                                                |
| -------------------------- | --------------- | ------------------------------------------------------------------- |
| data.data                  | array           | 按标的保存指标结果，合法空数组保留；数组元素可能为空。              |
| data.data[].thscode        | string \| null  | 完整标准代码；无法映射时保留 null 与原记录，不合并空代码。          |
| data.data[].values         | array           | 该标的各项指标；通过 idx 对齐 indexes。                             |
| data.data[].values[].idx   | integer         | 指标位置标记，结合 indexes 与请求顺序核对，不作为 index_id 字符串。 |
| data.data[].values[].value | JSON            | 动态指标原值，可能为数字、字符串、null 或复合 JSON。                |
| data.indexes               | array \| null   | 可选指标元数据；缺失时不能猜指标或单位。                            |
| data.indexes[].index_id    | string          | 所请求的指标标识。                                                  |
| data.indexes[].value_type  | string          | 值类型，不表示单位。                                                |
| data.indexes[].timestamp   | integer \| null | 正值为 Unix 毫秒；0 和负值为位置选择，不能当日期转换。              |
| data.indexes[].time_type   | string          | 指标时间类型。                                                      |
| data.indexes[].attribute   | JSON            | 指标附加属性，保持动态键与原值。                                    |
| data.total                 | integer         | 可选总量；与新增有效记录核对分页覆盖，重复页不重复计数。            |
| data.part_order_thscodes   | array \| null   | 可选局部排序代码，可含 null；保留顺序与位置。                       |

### 业务数据示例（CLI data）

以下展示固定结构；实际指标 ID 与值按所请求的指标返回。

```json
{
  "total": 1,
  "indexes": [
    {
      "index_id": "requested_index",
      "value_type": "number"
    }
  ],
  "data": [
    {
      "thscode": "510300.SH",
      "values": [
        {
          "idx": 0,
          "value": 1.02
        }
      ]
    }
  ],
  "part_order_thscodes": ["510300.SH"]
}
```

## 特有错误与验收

- 核对响应 data.data 的唯一 thscode 数与 data.total；改变 page_info 后没有新增主键时停止，不把重复页当新增数据。已知代码可显式分批；未确认全集时报告已取得范围。
