# `hithink-finance futures position-companies`

## 命令

```bash
hithink-finance futures position-companies --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货持仓提供品种、公司和合约维度的日持仓与历史持仓数据。

- 期货合约使用完整 `thscode`，品种代码使用大写形式；
- ISO 日期按 `Asia/Shanghai` 解释，Unix 时间戳为毫秒。金融数值与日期来源缺失时可为 `null`，合法无数据时返回 `[]`。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": [
    {
      "company_id": "1001",
      "company_name": "示例期货"
    }
  ]
}
```

### 返回字段

| 字段        | 类型  | 说明                                                  |
| ----------- | ----- | ----------------------------------------------------- |
| `timestamp` | long  | 数据时间。                                            |
| `item[]`    | array | 公司列表；每项含可空的 `company_id`、`company_name`。 |
