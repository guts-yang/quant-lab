# 财务报表 · income

同一查询条件优先使用批量命令，支持一至十个代码；需要指定单条命令、单条响应结构或单条特有行为时使用同页单标的部分。

<a id="financials-income-batch"></a>

## 批量请求：financials income-batch

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance financials income-batch --thscodes <codes> --output result.json --format json
hithink-finance financials income-batch --codes-file codes.txt --output result.json --format json
```

### 参数

| 参数                 | 必填 | 说明                                                       |
| -------------------- | ---- | ---------------------------------------------------------- |
| `--thscodes <codes>` | 是   | comma-separated complete thscodes; raw token limit applies |

### 窗口与分页

- 所有代码共享 period 以及最近 N 期或起止区间；两种模式互斥。

### 结果与字段语义

财务报表模块，提供 A 股整体合并报表（consolidated）多期序列，覆盖利润表、资产负债表、现金流量表。

- 所有金额字段单位为**原币元**，`basic_eps` 单位为**元/股**（量级远小于金额字段，不可做单位换算）；A 股币种恒为 `CNY`。
- 字段为 `null` 表示「该期未披露」，透传不补零。

**取数模式**

三个接口共用两种取数模式，**互斥、二选一**：

| 模式      | 触发条件                         | 行为                                                           |
| --------- | -------------------------------- | -------------------------------------------------------------- |
| 最近 N 期 | 不传 `start` / `end`             | 返回最近 `limit` 期，按 `period_end` 降序。                    |
| 时间区间  | 同时传 `start` + `end`（毫秒戳） | 返回 `[start, end]` 闭区间内全部报告期，按 `period_end` 降序。 |

同时传 `start`/`end` 与 `limit`，或仅传 `start`、仅传 `end`（半开区间），返回 `code=1004`。

**共有响应字段**

每条 `item` 都含以下元数据字段，`data.item[].timestamp` 取该组记录中最大的 `period_end_ms`，合法空组为 `null`：

| 字段             | 类型   | 说明                                   |
| ---------------- | ------ | -------------------------------------- |
| `thscode`        | string | 带交易所后缀的完整 thscode。           |
| `ticker`         | string | 纯代码（不含后缀）。                   |
| `period`         | enum   | 入参 `period` 回显。                   |
| `fiscal_year`    | int    | 财年（自然年）。                       |
| `fiscal_period`  | string | `FY` / `Q1` / `Q2` / `Q3` / `Q4`。     |
| `report_date_ms` | long   | 披露日（毫秒）。                       |
| `period_end_ms`  | long   | 报告期末（Asia/Shanghai 零点毫秒戳）。 |
| `currency`       | string | 币种，A 股恒为 `CNY`。                 |

对比多只 A 股的整体合并利润表，单次最多 10 个代码。所有标的共用报告期和取数模式：`annual` / `quarterly`；最近 N 期的 `limit` 默认 4、范围 1 至 20；或同时提供 `start` / `end` 查询不超过 10 个自然年的区间。两种模式互斥，半开区间或区间与 `limit` 混用返回 `1004`。

这是原生批量查询接口；所有代码共用查询条件。去除代码首尾空白、按现有代码格式规范化后去重，按首次出现顺序返回。上限先按原始代码项数检查，重复代码仍占用请求额度。

#### 业务数据示例（CLI data）

以下示例包含一个有记录的标的组和一个合法空组。

```json
{
  "item": [
    {
      "thscode": "600519.SH",
      "timestamp": 1735574400000,
      "item": [
        {
          "thscode": "600519.SH",
          "ticker": "600519",
          "period": "annual",
          "fiscal_year": 2024,
          "fiscal_period": "FY",
          "report_date_ms": 1735574400000,
          "period_end_ms": 1735574400000,
          "currency": "CNY",
          "operating_income": 174144000000,
          "operating_costs": 13000000000,
          "operating_expenses": 50000000000,
          "sales_fee": 5000000000,
          "manage_fee": 9000000000,
          "research_and_development_expenses": 150000000,
          "operating_profit": 124000000000,
          "interest_expenses": 0,
          "profit_total": 124000000000,
          "income_tax_expense": 31000000000,
          "net_profit": 93000000000,
          "parent_holder_net_profit": 86000000000,
          "basic_eps": 68.5
        }
      ]
    },
    {
      "thscode": "000858.SZ",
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
| `item`             | array        | 按规范化代码首次出现顺序返回的有效标的组。 |
| `item[].thscode`   | string       | 该组的完整同花顺代码。                     |
| `item[].timestamp` | long \| null | 该组数据时间；合法空组为 `null`。          |
| `item[].item`      | array        | 该标的的原始业务记录；合法空组为 `[]`。    |

每组 `item[]` 沿用原财报的全部字段及报告期倒序，包括行级 `thscode`、`ticker`、报告期和币种等元数据。`limit` 按每个代码分别生效。
详细业务字段、单位和空值说明见利润表。

有效标的按规范化代码首次出现顺序返回；未知或资产类型不匹配的代码省略其组，保留有效目标组并返回外层 `code=0`。有效标的无记录时保留 `{thscode,timestamp:null,item:[]}`。去重后仅一个目标且类型不支持返回 `3004`；其它全部无有效目标返回 `3001`。参数、整体上游或协议错误返回普通非零信封，`data=null`；目录不可用或身份歧义按整体错误处理。

#### 返回字段

除上文“共有响应字段”外，利润表 `data.item[].item[]` 还包含：

| 字段                                | 类型   | 说明                                 |
| ----------------------------------- | ------ | ------------------------------------ |
| `operating_income`                  | number | 营业收入（原币元）。                 |
| `operating_costs`                   | number | 营业成本（原币元）。                 |
| `operating_expenses`                | number | 营业总成本（原币元）。               |
| `sales_fee`                         | number | 销售费用（原币元）。                 |
| `manage_fee`                        | number | 管理费用（原币元）。                 |
| `research_and_development_expenses` | number | 研发费用（原币元）。                 |
| `operating_profit`                  | number | 营业利润（原币元）。                 |
| `interest_expenses`                 | number | 利息费用（原币元）。                 |
| `profit_total`                      | number | 利润总额（原币元）。                 |
| `income_tax_expense`                | number | 所得税费用（原币元）。               |
| `net_profit`                        | number | 净利润（原币元）。                   |
| `parent_holder_net_profit`          | number | 归属于母公司股东的净利润（原币元）。 |
| `basic_eps`                         | number | 基本每股收益（元/股）。              |

### 批量与输入

- 每批最多 10 个原始代码；先检查上限再规范化和稳定去重。所有代码共享查询条件，超限时分批。
- data.item 按代码分组，每组包含 thscode、timestamp 与 item 原记录数组；业务记录位于 data.item[].item。空组保留，无效标的由服务按契约省略，CSV/NDJSON 每行是一个代码分组。
- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。

<a id="financials-income"></a>

## 单标的请求：financials income

共用选项见[共同参数](#shared-parameters)。

### 命令

```bash
hithink-finance financials income --thscode <code> --format json
```

### 参数

| 参数               | 必填 | 说明                   |
| ------------------ | ---- | ---------------------- |
| `--thscode <code>` | 是   | single A-share thscode |

### 窗口与分页

- 单次请求窗口最多 10 年；超过时拆分为不重叠窗口并合并去重。

### 结果与字段语义

财务报表模块，提供 A 股整体合并报表（consolidated）多期序列，覆盖利润表、资产负债表、现金流量表。

- 所有金额字段单位为**原币元**，`basic_eps` 单位为**元/股**（量级远小于金额字段，不可做单位换算）；A 股币种恒为 `CNY`。
- 字段为 `null` 表示「该期未披露」，透传不补零。

**取数模式**

三个接口共用两种取数模式，**互斥、二选一**：

| 模式      | 触发条件                         | 行为                                                           |
| --------- | -------------------------------- | -------------------------------------------------------------- |
| 最近 N 期 | 不传 `start` / `end`             | 返回最近 `limit` 期，按 `period_end` 降序。                    |
| 时间区间  | 同时传 `start` + `end`（毫秒戳） | 返回 `[start, end]` 闭区间内全部报告期，按 `period_end` 降序。 |

同时传 `start`/`end` 与 `limit`，或仅传 `start`、仅传 `end`（半开区间），返回 `code=1004`。

**共有响应字段**

每条 `item` 都含以下元数据字段，`data.timestamp` 取响应中最大的 `period_end_ms`：

| 字段             | 类型   | 说明                                   |
| ---------------- | ------ | -------------------------------------- |
| `thscode`        | string | 带交易所后缀的完整 thscode。           |
| `ticker`         | string | 纯代码（不含后缀）。                   |
| `period`         | enum   | 入参 `period` 回显。                   |
| `fiscal_year`    | int    | 财年（自然年）。                       |
| `fiscal_period`  | string | `FY` / `Q1` / `Q2` / `Q3` / `Q4`。     |
| `report_date_ms` | long   | 披露日（毫秒）。                       |
| `period_end_ms`  | long   | 报告期末（Asia/Shanghai 零点毫秒戳）。 |
| `currency`       | string | 币种，A 股恒为 `CNY`。                 |

A 股整体合并利润表多期序列。取数模式与参数见上文。

#### 业务数据示例（CLI data）

```json
{
  "timestamp": 1735574400000,
  "item": [
    {
      "thscode": "600519.SH",
      "ticker": "600519",
      "period": "annual",
      "fiscal_year": 2024,
      "fiscal_period": "FY",
      "report_date_ms": 1735574400000,
      "period_end_ms": 1735574400000,
      "currency": "CNY",
      "operating_income": 174144000000,
      "operating_costs": 13000000000,
      "operating_expenses": 50000000000,
      "sales_fee": 5000000000,
      "manage_fee": 9000000000,
      "research_and_development_expenses": 150000000,
      "operating_profit": 124000000000,
      "interest_expenses": 0,
      "profit_total": 124000000000,
      "income_tax_expense": 31000000000,
      "net_profit": 93000000000,
      "parent_holder_net_profit": 86000000000,
      "basic_eps": 68.5
    }
  ]
}
```

#### 返回字段

除上文“共有响应字段”外，利润表 `data.item[]` 还包含：

| 字段                                | 类型   | 说明                                 |
| ----------------------------------- | ------ | ------------------------------------ |
| `operating_income`                  | number | 营业收入（原币元）。                 |
| `operating_costs`                   | number | 营业成本（原币元）。                 |
| `operating_expenses`                | number | 营业总成本（原币元）。               |
| `sales_fee`                         | number | 销售费用（原币元）。                 |
| `manage_fee`                        | number | 管理费用（原币元）。                 |
| `research_and_development_expenses` | number | 研发费用（原币元）。                 |
| `operating_profit`                  | number | 营业利润（原币元）。                 |
| `interest_expenses`                 | number | 利息费用（原币元）。                 |
| `profit_total`                      | number | 利润总额（原币元）。                 |
| `income_tax_expense`                | number | 所得税费用（原币元）。               |
| `net_profit`                        | number | 净利润（原币元）。                   |
| `parent_holder_net_profit`          | number | 归属于母公司股东的净利润（原币元）。 |
| `basic_eps`                         | number | 基本每股收益（元/股）。              |

<a id="shared-parameters"></a>

## 共同参数

| 参数                        | 必填 | 说明                                                                        |
| --------------------------- | ---- | --------------------------------------------------------------------------- |
| `--period <period>`         | 否   | financial period；可选: annual, quarterly；默认: annual                     |
| `--limit <number>`          | 否   | recent report count (1-20)                                                  |
| `--start-ms <milliseconds>` | 否   | range start in milliseconds；上游参数: start                                |
| `--end-ms <milliseconds>`   | 否   | range end in milliseconds；上游参数: end                                    |
| `--output <path>`           | 否   | write the response or data rows to a file                                   |
| `--file-format <format>`    | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |
