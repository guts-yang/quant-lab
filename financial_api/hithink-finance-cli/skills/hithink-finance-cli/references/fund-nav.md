# `hithink-finance fund nav`

## 命令

```bash
hithink-finance fund nav --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                                                        |
| ------------------------ | ---- | ----------------------------------------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                                                         |
| `--range <range>`        | 否   | NAV history range; omit for the latest point；可选: week, month, tmonth, hyear, year, twoyear, tyear, fyear |
| `--nav-type <type>`      | 否   | NAV fields to return；可选: unit, adj, unit,adj；默认: unit,adj；上游参数: nav_type                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                 |

## 结果与字段语义

响应中的时间戳采用毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- `thscode` 是基金唯一标识，必须保留市场后缀。收益率、占比和回撤字段为百分数原值。
- 区间收益、最大回撤和最新净值快照支持每批 1 至 20 只。用英文逗号分隔完整代码，按首次出现的请求顺序返回有数据的基金，重复代码只计一次查询。批次全未知返回 `3001`，查询成功但全批无可用数据返回 `3002`。

不传 `range` 时最多返回最新一个净值日期；传入后按 `nav_date` 升序返回区间序列。
`unit_nav` 为单位净值，`adj_nav` 为复权净值，复权净值不等同于累计净值。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784131200000,
  "item": [
    {
      "nav_date": 1752595200000,
      "unit_nav": 4.0713
    },
    {
      "nav_date": 1752681600000,
      "unit_nav": 4.1015
    }
  ]
}
```

### 返回字段

`data.item[]` 字段：

| 字段       | 类型   | 说明                                                         |
| ---------- | ------ | ------------------------------------------------------------ |
| `nav_date` | long   | 净值日期，毫秒级 Unix 时间戳。                               |
| `unit_nav` | number | 单位净值；未通过 `nav_type` 请求时不输出。                   |
| `adj_nav`  | number | 复权净值；未通过 `nav_type` 请求时不输出，不等同于累计净值。 |
