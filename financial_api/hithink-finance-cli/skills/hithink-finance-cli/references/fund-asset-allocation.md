# `hithink-finance fund asset-allocation`

## 命令

```bash
hithink-finance fund asset-allocation --thscode <code> --format json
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
      "report_date_ms": 1782748800000,
      "stock_ratio_pct": 82.3,
      "bond_ratio_pct": 5.2,
      "deposit_ratio_pct": 8.1,
      "other_ratio_pct": 4.4
    }
  ]
}
```

### 返回字段

| 字段                | 类型   | 说明                         |
| ------------------- | ------ | ---------------------------- |
| `report_date_ms`    | long   | 报告日期，毫秒 Unix 时间戳。 |
| `stock_ratio_pct`   | number | 股票资产占比，百分数原值。   |
| `bond_ratio_pct`    | number | 债券资产占比，百分数原值。   |
| `deposit_ratio_pct` | number | 存款占比，百分数原值。       |
| `other_ratio_pct`   | number | 其他资产占比，百分数原值。   |
