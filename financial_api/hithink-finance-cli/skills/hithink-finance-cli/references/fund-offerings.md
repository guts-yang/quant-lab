# `hithink-finance fund offerings`

## 命令

```bash
hithink-finance fund offerings --subscribe <status> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--subscribe <status>`   | 是   | offering status；可选: active, upcoming                                     |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

日期时间字段统一使用文档标注的格式，毫秒时间戳按 `Asia/Shanghai` 解释。

- `subscribe` 只接受 `active`（当前募集）或 `upcoming`（即将募集）。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "item": [
    {
      "thscode": "025480.OF",
      "ticker": "025480",
      "subscription_start_ms": 1786579200000,
      "subscription_end_ms": 1787184000000
    }
  ]
}
```

### 返回字段

`data.timestamp` 为接口响应时间戳；`data.item[]` 字段：

| 字段                    | 类型   | 说明                             |
| ----------------------- | ------ | -------------------------------- |
| `thscode`               | string | 完整基金 thscode。               |
| `ticker`                | string | 纯基金代码。                     |
| `subscription_start_ms` | long   | 募集开始时间，毫秒 Unix 时间戳。 |
| `subscription_end_ms`   | long   | 募集结束时间，毫秒 Unix 时间戳。 |
