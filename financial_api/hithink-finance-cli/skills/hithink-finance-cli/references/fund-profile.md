# `hithink-finance fund profile`

## 命令

```bash
hithink-finance fund profile --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- `thscode` 是基金唯一标识，必须保留市场后缀。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784210313786,
  "item": [
    {
      "thscode": "025480.OF",
      "ticker": "025480",
      "fund_name": "沪深300A",
      "estab_date": 1767024000000,
      "company_id": "80000222",
      "mgmt_name": "华夏基金管理有限公司",
      "manager_name": "靖博灵",
      "fund_scale": 1234567890.12,
      "unit_nav": 1.2345,
      "manager_info": [],
      "trade_rule": [],
      "rate_info": []
    }
  ]
}
```

### 返回字段

`data.item[]` 字段：

| 字段           | 类型           | 说明                                                            |
| -------------- | -------------- | --------------------------------------------------------------- |
| `thscode`      | string         | 带市场后缀的同花顺代码。                                        |
| `ticker`       | string         | 纯基金代码，仅用于展示。                                        |
| `fund_name`    | string \| null | 基金名称。                                                      |
| `estab_date`   | long \| null   | 成立日期，毫秒时间戳。                                          |
| `company_id`   | string \| null | 基金公司 ID，可用于查询基金公司详情。                           |
| `mgmt_name`    | string \| null | 基金管理人名称。                                                |
| `manager_name` | string \| null | 基金经理姓名。                                                  |
| `fund_scale`   | number \| null | 基金规模。                                                      |
| `unit_nav`     | number \| null | 单位净值。                                                      |
| `manager_info` | array          | 基金经理引用，包含经理 ID、姓名、任职收益、任职天数与起止时间。 |
| `trade_rule`   | array          | 交易规则，包含标题、展示时间与毫秒时间戳。                      |
| `rate_info`    | array          | 费率信息，包含费率类型、收费模式、条件、标准费率与优惠费率。    |
