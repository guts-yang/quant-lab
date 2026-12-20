# `hithink-finance index catalog`

## 命令

```bash
hithink-finance index catalog --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--tag <tag>`            | 否   | index category；可选: cn_concept, region, tszs, industry；默认: cn_concept  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

指数数据域，承载同花顺指数列表浏览、成分股清单、指数行情快照与历史 K 线。
典型调用顺序：先用 catalog 或 meta 拿到目标指数的 `thscode`，再按场景取成分股、快照或历史 K 线。

- `thscode` 入参均会被 `trim().toUpperCase()` 标准化，**不接受逗号**，单次仅支持一个指数。
- 指数行情覆盖上证交易所指数（如 `000001.SH`）、深证交易所指数（如 `399001.SZ`）、同花顺板块（如 `886042.TI`）与同花顺行业指数（如 `881101.TI`）。

按 `tag`（概念 / 区域 / 特色 / 行业）列出同花顺指数清单，单 `tag` 一次性全量返回，
无分页参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1748102400000,
  "item": [
    {
      "thscode": "886042.TI",
      "name": "白酒概念"
    },
    {
      "thscode": "886041.TI",
      "name": "新能源车"
    }
  ]
}
```

### 响应字段

| 字段             | 类型   | 说明                                       |
| ---------------- | ------ | ------------------------------------------ |
| `timestamp`      | long   | 数据时间戳（毫秒）。                       |
| `item[].thscode` | string | 同花顺指数的完整 thscode，如 `886042.TI`。 |
| `item[].name`    | string | 同花顺指数展示名称。                       |

> 指数维度不暴露纯代码 `ticker`。
