# `hithink-finance fund returns`

## 特有前提

- 优先用 `--thscodes` 一次查询最多 20 个原始代码；单查也可用 `--thscode`，两者互斥。

## 命令

```bash
hithink-finance fund returns --thscodes 510300.SH,158001.SZ --output result.json --format json
hithink-finance fund returns --codes-file codes.txt --output result.json --format json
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

单查与批查使用同一统计口径。收益率使用百分数原值。可见指标的缺值返回 `null`。即使收益率或同类平均缺值，只要上游有排名或排名总数，仍会独立返回。

缺少两种参数时返回 `1001`，同时提供时返回 `1004`。批量代码格式有误返回 `1002`，超过 20 个输入代码返回 `1003`。

### 业务数据示例（CLI data）

以下为批量响应，节选部分指标。通过 `thscode` 单查时，每条结果省略 `thscode` 字段。

```json
{
  "timestamp": 1794967200000,
  "item": [
    {
      "thscode": "510300.SH",
      "return_month": -3.33,
      "return_tmonth": 0.03,
      "return_hyear": 0.19,
      "return_year": 19.66,
      "return_tyear": 28.69,
      "return_fyear": 1.77,
      "return_nowyear": 2.49,
      "return_now": 121.58
    },
    {
      "thscode": "158001.SZ",
      "return_year": null,
      "return_now": -0.32,
      "peer_average_year": null,
      "rank_year": 615,
      "rank_total_year": 4754
    }
  ]
}
```

### 返回字段

`data.item[]` 字段。外网完整视图包含 10 项自身收益、8 项同类平均、8 项同类排名和 8 项排名总数。

| 字段                   | 类型            | 说明                                             |
| ---------------------- | --------------- | ------------------------------------------------ |
| `thscode`              | string          | 批量查询返回带市场后缀的完整基金代码，单查省略。 |
| `return_month`         | number 或 null  | 近一月收益率，百分数原值。                       |
| `return_week`          | number 或 null  | 近一周收益率，百分数原值。                       |
| `return_tmonth`        | number 或 null  | 近三月收益率，百分数原值。                       |
| `return_hyear`         | number 或 null  | 近半年收益率，百分数原值。                       |
| `return_year`          | number 或 null  | 近一年收益率，百分数原值。                       |
| `return_twoyear`       | number 或 null  | 近两年收益率，百分数原值。                       |
| `return_tyear`         | number 或 null  | 近三年收益率，百分数原值。                       |
| `return_fyear`         | number 或 null  | 近五年收益率，百分数原值。                       |
| `return_nowyear`       | number 或 null  | 今年以来收益率，百分数原值。                     |
| `return_now`           | number 或 null  | 成立以来收益率，百分数原值。                     |
| `peer_average_week`    | number 或 null  | 近一周同类平均收益率，百分数原值。               |
| `peer_average_month`   | number 或 null  | 近一月同类平均收益率，百分数原值。               |
| `peer_average_tmonth`  | number 或 null  | 近三月同类平均收益率，百分数原值。               |
| `peer_average_hyear`   | number 或 null  | 近半年同类平均收益率，百分数原值。               |
| `peer_average_year`    | number 或 null  | 近一年同类平均收益率，百分数原值。               |
| `peer_average_twoyear` | number 或 null  | 近两年同类平均收益率，百分数原值。               |
| `peer_average_tyear`   | number 或 null  | 近三年同类平均收益率，百分数原值。               |
| `peer_average_fyear`   | number 或 null  | 近五年同类平均收益率，百分数原值。               |
| `rank_week`            | integer 或 null | 近一周同类排名。                                 |
| `rank_month`           | integer 或 null | 近一月同类排名。                                 |
| `rank_tmonth`          | integer 或 null | 近三月同类排名。                                 |
| `rank_hyear`           | integer 或 null | 近半年同类排名。                                 |
| `rank_year`            | integer 或 null | 近一年同类排名。                                 |
| `rank_twoyear`         | integer 或 null | 近两年同类排名。                                 |
| `rank_tyear`           | integer 或 null | 近三年同类排名。                                 |
| `rank_fyear`           | integer 或 null | 近五年同类排名。                                 |
| `rank_total_week`      | integer 或 null | 近一周参与同类排名的基金总数。                   |
| `rank_total_month`     | integer 或 null | 近一月参与同类排名的基金总数。                   |
| `rank_total_tmonth`    | integer 或 null | 近三月参与同类排名的基金总数。                   |
| `rank_total_hyear`     | integer 或 null | 近半年参与同类排名的基金总数。                   |
| `rank_total_year`      | integer 或 null | 近一年参与同类排名的基金总数。                   |
| `rank_total_twoyear`   | integer 或 null | 近两年参与同类排名的基金总数。                   |
| `rank_total_tyear`     | integer 或 null | 近三年参与同类排名的基金总数。                   |
| `rank_total_fyear`     | integer 或 null | 近五年参与同类排名的基金总数。                   |

近一年比较使用 year 字段；收益率按百分数原值交付，保留 null。

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
