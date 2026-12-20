# `hithink-finance fund manager-performance`

## 命令

```bash
hithink-finance fund manager-performance --manager-id <id> --range <range> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--manager-id <id>`      | 是   | fund manager identifier；上游参数: manager_id                               |
| `--range <range>`        | 是   | performance range；可选: month, tmonth, year, nowyear, now                  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

基金经理接口使用从基金基本资料中取得的 `manager_id`。

- `manager_id` 是基金经理 ID，可从基金基本资料返回值获取；收益率和占比字段为百分数原值。
- 下方示例于 2026-08-19 使用真实远端响应验证，选用宽基的沪深300ETF华泰柏瑞（`510300.SH`）及其管理人柳军（`H000200384`）；数据与时间戳会随数据源更新而变化。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1787140798642,
  "item": [
    {
      "date_ms": 1774281600000,
      "manager_return_pct": 2.2001672,
      "peer_return_pct": 5.75548505,
      "benchmark_return_pct": 4474.72
    }
  ]
}
```

### 返回字段

| 字段                   | 类型   | 说明                         |
| ---------------------- | ------ | ---------------------------- |
| `date_ms`              | long   | 数据日期，毫秒 Unix 时间戳。 |
| `manager_return_pct`   | number | 基金经理收益率，百分数原值。 |
| `peer_return_pct`      | number | 同类收益率，百分数原值。     |
| `benchmark_return_pct` | number | 基准收益率，百分数原值。     |
