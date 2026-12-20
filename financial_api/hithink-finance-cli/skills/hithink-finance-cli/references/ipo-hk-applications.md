# `hithink-finance ipo hk-applications`

## 命令

```bash
hithink-finance ipo hk-applications --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--page <value>`         | 否   | page number starting at 1；默认: 1                                          |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--page` 逐页查询，页码从 1 开始；分页状态以响应 pagination.has_next 为准。

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

分页查询港股公司递表记录，保留同一公司的重复申请。页码从 1 开始，每页 50 条；总数未知时为 `null`，以 `has_next` 判断后续页。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "item": [
    {
      "company_name": "Pinnacle Marine Holdings Ltd",
      "application_date": "2026-10-08"
    }
  ],
  "pagination": {
    "page": 1,
    "size": 50,
    "total": null,
    "has_next": true
  }
}
```

### 返回字段

**`data` 元数据**

| 字段         | 类型   | 说明                                      |
| ------------ | ------ | ----------------------------------------- |
| `item`       | array  | 业务记录列表                              |
| `pagination` | object | 分页对象，包含page、size、total和has_next |

**`data.item[]` 字段**

| 字段               | 类型         | 说明         |
| ------------------ | ------------ | ------------ |
| `company_name`     | string       | 递表公司名称 |
| `application_date` | date \| null | 递表日期     |

**`data.pagination` 字段**

| 字段       | 类型            | 说明                     |
| ---------- | --------------- | ------------------------ |
| `page`     | integer         | 从1开始的页码            |
| `size`     | integer         | 本页请求大小             |
| `total`    | integer \| null | 结果总数；未提供时为null |
| `has_next` | boolean         | 是否存在后续页           |
