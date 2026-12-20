# `hithink-finance fund stock-report-dates`

## 命令

```bash
hithink-finance fund stock-report-dates --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--report-type <type>`   | 否   | optional report type filter；上游参数: report_type                          |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

本页接口使用完整 `thscode` 唯一定位基金。历史持仓来自定期披露，不代表实时持仓。

- `thscode` 是基金唯一标识，必须保留市场后缀。持仓来自定期披露，不代表实时持仓。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "item": [
    {
      "report_type": "quarter",
      "report_type_name": "季报",
      "start_date_ms": 1775001600000,
      "end_date_ms": 1782748800000
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段                            | 类型   | 说明                               |
| ------------------------------- | ------ | ---------------------------------- |
| `report_type`                   | string | 报告类型。                         |
| `report_type_name`              | string | 报告类型中文名称。                 |
| `start_date_ms` / `end_date_ms` | long   | 报告期起止日期，毫秒 Unix 时间戳。 |
