# `hithink-finance futures secondary-main`

## 命令

```bash
hithink-finance futures secondary-main --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

期货主力与指数合约提供主连、主力、次主力和商品指数能力。

- 期货合约使用完整 `thscode`，品种列表每次最多 5 项；金融数值与日期可为 `null`，合法无数据返回空数组。

无业务参数。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1789036800000,
  "item": []
}
```

### 返回字段

字段结构与[期货主力合约](futures-main.md)一致；合法无数据返回空数组。
