# `hithink-finance fund balance-sheets`

## 命令

```bash
hithink-finance fund balance-sheets --thscode <code> --format json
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
      "total_assets": 168000000000,
      "total_liability": 1200000000,
      "owner_total_equity": 166800000000,
      "liability_and_owner_equity": 168000000000
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段                                                       | 类型   | 说明                       |
| ---------------------------------------------------------- | ------ | -------------------------- |
| `start_date_ms` / `end_date_ms` / `publish_date_ms`        | long   | 报告期起止时间与发布日期。 |
| `total_assets`                                             | number | 资产总计。                 |
| `bank_deposit`                                             | number | 银行存款。                 |
| `fund_investment` / `stock_investment` / `bond_investment` | number | 基金、股票与债券投资。     |
| `transactional_financial_assets` / `other_assets`          | number | 交易性金融资产与其他资产。 |
| `total_liability` / `other_liability`                      | number | 负债合计与其他负债。       |
| `owner_total_equity` / `undistributed_profit`              | number | 所有者权益与未分配利润。   |
| `liability_and_owner_equity`                               | number | 负债和所有者权益总计。     |
