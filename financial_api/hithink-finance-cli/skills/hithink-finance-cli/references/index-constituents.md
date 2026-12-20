# `hithink-finance index constituents`

## 命令

```bash
hithink-finance index constituents --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single index thscode                                                        |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

指数数据域，承载同花顺指数列表浏览、成分股清单、指数行情快照与历史 K 线。
典型调用顺序：先用 catalog 或 meta 拿到目标指数的 `thscode`，再按场景取成分股、快照或历史 K 线。

- `thscode` 入参均会被 `trim().toUpperCase()` 标准化，**不接受逗号**，单次仅支持一个指数。
- 指数行情覆盖上证交易所指数（如 `000001.SH`）、深证交易所指数（如 `399001.SZ`）、同花顺板块（如 `886042.TI`）与同花顺行业指数（如 `881101.TI`）。

按单个指数 `thscode` 返回当前成分股清单。
支持同花顺板块指数（如 `886042.TI`）与标准指数（如沪深 300 `000300.SH` / `399300.SZ`）。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1748102400000,
  "item": [
    {
      "thscode": "600519.SH",
      "ticker": "600519",
      "name": "贵州茅台"
    },
    {
      "thscode": "000858.SZ",
      "ticker": "000858",
      "name": "五粮液"
    }
  ]
}
```

### 响应字段

| 字段             | 类型   | 说明                 |
| ---------------- | ------ | -------------------- |
| `timestamp`      | long   | 数据时间戳（毫秒）。 |
| `item[].thscode` | string | 成分股完整 thscode。 |
| `item[].ticker`  | string | 成分股纯代码。       |
| `item[].name`    | string | 成分股展示名称。     |
