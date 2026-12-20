# `hithink-finance fund top-holders`

## 命令

```bash
hithink-finance fund top-holders --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--limit <number>`       | 否   | maximum holders (1-10)                                                      |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- `thscode` 是基金唯一标识，必须保留市场后缀。占比字段为百分数原值，例如 `8.88` 表示 `8.88%`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "limit": 10,
  "item": [
    {
      "holder_id": "holder-001",
      "holder_code": "H001",
      "holder_name": "示例持有人",
      "holder_type": "institution",
      "rank": 1,
      "hold_share": 125000000,
      "hold_rate_pct": 8.25,
      "report_date_ms": 1785513600000,
      "publish_date_ms": 1786118400000
    }
  ]
}
```

### 返回字段

`data` 元数据：

| 字段        | 类型    | 说明                               |
| ----------- | ------- | ---------------------------------- |
| `timestamp` | long    | 接口响应时间戳，毫秒 Unix 时间戳。 |
| `limit`     | integer | 服务端实际采用的返回条数上限。     |

`data.item[]` 字段：

| 字段                                 | 类型    | 说明                                 |
| ------------------------------------ | ------- | ------------------------------------ |
| `holder_id` / `holder_code`          | string  | 持有人 ID 与代码。                   |
| `holder_name`                        | string  | 持有人名称。                         |
| `holder_type`                        | string  | 持有人类型。                         |
| `rank`                               | integer | 持有排名。                           |
| `hold_share`                         | number  | 持有份额。                           |
| `hold_rate_pct`                      | number  | 持有比例，百分数原值。               |
| `report_date_ms` / `publish_date_ms` | long    | 报告日与发布日期，毫秒 Unix 时间戳。 |
