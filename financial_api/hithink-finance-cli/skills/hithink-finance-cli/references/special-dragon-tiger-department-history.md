# `hithink-finance special dragon-tiger-department-history`

## 命令

```bash
hithink-finance special dragon-tiger-department-history --department-id <value> --format json
```

## 参数

| 参数                           | 必填 | 说明                                                                                                  |
| ------------------------------ | ---- | ----------------------------------------------------------------------------------------------------- |
| `--department-id <value>`      | 是   | department record identifier (1-128 characters)；上游参数: department_id                              |
| `--page <value>`               | 否   | page number starting at 1；默认: 1                                                                    |
| `--size <value>`               | 否   | page rows (1-30)；默认: 30                                                                            |
| `--min-net-buy-amount <value>` | 否   | minimum net buy bucket in CNY: 5000000, 30000000, 50000000 or 100000000；上游参数: min_net_buy_amount |
| `--sort-field <value>`         | 否   | sort-field；可选: trade_date, change_ratio, net_buy_amount；默认: trade_date；上游参数: sort_field    |
| `--sort-dir <value>`           | 否   | sort-dir；可选: asc, desc；默认: desc；上游参数: sort_dir                                             |
| `--output <path>`              | 否   | write the response or data rows to a file                                                             |
| `--file-format <format>`       | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                           |

## 窗口与分页

- 使用 `--page` + `--size` 请求指定页，以 pagination.has_next 判断结束；保留记录顺序和空值。

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

成功响应中的代码与名称可能为null或空字符串，字段键和全部记录保留；分页信息按实际源返回。

分页查询营业部上榜股票，支持净买入金额档位和排序；同股不同上榜记录分别保留。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "item": [
    {
      "thscode": "600408.SH",
      "name": "安泰集团",
      "trade_date": "2026-10-12",
      "change_ratio": -0.066138,
      "net_buy_amount": -19330482,
      "rank_type": 0
    }
  ],
  "pagination": {
    "page": 1,
    "size": 30,
    "total": 4048,
    "has_next": true
  }
}
```

### 返回字段

**`data` 元数据**

| 字段         | 类型   | 说明                                      |
| ------------ | ------ | ----------------------------------------- |
| `item`       | array  | 业务记录列表                              |
| `pagination` | object | 分页对象，包含page、size、total和has_next |

**`data.item[]` 字段**

| 字段             | 类型           | 说明                                                  |
| ---------------- | -------------- | ----------------------------------------------------- |
| `thscode`        | string \| null | 股票标准代码 ；源null或空字符串原样保留，缺失值为null |
| `name`           | string \| null | 名称 ；源null或空字符串原样保留，缺失值为null         |
| `trade_date`     | date           | 上榜交易日                                            |
| `change_ratio`   | number \| null | 当日涨跌幅；单位：小数比例                            |
| `net_buy_amount` | number \| null | 净买入；单位：元                                      |
| `rank_type`      | integer        | 保留返回榜单区间码                                    |

**`data.pagination` 字段**

| 字段       | 类型            | 说明                     |
| ---------- | --------------- | ------------------------ |
| `page`     | integer         | 从1开始的页码            |
| `size`     | integer         | 本页请求大小             |
| `total`    | integer \| null | 结果总数；未提供时为null |
| `has_next` | boolean         | 是否存在后续页           |
