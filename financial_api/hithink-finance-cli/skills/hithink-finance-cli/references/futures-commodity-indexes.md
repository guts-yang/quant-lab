# `hithink-finance futures commodity-indexes`

## 命令

```bash
hithink-finance futures commodity-indexes --format json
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
  "item": [
    {
      "thscode": "CUFI.WI",
      "ticker": "CUFI",
      "name": "沪铜指数",
      "list_date": "2010-01-01",
      "end_date": null
    }
  ]
}
```

### 返回字段

| 字段              | 类型           | 说明                                                                                  |
| ----------------- | -------------- | ------------------------------------------------------------------------------------- |
| `timestamp`       | long           | 数据时间。                                                                            |
| `item[]`          | array          | 商品指数合约列表；每项含可空的 `thscode`、`ticker`、`name`、`list_date`、`end_date`。 |
| `item[].end_date` | string \| null | 合约上市结束日期。                                                                    |
