# 股票行情 · history

同一查询条件优先使用批量命令，支持一至十个代码；需要指定单条命令、单条响应结构或单条特有行为时使用同页单标的部分。

<a id="market-history-batch"></a>

## 批量请求：market history-batch

共用选项见[共同参数](#shared-parameters)。

### 特有前提

- `--interval 1d --adjust none --source auto` 优先读取已确认的本地行情，并按标的和日期补查缺口。看 `meta.source` 确认实际来源，混合结果为 `mixed`。
- `--source local` 要求全部标的有本地覆盖，全程只读本地。周线、月线和复权行情由远端计算。

### 命令

```bash
hithink-finance market history-batch --thscodes <codes> --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
hithink-finance market history-batch --codes-file codes.txt --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
```

### 参数

| 参数                    | 必填 | 说明                                                       |
| ----------------------- | ---- | ---------------------------------------------------------- |
| `--thscodes <codes>`    | 是   | comma-separated complete thscodes; raw token limit applies |
| `--interval <interval>` | 否   | bar interval；可选: 1d, 1w, 1mo；默认: 1d                  |

### 窗口与分页

- 单次窗口最多 10 个日历年，支持 1d/1w/1mo；超限需缩小窗口。

### 结果与字段语义

价格数据模块，提供 A 股行情快照与历史 K 线序列。

- 价格类字段为原始货币计价，A 股恒为 `CNY`。

在同一时间窗口比较多只 A 股的历史走势。单次最多 10 个代码，支持 `1d` / `1w` / `1mo`，窗口跨度最长 10 个自然年；复权方式为 `forward` / `none` / `backward`，默认 `forward`。

这是原生批量查询接口；所有代码共用查询条件。去除代码首尾空白、按现有代码格式规范化后去重，按首次出现顺序返回。上限先按原始代码项数检查，重复代码仍占用请求额度。

#### 业务数据示例（CLI data）

以下示例包含一个有记录的标的组和一个合法空组。

```json
{
  "interval": "1d",
  "adjust": "forward",
  "item": [
    {
      "thscode": "600519.SH",
      "timestamp": 1767110400000,
      "item": [
        {
          "date_ms": 1767110400000,
          "open_price": 1611.602,
          "high_price": 1626.602,
          "low_price": 1601.722,
          "close_price": 1602.612,
          "volume": 3142572,
          "turnover": 5401389334.87
        }
      ]
    },
    {
      "thscode": "000001.SZ",
      "timestamp": null,
      "item": []
    }
  ]
}
```

#### 返回字段

`data` 字段：

| 字段               | 类型         | 说明                                              |
| ------------------ | ------------ | ------------------------------------------------- |
| `interval`         | string       | `1d` / `1w` / `1mo`，整批共用。                   |
| `adjust`           | string       | `forward` / `none` / `backward`，与本次请求一致。 |
| `item`             | array        | 按规范化代码首次出现顺序返回的有效标的组。        |
| `item[].thscode`   | string       | 该组的完整同花顺代码。                            |
| `item[].timestamp` | long \| null | 该组数据时间；合法空组为 `null`。                 |
| `item[].item`      | array        | 该标的的原始业务记录；合法空组为 `[]`。           |

每组 `item[]` 沿用原 K 线字段和升序；K 线记录本身不增加标的代码。
详细业务字段、单位和空值说明见历史 K 线。

有效标的按规范化代码首次出现顺序返回；未知或资产类型不匹配的代码省略其组，保留有效目标组并返回外层 `code=0`。有效标的无记录时保留 `{thscode,timestamp:null,item:[]}`。去重后仅一个目标且类型不支持返回 `3004`；其它全部无有效目标返回 `3001`。参数、整体上游或协议错误返回普通非零信封，`data=null`；目录不可用或身份歧义按整体错误处理。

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

### 特有错误与验收

- 补查失败返回整体错误。有效标的的空组仍保留。

### 批量与输入

- 每批最多 10 个原始代码；先检查上限再规范化和稳定去重。所有代码共享查询条件，超限时分批。
- data.item 按代码分组，每组包含 thscode、timestamp 与 item 原记录数组；业务记录位于 data.item[].item。空组保留，无效标的由服务按契约省略，CSV/NDJSON 每行是一个代码分组。
- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。

<a id="market-history"></a>

## 单标的请求：market history

共用选项见[共同参数](#shared-parameters)。

### 特有前提

- `--adjust none --source auto` 在交易日历和本地日线均覆盖时使用 DuckDB，否则整段查询远端。当前复权日线由远端计算。
- `--source local` 全程只读本地。缺少日历、标的或行情覆盖时返回 `DATA_INITIALIZATION_REQUIRED`，已确认的无交易日区间返回空列表。
- 本地单标的结果的 `data` 为 DuckDB 记录数组，远端结果的记录位于 `data.item`。

### 命令

```bash
hithink-finance market history --thscode <code> --start-ms <milliseconds> --end-ms <milliseconds> --format json
```

### 参数

| 参数               | 必填 | 说明                   |
| ------------------ | ---- | ---------------------- |
| `--thscode <code>` | 是   | single A-share thscode |

### 窗口与分页

- 单次请求窗口最多 10 年；超过时拆分为不重叠窗口并合并去重。

### 结果与字段语义

价格数据模块，提供 A 股行情快照与历史 K 线序列。

- 价格类字段为原始货币计价，A 股恒为 `CNY`。

获取单只标的的 A 股历史 K 线序列。接口层强约束：**每次请求仅一个 thscode**，
且 `[start, end]` 窗口跨度不超过 10 年。

#### 业务数据示例（CLI data）

```json
{
  "timestamp": 1747584000000,
  "item": [
    {
      "date_ms": 1716134400000,
      "open_price": 1611.602,
      "high_price": 1626.602,
      "low_price": 1601.722,
      "close_price": 1602.612,
      "volume": 3142572,
      "turnover": 5401389334.87
    }
  ]
}
```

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
| `--adjust <mode>`           | 否   | adjustment mode；可选: none, forward, backward；默认: forward               |
| `--output <path>`           | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`    | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |
