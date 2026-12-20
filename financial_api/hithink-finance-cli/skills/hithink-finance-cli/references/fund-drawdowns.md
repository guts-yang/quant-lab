# `hithink-finance fund drawdowns`

## 特有前提

- 优先用 `--thscodes` 一次查询最多 20 个原始代码；单查也可用 `--thscode`，两者互斥。

## 命令

```bash
hithink-finance fund drawdowns --thscodes 510300.SH,158001.SZ --output result.json --format json
hithink-finance fund drawdowns --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 否   | single fund thscode                                                         |
| `--thscodes <codes>`     | 否   | 1-20 comma-separated fund thscodes                                          |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

响应中的时间戳采用毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- `thscode` 是基金唯一标识，必须保留市场后缀。收益率、占比和回撤字段为百分数原值。
- 区间收益、最大回撤和最新净值快照支持每批 1 至 20 只。用英文逗号分隔完整代码，按首次出现的请求顺序返回有数据的基金，重复代码只计一次查询。批次全未知返回 `3001`，查询成功但全批无可用数据返回 `3002`。

最大回撤使用非负的百分数原值。例如 `2.3574` 表示最大回撤幅度为 `2.3574%`。真实的 `0` 照常返回，缺值省略。

缺少两种参数时返回 `1001`，同时提供时返回 `1004`。批量代码格式有误返回 `1002`，超过 20 个输入代码返回 `1003`。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1794967200000,
  "item": [
    {
      "thscode": "510300.SH",
      "ticker": "510300",
      "week": 2.3574,
      "month": 3.6,
      "tmonth": 6.8,
      "hyear": 9.1,
      "year": 12.5,
      "twoyear": 18.4,
      "tyear": 21.7,
      "fyear": 28.9,
      "nowyear": 7.3,
      "now": 31.2
    },
    {
      "thscode": "158001.SZ",
      "ticker": "158001",
      "week": 0,
      "month": 0.75
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段      | 类型   | 说明               |
| --------- | ------ | ------------------ |
| `thscode` | string | 完整同花顺代码。   |
| `ticker`  | string | 纯代码，用于展示。 |
| `week`    | number | 近一周最大回撤。   |
| `month`   | number | 近一月最大回撤。   |
| `tmonth`  | number | 近三月最大回撤。   |
| `hyear`   | number | 近半年最大回撤。   |
| `year`    | number | 近一年最大回撤。   |
| `twoyear` | number | 近两年最大回撤。   |
| `tyear`   | number | 近三年最大回撤。   |
| `fyear`   | number | 近五年最大回撤。   |
| `nowyear` | number | 今年以来最大回撤。 |
| `now`     | number | 成立以来最大回撤。 |

比较近一年抗跌能力使用 year 字段；最大回撤为非负百分数原值，数值越小回撤越小，真实 0 保留，缺失值不补 0。

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
