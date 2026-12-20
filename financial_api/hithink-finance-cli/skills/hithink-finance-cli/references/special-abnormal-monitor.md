# `hithink-finance special abnormal-monitor`

## 命令

```bash
hithink-finance special abnormal-monitor --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--state <value>`        | 否   | state；可选: current, history；默认: current                                |
| `--page <value>`         | 否   | page number starting at 1；默认: 1                                          |
| `--size <value>`         | 否   | page rows (1-30)；默认: 30                                                  |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--page` + `--size` 请求指定页，以 pagination.has_next 判断结束；保留记录顺序和空值。

## 结果与字段语义

时间戳为毫秒级 Unix 时间戳，时区按 `Asia/Shanghai`。

- 金额按表中币种提供，比例为小数；合法 `null` 保留字段键。分页从1开始，实际记录范围以返回值为准。

查询当前或历史异动监控记录。开始和结束日期保留原监控区间，结束日期可为空；类型码 `1`、`2` 对应严重异动，其余为重点监控。

成功响应中的代码与名称可能为null或空字符串，字段键和全部记录保留；分页信息按实际源返回。

### 业务数据示例（CLI data）

示例中的列表已节选，分页与可用范围按实际响应返回。

```json
{
  "item": [
    {
      "thscode": "600825.SH",
      "name": "新华传媒",
      "start_date_ms": 1791734400000,
      "end_date_ms": 1792684800000,
      "monitor_type": 1,
      "monitor_label": "严重异动"
    }
  ],
  "pagination": {
    "page": 1,
    "size": 30,
    "total": 6,
    "has_next": false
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

| 字段            | 类型            | 说明                                                  |
| --------------- | --------------- | ----------------------------------------------------- |
| `thscode`       | string \| null  | 股票标准代码 ；源null或空字符串原样保留，缺失值为null |
| `name`          | string \| null  | 股票名称 ；源null或空字符串原样保留，缺失值为null     |
| `start_date_ms` | integer         | 监控开始日期；单位：毫秒                              |
| `end_date_ms`   | integer \| null | 结束日期；单位：毫秒                                  |
| `monitor_type`  | integer         | 原始业务类型码                                        |
| `monitor_label` | string          | 1/2=严重异动，其它=重点监控                           |

**`data.pagination` 字段**

| 字段       | 类型            | 说明                     |
| ---------- | --------------- | ------------------------ |
| `page`     | integer         | 从1开始的页码            |
| `size`     | integer         | 本页请求大小             |
| `total`    | integer \| null | 结果总数；未提供时为null |
| `has_next` | boolean         | 是否存在后续页           |
