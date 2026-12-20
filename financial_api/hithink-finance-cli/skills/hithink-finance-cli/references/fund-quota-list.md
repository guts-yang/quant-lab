# `hithink-finance fund quota-list`

## 特有前提

- tab 为类别字符串数组；示例类别来自现有契约，其他类别须有已知取值依据。

## 命令

```bash
hithink-finance fund quota-list --tab '["nazhi100"]' --buy true --output fund-quota.json --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--tab <json>`           | 是   | category name JSON array                                                    |
| `--buy <boolean>`        | 否   | optional true/false purchasable filter                                      |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- `tab` 以 URL 编码的 JSON 数组字符串传递；分类值由上游判定，未知分类按正常空结果返回。
- 本页接口不使用时间查询参数；返回字段 `year` 是上游提供的近一年收益率字符串，不作单位换算。
- 基金列表使用含市场后缀的完整 `thscode`；额度 `quota` 为 `null` 时表示无限额；`classify` 为共享基金额度类别列表，可为空。
- 分类、子分类和基金列表中的合法 `null` 占位保持原义。
- 示例参数已通过真实上游调用验证；额度和收益数据会随上游更新。

### 业务数据示例（CLI data）

```json
[
  {
    "name": "remen",
    "sub_tab": [
      {
        "name": "all",
        "fund_list": [
          {
            "thscode": "539001.OF",
            "fund_name": "建信纳斯达克100指数(QDII)A人民币",
            "quota": "10.00",
            "year": "16.21",
            "classify": ["A", "C", "I"]
          }
        ]
      }
    ]
  }
]
```

### 返回字段

`data[]` 字段：

| 字段      | 类型   | 说明         |
| --------- | ------ | ------------ |
| `name`    | string | 分类名称。   |
| `sub_tab` | array  | 子分类列表。 |

`data[].sub_tab[]` 字段：

| 字段        | 类型   | 说明                     |
| ----------- | ------ | ------------------------ |
| `name`      | string | 子分类名称。             |
| `fund_list` | array  | 当前子分类下的基金列表。 |

`data[].sub_tab[].fund_list[]` 字段：

| 字段        | 类型             | 说明                          |
| ----------- | ---------------- | ----------------------------- |
| `thscode`   | string           | 含市场后缀的完整基金代码。    |
| `fund_name` | string           | 基金名称。                    |
| `quota`     | string \| null   | 基金额度；`null` 表示无限额。 |
| `year`      | string \| null   | 近一年收益率。                |
| `classify`  | string[] \| null | 共享基金额度类别列表。        |
