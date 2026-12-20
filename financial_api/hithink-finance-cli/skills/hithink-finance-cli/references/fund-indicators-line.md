# `hithink-finance fund indicators-line`

## 特有前提

- 每组 indexes 包含 thscodes 和 index_info；每个 index_info 元素包含 index_id。time_range 必须包含 time_type，绝对时间使用 Unix 毫秒。

## 命令

```bash
hithink-finance fund indicators-line --indexes '[{"thscodes":["000001.OF"],"index_info":[{"index_id":"rsi_pct"}]}]' --time-range '{"time_type":"DAY_1","start":1788192000000,"end":1788796800000}' --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                                                          |
| ------------------------ | ---- | ------------------------------------------------------------------------------------------------------------- |
| `--indexes <json>`       | 是   | JSON array of groups: thscodes[], index_info[] with required index_id and optional attribute                  |
| `--time-range <json>`    | 是   | JSON object: required time_type; optional Unix-millisecond start/end and integer offset；上游参数: time_range |
| `--output <path>`        | 否   | write the response or data rows to a file                                                                     |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                   |

## 结果与字段语义

画线和表格指标保留动态 JSON 原值。按请求的 index_id 与 indexes 元数据核对指标及口径；value_type 表示类型，单位以所选指标定义或明确元数据为准，无法确认时说明。

### 返回字段

| 字段                        | 类型            | 语义                                                                                   |
| --------------------------- | --------------- | -------------------------------------------------------------------------------------- |
| data.data                   | array           | 按标的保存指标结果，合法空数组保留；数组元素可能为空。                                 |
| data.data[].thscode         | string \| null  | 完整标准代码；无法映射时保留 null 与原记录，不合并空代码。                             |
| data.data[].values          | array           | 该标的各项指标；通过 idx 对齐 indexes。                                                |
| data.data[].values[].idx    | integer         | 指标位置标记，结合 indexes 与请求顺序核对，不作为 index_id 字符串。                    |
| data.data[].values[].values | array           | 按时间轴位置保存原值；核对长度和位置后组成序列，保留字符串精度、null、复合值和空数组。 |
| data.indexes                | array \| null   | 可选指标元数据；缺失时不能猜指标或单位。                                               |
| data.indexes[].index_id     | string          | 所请求的指标标识。                                                                     |
| data.indexes[].value_type   | string          | 值类型，不表示单位。                                                                   |
| data.indexes[].timestamp    | integer \| null | 正值为 Unix 毫秒；0 和负值为位置选择，不能当日期转换。                                 |
| data.indexes[].time_type    | string          | 指标时间类型。                                                                         |
| data.indexes[].attribute    | JSON            | 指标附加属性，保持动态键与原值。                                                       |
| data.time_range             | array           | Unix 毫秒时间轴，可含 null；与各指标 values 按位置核对。                               |

### 业务数据示例（CLI data）

以下展示固定结构；实际指标 ID 与值按所请求的指标返回。

```json
{
  "time_range": [1735574400000, 1735660800000],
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
          "values": [1.02, null]
        }
      ]
    }
  ]
}
```

## 特有错误与验收

- 缺少嵌套字段时按错误中的 JSON 路径修正。指标 ID 与时间类型沿用已知契约或实际返回，不猜枚举。
