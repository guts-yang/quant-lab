# `hithink-finance ipo a-share-calendar`

## 命令

```bash
hithink-finance ipo a-share-calendar --market <value> --status <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--market <value>`       | 是   | market；可选: sh_sz, bj                                                     |
| `--status <value>`       | 是   | status；可选: upcoming, subscribable, awaiting_listing                      |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

按沪深或京市及待申购、可申购、待上市阶段查询股票发行记录。股票代码与申购代码分别提供，上市日期和发行价未确定时为 `null`。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "market": "bj",
  "status": "subscribable",
  "item": [
    {
      "thscode": "920285.BJ",
      "ticker": "920285",
      "name": "远大健科",
      "subscription_code": "920285",
      "subscription_date": "2026-10-14",
      "listing_date": null,
      "issue_price": 20.3
    }
  ]
}
```

### 返回字段

**`data` 元数据**

| 字段     | 类型  | 说明               |
| -------- | ----- | ------------------ |
| `market` | enum  | 数据市场分组       |
| `status` | enum  | 返回返回的发行阶段 |
| `item`   | array | 业务记录列表       |

**`data.item[]` 字段**

| 字段                | 类型           | 说明                               |
| ------------------- | -------------- | ---------------------------------- |
| `thscode`           | string \| null | 发行股票的标准形式代码             |
| `ticker`            | string         | 发行股票代码                       |
| `name`              | string         | 股票名称                           |
| `subscription_code` | string \| null | 申购代码                           |
| `subscription_date` | date \| null   | 申购日期                           |
| `listing_date`      | date \| null   | 上市日期                           |
| `issue_price`       | number \| null | 返回发行价，未确定时null；单位：元 |
