# `hithink-finance special auction-opportunities`

## 命令

```bash
hithink-finance special auction-opportunities --format json
hithink-finance special auction-opportunities --codes-file codes.txt --output result.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--date <value>`         | 否   | optional date YYYY-MM-DD                                                    |
| `--warn-types <value>`   | 否   | comma-separated opportunity types 68710 through 68727；上游参数: warn_types |
| `--market <value>`       | 否   | market；可选: a_share, sh_sz_main, sh_a, sz_a, gem, star；默认: a_share     |
| `--exclude-st <value>`   | 否   | exclude-st；默认: false；上游参数: exclude_st                               |
| `--thscodes <value>`     | 否   | thscodes                                                                    |
| `--sort-by <value>`      | 否   | sort-by；可选: warn_time, warn_type；默认: warn_time；上游参数: sort_by     |
| `--sort-order <value>`   | 否   | sort-order；可选: asc, desc；默认: desc；上游参数: sort_order               |
| `--page <value>`         | 否   | page number starting at 1；默认: 1                                          |
| `--size <value>`         | 否   | page rows (1-20)；默认: 20                                                  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--page` + `--size` 请求指定页，以 pagination.has_next 判断结束；保留记录顺序和空值。

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

筛选实时或历史集合竞价机会，一个股票可包含多条机会记录。涨幅为小数比例，数量保持返回尺度；数量单位尚未定义。说明和评级保留原值，关联板块保留 JSON 或 `null`。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "timestamp": 1791957420099,
  "trade_date": "2026-10-12",
  "mode": "history",
  "item": [
    {
      "thscode": "603190.SH",
      "ticker": "603190",
      "name": "亚通精工",
      "warn_type": "68710",
      "warn_name": "涨停试盘",
      "warn_timestamp": 1791767895000,
      "bid_price": 16.03,
      "bid_change_ratio": 0,
      "bid_amount": 137858,
      "previous_amount": 29087826,
      "bid_volume": 8600,
      "previous_volume": 1847020,
      "explain": "1.0",
      "grade": null,
      "related_block": null
    }
  ],
  "pagination": {
    "page": 1,
    "size": 20,
    "total": 33,
    "has_next": true
  }
}
```

### 返回字段

**`data` 元数据**

| 字段         | 类型    | 说明                                      |
| ------------ | ------- | ----------------------------------------- |
| `timestamp`  | integer | 快照采样时间；单位：毫秒                  |
| `trade_date` | date    | 所属交易日                                |
| `mode`       | enum    | real_time/history                         |
| `item`       | array   | 业务记录列表                              |
| `pagination` | object  | 分页对象，包含page、size、total和has_next |

**`data.item[]` 字段**

| 字段               | 类型           | 说明                                               |
| ------------------ | -------------- | -------------------------------------------------- |
| `thscode`          | string         | 标准A股标识                                        |
| `ticker`           | string         | 6位股票代码                                        |
| `name`             | string         | 股票名称                                           |
| `warn_type`        | string         | 原始异动类型码                                     |
| `warn_name`        | string \| null | 返回类型名称；新未知类型暂null，原码保留           |
| `warn_timestamp`   | integer        | 异动发生时间；单位：毫秒                           |
| `bid_price`        | number \| null | 匹配价；单位：元                                   |
| `bid_change_ratio` | number \| null | 竞价涨幅；单位：小数比例                           |
| `bid_amount`       | number \| null | 竞价金额；单位：元                                 |
| `previous_amount`  | number \| null | 昨日成交额；单位：元                               |
| `bid_volume`       | number \| null | 竞价量，按返回尺度提供；数量单位尚未定义           |
| `previous_volume`  | number \| null | 昨日成交量，按返回尺度提供；数量单位尚未定义       |
| `explain`          | string \| null | 异动说明原值，例如代码字符串1.0                    |
| `grade`            | string \| null | 评级原值                                           |
| `related_block`    | json \| null   | 关联板块的JSON原值，可为null；非空结构按实际返回值 |

**`data.pagination` 字段**

| 字段       | 类型            | 说明                     |
| ---------- | --------------- | ------------------------ |
| `page`     | integer         | 从1开始的页码            |
| `size`     | integer         | 本页请求大小             |
| `total`    | integer \| null | 结果总数；未提供时为null |
| `has_next` | boolean         | 是否存在后续页           |

## 批量与输入

- 支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。
