# `hithink-finance ipo hk-issue-detail`

## 命令

```bash
hithink-finance ipo hk-issue-detail --issue-code <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                                            |
| ------------------------ | ---- | ----------------------------------------------------------------------------------------------- |
| `--issue-code <value>`   | 是   | issue record identifier from the Hong Kong IPO calendar (1-32 characters)；上游参数: issue_code |
| `--output <path>`        | 否   | write the response or data rows to a file                                                       |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                     |

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

按发行记录标识查询港股招股价格区间、每手股数与入场费。金额币种为港元，区间和费用为空时保留 `null`，本接口不表示该发行记录当前可认购。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "issue_code": "HK2636",
  "currency": "HKD",
  "issue_price_range": {
    "lower": 35.3,
    "upper": 38.8
  },
  "lot_size": 100,
  "entry_fee": 3919.13
}
```

### 返回字段

**`data` 元数据**

| 字段                | 类型            | 说明                                                |
| ------------------- | --------------- | --------------------------------------------------- |
| `issue_code`        | string          | 返回发行标识                                        |
| `currency`          | string          | HKD                                                 |
| `issue_price_range` | object \| null  | 招股价格区间对象，包含可空的lower与upper；单位：HKD |
| `lot_size`          | integer \| null | 每手股数；单位：股                                  |
| `entry_fee`         | number \| null  | 业务返回入场费，不自行按价格/股数推算；单位：HKD    |

**`data.issue_price_range` 字段**

| 字段    | 类型           | 说明                |
| ------- | -------------- | ------------------- |
| `lower` | number \| null | 报价下界；单位：HKD |
| `upper` | number \| null | 报价上界；单位：HKD |
