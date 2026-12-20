# `hithink-finance futures variety-plates`

## 命令

```bash
hithink-finance futures variety-plates --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货品种板块提供品种与板块层级的对应关系。

Unix 时间戳为毫秒。

- 金融数值来源缺失时可为 `null`，合法无数据返回空数组。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "variety_code": "CU",
      "name": "沪铜",
      "plate_level": 1,
      "plate_name": "有色金属"
    }
  ]
}
```

### 返回字段

| 字段        | 类型  | 说明                                                                             |
| ----------- | ----- | -------------------------------------------------------------------------------- |
| `timestamp` | long  | 数据时间。                                                                       |
| `item[]`    | array | 品种板块列表；每项含可空的 `variety_code`、`name`、`plate_level`、`plate_name`。 |
