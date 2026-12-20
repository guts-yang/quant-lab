# `hithink-finance fund indicators-history`

## 命令

```bash
hithink-finance fund indicators-history --thscode <code> --start-ms <milliseconds> --end-ms <milliseconds> --format json
```

## 参数

| 参数                        | 必填 | 说明                                                                        |
| --------------------------- | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`          | 是   | single fund thscode                                                         |
| `--start-ms <milliseconds>` | 是   | range start in milliseconds；上游参数: start                                |
| `--end-ms <milliseconds>`   | 是   | range end in milliseconds；上游参数: end                                    |
| `--output <path>`           | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`    | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 单次请求窗口最多 5 年；更长范围按允许的日期参数分段并核对边界。

## 结果与字段语义

响应中的时间戳采用毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- `thscode` 是基金唯一标识，必须保留市场后缀。收益率、占比和回撤字段为百分数原值。
- 区间收益、最大回撤和最新净值快照支持每批 1 至 20 只。用英文逗号分隔完整代码，按首次出现的请求顺序返回有数据的基金，重复代码只计一次查询。批次全未知返回 `3001`，查询成功但全批无可用数据返回 `3002`。

> **caution 参数必填**
> `start` 和 `end` 均为必填参数。此前未传这两个参数的客户端需要补充起止时间后再调用。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1767225599000,
  "item": [
    {
      "date_ms": 1767139200000,
      "rsi_pct": 53.8,
      "donchian_channel": 0.42,
      "track_index_pe_ttm_five_year_percentile": 61.3
    }
  ]
}
```

### 返回字段

`data` 仅包含 `timestamp` 和 `item`，其中 `timestamp` 保留明确的上游数据时间。指标周期固定为 `DAY_1`，不作为顶层字段返回；响应也不返回顶层 `thscode` 或 `interval`。

`data.item[]` 字段：

| 字段                                      | 类型   | 说明                                     |
| ----------------------------------------- | ------ | ---------------------------------------- |
| `date_ms`                                 | long   | 指标日期，毫秒 Unix 时间戳。             |
| `rsi_pct`                                 | number | 净值波动（RSI）指标值。                  |
| `donchian_channel`                        | number | 趋势强弱（唐奇安通道）指标值。           |
| `track_index_pe_ttm_five_year_percentile` | number | 估值百分位（跟踪指数 PE TTM 五年分位）。 |
