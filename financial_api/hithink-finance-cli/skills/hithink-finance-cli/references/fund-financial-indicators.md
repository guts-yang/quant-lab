# `hithink-finance fund financial-indicators`

## 命令

```bash
hithink-finance fund financial-indicators --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

以下接口均使用完整 `thscode` 唯一定位基金，返回统一 `{ timestamp, item[] }` 数据容器，`timestamp` 为接口响应时间戳。

- `thscode` 是基金唯一标识，必须保留市场后缀。未披露字段保持 `null`，不补零。

**通用请求参数**

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "item": [
    {
      "start_date_ms": 1751328000000,
      "end_date_ms": 1759190400000,
      "publish_date_ms": 1760054400000,
      "distribution_profit": 1250000000.5,
      "current_profit": 1180000000.2,
      "share_nav": 4.753,
      "nav_rate": 3.21
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段                                                         | 类型   | 说明                               |
| ------------------------------------------------------------ | ------ | ---------------------------------- |
| `start_date_ms` / `end_date_ms` / `publish_date_ms`          | long   | 报告期起止时间与发布日期。         |
| `distribution_profit` / `current_profit` / `current_income`  | number | 可分配利润、本期利润与本期收入。   |
| `distribution_share_profit`                                  | number | 每份可分配利润。                   |
| `average_nav_profit_margin` / `average_share_current_profit` | number | 平均净值利润率与平均每份本期利润。 |
| `share_nav` / `sum_share_nav`                                | number | 单位净值与累计单位净值。           |
| `asset_nav`                                                  | number | 基金资产净值。                     |
| `sum_nav_rate` / `nav_rate`                                  | number | 累计净值增长率与净值增长率。       |
