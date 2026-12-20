# 基金 · history

同一查询条件优先使用批量命令，支持一至十个代码；需要指定单条命令、单条响应结构或单条特有行为时使用同页单标的部分。

<a id="fund-history-batch"></a>

## 批量请求：fund history-batch

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance fund history-batch --thscodes <codes> --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
hithink-finance fund history-batch --codes-file codes.txt --start-ms <milliseconds> --end-ms <milliseconds> --output result.json --format json
```

### 参数

| 参数                 | 必填 | 说明                                                       |
| -------------------- | ---- | ---------------------------------------------------------- |
| `--thscodes <codes>` | 是   | comma-separated complete thscodes; raw token limit applies |

### 窗口与分页

- 单次窗口最多 5 个日历年，固定 1d；实际行情可用范围为近 5 年。

### 结果与字段语义

- 标的代码须带市场后缀。快照接口使用 `thscode`（支持英文逗号分隔），历史批量接口使用 `thscodes`；快照支持 ETF/LOF，历史日线仅支持 ETF。价格字段按原始货币计价。

比较多只 ETF 的前复权历史日线，单次最多 10 个代码，仅支持 `1d`。查询窗口最长 5 个自然年，可获取的实际行情为近 5 年；较早数据可能为空，5 年窗口上限并不保证任意历史年份均有行情。

这是原生批量查询接口；所有代码共用查询条件。去除代码首尾空白、按现有代码格式规范化后去重，按首次出现顺序返回。上限先按原始代码项数检查，重复代码仍占用请求额度。

#### 业务数据示例（CLI data）

以下示例包含一个有记录的标的组和一个合法空组。

```json
{
  "interval": "1d",
  "adjust": null,
  "item": [
    {
      "thscode": "510300.SH",
      "timestamp": 1767110400000,
      "item": [
        {
          "date_ms": 1767110400000,
          "volume": 332046160,
          "turnover": 1709347700,
          "open_price": 4.728,
          "high_price": 4.769,
          "low_price": 4.687,
          "close_price": 4.759
        },
        {
          "date_ms": 1767110400000,
          "volume": 306679330,
          "turnover": 1581145200,
          "open_price": 4.721,
          "high_price": 4.76,
          "low_price": 4.712,
          "close_price": 4.746
        }
      ]
    },
    {
      "thscode": "159915.SZ",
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
详细业务字段、单位和空值说明见[场内基金历史日线行情](fund-history.md#fund-history)。

有效标的按规范化代码首次出现顺序返回；未知或资产类型不匹配的代码省略其组，保留有效目标组并返回外层 `code=0`。有效标的无记录时保留 `{thscode,timestamp:null,item:[]}`。去重后仅一个目标且类型不支持返回 `3004`；其它全部无有效目标返回 `3001`。参数、整体上游或协议错误返回普通非零信封，`data=null`；目录不可用或身份歧义按整体错误处理。

### 批量与输入

- 每批最多 10 个原始代码；先检查上限再规范化和稳定去重。所有代码共享查询条件，超限时分批。
- data.item 按代码分组，每组包含 thscode、timestamp 与 item 原记录数组；业务记录位于 data.item[].item。空组保留，无效标的由服务按契约省略，CSV/NDJSON 每行是一个代码分组。
- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。

<a id="fund-history"></a>

## 单标的请求：fund history

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance fund history --thscode <code> --start-ms <milliseconds> --end-ms <milliseconds> --format json
```

### 参数

| 参数               | 必填 | 说明               |
| ------------------ | ---- | ------------------ |
| `--thscode <code>` | 是   | single ETF thscode |

### 窗口与分页

- 单次请求窗口最多 5 年；更长范围按允许的日期参数分段并核对边界。

### 结果与字段语义

- 标的代码须带市场后缀。快照接口使用 `thscode`（支持英文逗号分隔），历史批量接口使用 `thscodes`；快照支持 ETF/LOF，历史日线仅支持 ETF。价格字段按原始货币计价。

仅支持 ETF；单次只允许一个 `thscode`，查询窗口最长 5 个自然年。价格数据采用前复权口径；实际行情可获取范围为近 5 年。

#### 业务数据示例（CLI data）

```json
{
  "timestamp": 1784131200000,
  "thscode": "510300.SH",
  "interval": "1d",
  "adjust": null,
  "item": [
    {
      "date_ms": 1626624000000,
      "volume": 332046160,
      "turnover": 1709347700,
      "open_price": 4.728,
      "high_price": 4.769,
      "low_price": 4.687,
      "close_price": 4.759
    },
    {
      "date_ms": 1626710400000,
      "volume": 306679330,
      "turnover": 1581145200,
      "open_price": 4.721,
      "high_price": 4.76,
      "low_price": 4.712,
      "close_price": 4.746
    }
  ]
}
```

#### 返回字段

`data` 字段：

| 字段        | 类型   | 说明                                            |
| ----------- | ------ | ----------------------------------------------- |
| `timestamp` | long   | 数据就绪时间，取序列中最新一根 K 线的有效时间。 |
| `thscode`   | string | 请求中的 ETF thscode。                          |
| `interval`  | string | K 线周期，固定为 `1d`。                         |
| `adjust`    | null   | 当前固定为 `null`；价格数据仍采用前复权口径。   |
| `item`      | array  | 历史日线数据列表。                              |

`data.item[]` 字段：

| 字段          | 类型   | 说明                           |
| ------------- | ------ | ------------------------------ |
| `date_ms`     | long   | 交易日期，毫秒级 Unix 时间戳。 |
| `open_price`  | number | 前复权开盘价。                 |
| `high_price`  | number | 前复权最高价。                 |
| `low_price`   | number | 前复权最低价。                 |
| `close_price` | number | 前复权收盘价。                 |
| `volume`      | number | 成交量。                       |
| `turnover`    | number | 成交额。                       |

<a id="shared-parameters"></a>

## 共同参数

| 参数                        | 必填 | 说明                                                                        |
| --------------------------- | ---- | --------------------------------------------------------------------------- |
| `--interval <interval>`     | 否   | bar interval；可选: 1d；默认: 1d                                            |
| `--start-ms <milliseconds>` | 是   | start timestamp；上游参数: start                                            |
| `--end-ms <milliseconds>`   | 是   | end timestamp；上游参数: end                                                |
| `--output <path>`           | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`    | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |
