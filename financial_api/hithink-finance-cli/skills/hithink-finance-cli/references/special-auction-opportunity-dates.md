# `hithink-finance special auction-opportunity-dates`

## 命令

```bash
hithink-finance special auction-opportunity-dates --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

查询集合竞价可用交易日期。日期按升序返回，实际保留范围由日期集合决定。

无业务参数。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "timestamp": 1791957420098,
  "source_updated_at": 1791893766000,
  "dates": ["2025-10-13", "2026-10-13"],
  "latest_date": "2026-10-13"
}
```

### 返回字段

**`data` 元数据**

| 字段                | 类型            | 说明                           |
| ------------------- | --------------- | ------------------------------ |
| `timestamp`         | integer         | 采样时间；单位：毫秒           |
| `source_updated_at` | integer \| null | 业务数据源更新时间；单位：毫秒 |
| `dates`             | array[date]     | 返回可用日期，升序             |
| `latest_date`       | date            | 默认历史查询日期               |
