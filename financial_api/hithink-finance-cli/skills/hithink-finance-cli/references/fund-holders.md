# `hithink-finance fund holders`

## 命令

```bash
hithink-finance fund holders --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                                   |
| ------------------------ | ---- | -------------------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                                    |
| `--merge-scope <scope>`  | 否   | holder disclosure scope；可选: all, merged, separate；默认: all；上游参数: merge_scope |
| `--output <path>`        | 否   | write the response or data rows to a file                                              |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json            |

## 结果与字段语义

- `thscode` 是基金唯一标识，必须保留市场后缀。占比字段为百分数原值，例如 `8.88` 表示 `8.88%`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1767110400000,
  "item": [
    {
      "merge_scope": "merged",
      "report_date_ms": 1609344000000,
      "ins_position": 0.18,
      "holder_amount": 7058156,
      "avg_holder_share": 4819.42,
      "psnl_rate": 99.82,
      "mgmt_staff_hold_rate": 0.0062
    },
    {
      "merge_scope": "separate",
      "report_date_ms": 1767110400000,
      "ins_position": 0.97,
      "holder_amount": 3951034,
      "avg_holder_share": 10159.83,
      "psnl_rate": 99.03,
      "mgmt_staff_hold_rate": 0.0097
    }
  ]
}
```

### 返回字段

`data.item[]` 字段：

| 字段                   | 类型    | 说明                                             |
| ---------------------- | ------- | ------------------------------------------------ |
| `merge_scope`          | string  | 该条记录的实际披露口径：`merged` 或 `separate`。 |
| `report_date_ms`       | integer | 该条记录的披露报告日，毫秒 Unix 时间戳。         |
| `ins_position`         | number  | 机构投资者占比，百分数原值。                     |
| `holder_amount`        | integer | 基金份额持有人户数。                             |
| `avg_holder_share`     | number  | 平均每户持有基金份额。                           |
| `psnl_rate`            | number  | 个人投资者占比，百分数原值。                     |
| `mgmt_staff_hold_rate` | number  | 管理人员工持有比例，百分数原值。                 |

`merge_scope=all` 时 `item` 最多包含两条：`merged` 和 `separate` 口径各自报告日最新的记录。指定单一口径时最多返回一条。`data.timestamp` 取返回记录中最新的报告日；所选口径暂无可用数据时返回 `code=3002`。
