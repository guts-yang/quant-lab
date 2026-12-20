# `hithink-finance fund nav-snapshot`

## 命令

```bash
hithink-finance fund nav-snapshot --thscodes 510300.SH,158001.SZ --output result.json --format json
hithink-finance fund nav-snapshot --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscodes <codes>`     | 是   | 1-20 comma-separated fund thscodes                                          |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

响应中的时间戳采用毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- `thscode` 是基金唯一标识，必须保留市场后缀。收益率、占比和回撤字段为百分数原值。
- 区间收益、最大回撤和最新净值快照支持每批 1 至 20 只。用英文逗号分隔完整代码，按首次出现的请求顺序返回有数据的基金，重复代码只计一次查询。批次全未知返回 `3001`，查询成功但全批无可用数据返回 `3002`。

批量查询上游已写入的最新单位净值与复权净值。更新期间，快照与历史净值序列末值可能短暂不同。需要净值日期时请查询[基金净值](fund-nav.md)。

### 业务数据示例（CLI data）

```json
{
  "item": [
    {
      "thscode": "510300.SH",
      "unit_nav": 4.1015,
      "adj_nav": 4.3217
    },
    {
      "thscode": "158001.SZ",
      "unit_nav": 1.0463,
      "adj_nav": 1.0463
    }
  ]
}
```

### 返回字段

`data` 只有 `item`，快照省略净值日期和时间戳。两项净值均以四位小数返回，缺值省略。

| 字段       | 类型   | 说明                       |
| ---------- | ------ | -------------------------- |
| `thscode`  | string | 带市场后缀的完整基金代码。 |
| `unit_nav` | number | 单位净值。                 |
| `adj_nav`  | number | 复权净值。                 |

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
