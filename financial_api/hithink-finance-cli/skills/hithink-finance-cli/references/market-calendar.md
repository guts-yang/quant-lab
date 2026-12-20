# `hithink-finance market calendar`

## 命令

```bash
hithink-finance market calendar --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 固定返回 Asia/Shanghai 今日至一年前的交易日序列，无日期参数；无法通过拆分请求获取更早范围。

## 结果与字段语义

交易日历模块，提供 A 股近一年交易日序列。

- 信封 `data.timestamp` 为毫秒级 Unix 时间戳；`item` 内同时返回毫秒戳 `date_ms` 与可读日期 `date`（`yyyyMMdd`），时区按 `Asia/Shanghai`。

A 股近一年交易日序列，**固定窗口**为 `[今日 - 1 年, 今日]`（Asia/Shanghai 自然日），无任何请求参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1748275200000,
  "item": [
    {
      "date_ms": 1747929600000,
      "date": "20250523"
    },
    {
      "date_ms": 1748188800000,
      "date": "20250526"
    },
    {
      "date_ms": 1748275200000,
      "date": "20250527"
    }
  ]
}
```

### 响应字段

`data` 为 `TradingDaysData`：

| 字段        | 类型  | 说明                     |
| ----------- | ----- | ------------------------ |
| `timestamp` | long  | 数据就绪时间（毫秒）。   |
| `item`      | array | 交易日列表，按时间升序。 |

`item[]` 为 `TradingDayItem`：

| 字段      | 类型   | 说明                                                                 |
| --------- | ------ | -------------------------------------------------------------------- |
| `date_ms` | long   | 单个交易日的 Asia/Shanghai 00:00:00 毫秒戳。                         |
| `date`    | string | 同一交易日的 `yyyyMMdd` 格式（Asia/Shanghai），方便直接展示 / 对账。 |
