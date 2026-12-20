# `hithink-finance fund industry-allocation`

## 命令

```bash
hithink-finance fund industry-allocation --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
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
      "report_period": "2026Q2",
      "industry_name": "金融",
      "ratio_pct": 18.6
    }
  ]
}
```

### 返回字段

| 字段            | 类型   | 说明                       |
| --------------- | ------ | -------------------------- |
| `report_period` | string | 报告期。                   |
| `industry_name` | string | 行业名称。                 |
| `ratio_pct`     | number | 行业配置比例，百分数原值。 |

以上接口的 `timestamp` 均为接口响应时间戳。
