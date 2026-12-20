# `hithink-finance ipo hk-calendar`

## 命令

```bash
hithink-finance ipo hk-calendar --status <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--status <value>`       | 是   | status；可选: subscribable, awaiting_listing                                |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

查询港股可认购或待上市列表。`issue_code` 是发行记录标识，正式证券代码未确定时为 `null`；价格区间、每手股数与入场费详情由发行详情接口查询。截止日期为公共招股日期。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "status": "subscribable",
  "item": [
    {
      "issue_code": "HK6157",
      "thscode": null,
      "name": "瘦西湖文旅",
      "listing_date": null,
      "issue_price": null,
      "currency": "HKD",
      "subscription_end_date": "2026-10-20",
      "entry_fee": 5121.14,
      "issue_price_text": "3.92-5.07"
    }
  ]
}
```

### 返回字段

**`data` 元数据**

| 字段     | 类型  | 说明         |
| -------- | ----- | ------------ |
| `status` | enum  | 当前阶段     |
| `item`   | array | 业务记录列表 |

**`data.item[]` 字段**

| 字段                    | 类型           | 说明                                            |
| ----------------------- | -------------- | ----------------------------------------------- |
| `issue_code`            | string         | 发行记录标识，保留返回HK前缀等值                |
| `thscode`               | string \| null | 正式代码；尚未确认时为空                        |
| `name`                  | string         | 发行股票名称                                    |
| `listing_date`          | date \| null   | 上市日期                                        |
| `issue_price`           | number \| null | 已定发行价；可认购仅区间时本字段null；单位：HKD |
| `currency`              | string \| null | HKD                                             |
| `subscription_end_date` | date \| null   | 公共招股截止日期；不是各券商精确时点            |
| `entry_fee`             | number \| null | 业务返回入场费，不拆解其中费用；单位：HKD       |
| `issue_price_text`      | string \| null | 返回招股价展示文本；不从文本虚构单一发行价      |
