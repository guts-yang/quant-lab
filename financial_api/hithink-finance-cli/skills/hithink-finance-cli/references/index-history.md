# 指数与板块 · history

同一查询条件优先使用批量命令，支持一至十个代码；需要指定单条命令、单条响应结构或单条特有行为时使用同页单标的部分。

<a id="index-history-batch"></a>

## 批量请求：index history-batch

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance index history-batch --thscodes <codes> --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
hithink-finance index history-batch --codes-file codes.txt --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
```

### 参数

| 参数                    | 必填 | 说明                                                       |
| ----------------------- | ---- | ---------------------------------------------------------- |
| `--thscodes <codes>`    | 是   | comma-separated complete thscodes; raw token limit applies |
| `--interval <interval>` | 否   | bar interval；可选: 1d；默认: 1d                           |

### 窗口与分页

- 目前仅支持查询近 5 年的指数历史数据；时间参数按接口契约提供。

### 结果与字段语义

指数数据域，承载同花顺指数列表浏览、成分股清单、指数行情快照与历史 K 线。
典型调用顺序：先用 catalog 或 meta 拿到目标指数的 `thscode`，再按场景取成分股、快照或历史 K 线。

- `thscode` 入参均会被 `trim().toUpperCase()` 标准化，**不接受逗号**，单次仅支持一个指数。
- 指数行情覆盖上证交易所指数（如 `000001.SH`）、深证交易所指数（如 `399001.SZ`）、同花顺板块（如 `886042.TI`）与同花顺行业指数（如 `881101.TI`）。

在同一时间窗口比较交易所指数、同花顺概念或行业指数。单次最多 10 个代码，仅支持日线 `1d`；查询范围为近 5 个自然年，下界以本次查询日（`Asia/Shanghai`）向前滚动 5 年的当地零点计算。例如查询日为 2026-11-03，下界为 2021-11-03 零点；并非任意两个历史日期间的 5 年跨度。

这是原生批量查询接口；所有代码共用查询条件。去除代码首尾空白、按现有代码格式规范化后去重，按首次出现顺序返回。上限先按原始代码项数检查，重复代码仍占用请求额度。

#### 业务数据示例（CLI data）

以下示例包含一个有记录的标的组和一个合法空组。

```json
{
  "interval": "1d",
  "adjust": null,
  "item": [
    {
      "thscode": "000001.SH",
      "timestamp": 1767110400000,
      "item": [
        {
          "date_ms": 1767110400000,
          "open_price": 3108.22,
          "high_price": 3125.74,
          "low_price": 3101.15,
          "close_price": 3120.68,
          "volume": 281000000,
          "turnover": 360000000000
        }
      ]
    },
    {
      "thscode": "399001.SZ",
      "timestamp": null,
      "item": []
    }
  ]
}
```

#### 返回字段

`data` 字段：

| 字段               | 类型         | 说明                                       |
| ------------------ | ------------ | ------------------------------------------ |
| `interval`         | string       | 固定为 `1d`（日线）。                      |
| `adjust`           | null         | 固定为 `null`。                            |
| `item`             | array        | 按规范化代码首次出现顺序返回的有效标的组。 |
| `item[].thscode`   | string       | 该组的完整同花顺代码。                     |
| `item[].timestamp` | long \| null | 该组数据时间；合法空组为 `null`。          |
| `item[].item`      | array        | 该标的的原始业务记录；合法空组为 `[]`。    |

每组 `item[]` 沿用原 K 线字段和升序；K 线记录本身不增加标的代码。
详细业务字段、单位和空值说明见[指数历史 K 线](index-history.md#index-history)。

有效标的按规范化代码首次出现顺序返回；未知或资产类型不匹配的代码省略其组，保留有效目标组并返回外层 `code=0`。有效标的无记录时保留 `{thscode,timestamp:null,item:[]}`。去重后仅一个目标且类型不支持返回 `3004`；其它全部无有效目标返回 `3001`。参数、整体上游或协议错误返回普通非零信封，`data=null`；目录不可用或身份歧义按整体错误处理。

### 批量与输入

- 每批最多 10 个原始代码；先检查上限再规范化和稳定去重。所有代码共享查询条件，超限时分批。
- data.item 按代码分组，每组包含 thscode、timestamp 与 item 原记录数组；业务记录位于 data.item[].item。空组保留，无效标的由服务按契约省略，CSV/NDJSON 每行是一个代码分组。
- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。

<a id="index-history"></a>

## 单标的请求：index history

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance index history --thscode <code> --start-ms <milliseconds> --end-ms <milliseconds> --format json
```

### 参数

| 参数               | 必填 | 说明                 |
| ------------------ | ---- | -------------------- |
| `--thscode <code>` | 是   | single index thscode |

### 窗口与分页

- 目前仅支持查询近 5 年的指数历史数据；时间参数按接口契约提供。

### 结果与字段语义

指数数据域，承载同花顺指数列表浏览、成分股清单、指数行情快照与历史 K 线。
典型调用顺序：先用 catalog 或 meta 拿到目标指数的 `thscode`，再按场景取成分股、快照或历史 K 线。

- `thscode` 入参均会被 `trim().toUpperCase()` 标准化，**不接受逗号**，单次仅支持一个指数。
- 指数行情覆盖上证交易所指数（如 `000001.SH`）、深证交易所指数（如 `399001.SZ`）、同花顺板块（如 `886042.TI`）与同花顺行业指数（如 `881101.TI`）。

获取单只指数的历史 K 线序列。每次请求仅支持一个 `thscode`，只支持 `start` / `end` 时间区间模式，
目前仅支持查询近 5 个自然年的数据，下界以查询日（`Asia/Shanghai`）向前滚动 5 年的当地零点计算。指数无复权语义，因此没有 `adjust` 参数；本接口也没有 `offset` 参数。

#### 业务数据示例（CLI data）

```json
{
  "timestamp": 1747584000000,
  "adjust": null,
  "item": [
    {
      "date_ms": 1716134400000,
      "open_price": 3108.22,
      "high_price": 3125.74,
      "low_price": 3101.15,
      "close_price": 3120.68,
      "volume": 281000000,
      "turnover": 360000000000
    }
  ]
}
```

#### 响应字段

`data` 为 `HistoricalData`，`item[]` 为 `PriceBarItem`，字段结构与
A 股历史 K 线 一致。指数接口响应中的 `data.adjust`
固定为 `null`。

#### 响应字段

`data` 为 `HistoricalData`：

| 字段        | 类型  | 说明                                                        |
| ----------- | ----- | ----------------------------------------------------------- |
| `timestamp` | long  | 数据就绪时间（毫秒），为序列中最新一根 K 线的上游有效时间。 |
| `item`      | array | K 线列表。                                                  |

`item[]` 为 `PriceBarItem`：

| 字段          | 类型   | 说明                 |
| ------------- | ------ | -------------------- |
| `date_ms`     | long   | K 线日期（毫秒）。   |
| `open_price`  | number | 开盘价。             |
| `high_price`  | number | 最高价。             |
| `low_price`   | number | 最低价。             |
| `close_price` | number | 收盘价。             |
| `volume`      | number | 成交量（股）。       |
| `turnover`    | number | 成交额（原始货币）。 |

<a id="shared-parameters"></a>

## 共同参数

| 参数                        | 必填 | 说明                                                                        |
| --------------------------- | ---- | --------------------------------------------------------------------------- |
| `--start-ms <milliseconds>` | 是   | start timestamp；上游参数: start                                            |
| `--end-ms <milliseconds>`   | 是   | end timestamp；上游参数: end                                                |
| `--output <path>`           | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`    | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |
