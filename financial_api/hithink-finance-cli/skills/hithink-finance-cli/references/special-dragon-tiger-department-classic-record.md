# `hithink-finance special dragon-tiger-department-classic-record`

## 命令

```bash
hithink-finance special dragon-tiger-department-classic-record --department-id <value> --format json
```

## 参数

| 参数                      | 必填 | 说明                                                                        |
| ------------------------- | ---- | --------------------------------------------------------------------------- |
| `--department-id <value>` | 是   | department record identifier (1-128 characters)；上游参数: department_id    |
| `--output <path>`         | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`  | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

查询营业部身份及一条代表战绩。无代表战绩时，`classic_record` 为 `null`。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "department_id": "Q1218139C1",
  "department_name": "高盛(中国)上海浦东新区世纪大道证券营业部",
  "organization_id": "Q1218139C1",
  "classic_record": {
    "thscode": "603272.SH",
    "name": "*ST联翔",
    "board_pattern": "24天14板"
  }
}
```

### 返回字段

**`data` 元数据**

| 字段              | 类型           | 说明                       |
| ----------------- | -------------- | -------------------------- |
| `department_id`   | string         | 当前查询使用的营业部ID     |
| `department_name` | string \| null | 营业部名称                 |
| `organization_id` | string \| null | 组织业务标识               |
| `classic_record`  | object \| null | 代表战绩对象，缺失时为null |

**`data.classic_record` 字段**

| 字段            | 类型           | 说明                   |
| --------------- | -------------- | ---------------------- |
| `thscode`       | string \| null | 返回已提供标准股票代码 |
| `name`          | string \| null | 股票名称               |
| `board_pattern` | string \| null | 几天几板原始描述       |
