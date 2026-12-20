# `hithink-finance fund manager-detail`

## 命令

```bash
hithink-finance fund manager-detail --manager-id <id> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--manager-id <id>`      | 是   | fund manager identifier；上游参数: manager_id                               |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

基金经理接口使用从基金基本资料中取得的 `manager_id`。

- `manager_id` 是基金经理 ID，可从基金基本资料返回值获取；收益率和占比字段为百分数原值。
- 下方示例于 2026-08-19 使用真实远端响应验证，选用宽基的沪深300ETF华泰柏瑞（`510300.SH`）及其管理人柳军（`H000200384`）；数据与时间戳会随数据源更新而变化。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1787140798517,
  "item": [
    {
      "manager_id": "H000200384",
      "manager_name": "柳军",
      "sex": "m",
      "degree": null,
      "company_id": "00089990",
      "company_name": "华泰柏瑞基金管理有限公司",
      "photo_url": "https://fund.10jqka.com.cn/photos/20210702,etool_11214328996.jpg",
      "annual_return_pct": 0.05096597,
      "maximum_return_pct": -0.45588366644825656
    }
  ]
}
```

### 返回字段

| 字段                                       | 类型           | 说明                     |
| ------------------------------------------ | -------------- | ------------------------ |
| `manager_id` / `manager_name`              | string         | 基金经理 ID 与姓名。     |
| `sex` / `degree`                           | string \| null | 性别与学历。             |
| `company_id` / `company_name`              | string \| null | 所属基金公司 ID 与名称。 |
| `resume` / `photo_url`                     | string \| null | 履历与头像链接。         |
| `annual_return_pct` / `maximum_return_pct` | number \| null | 年化收益率与最大收益率。 |
| `radar_comparison`                         | array          | 雷达图对比数据。         |

以上接口的 `timestamp` 均为接口响应时间戳。
