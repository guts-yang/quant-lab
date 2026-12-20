# `hithink-finance news flash-list`

## 命令

```bash
hithink-finance news flash-list --tag-id <value> --seq <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--tag-id <value>`       | 是   | flash channel identifier；上游参数: tag_id                                  |
| `--seq <value>`          | 是   | decimal string cursor; first page 0                                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- 响应为 `{ code, message, request_id, data }`；业务结果通过 code 表达。已处理业务错误返回 HTTP 200，接入限流也可能返回 HTTP 429。
- 带 `_ms` 的时间字段为 Unix 毫秒时间戳；日期为 `yyyy-MM-dd`。其它时间字段详见返回字段说明。
- 可空字段保留 null；长整数内容标识使用字符串，游标原样回传。
- 未在下方声明为参数的查询参数一律返回 `1002`；必填参数为空白返回 `1001`。

拉取指定栏目的最新快讯，并沿历史逐页向前。首屏 `seq` 传字符串 `0`；翻历史时传入上一页最后一条的 `items[].seq`。当 `items` 为空数组时表示没有更多历史数据。快讯 `id`、`seq` 为十进制字符串（精确保留 64 位整数各位），`tags.id` 为整数。

### 业务数据示例（CLI data）

```json
{
  "items": [
    {
      "id": "5833519",
      "seq": "682579071",
      "title": "乌克兰国家石油天然气公司：俄罗斯袭击了三个地区的天然气和石油设施",
      "encoded_url": "https://news.10jqka.com.cn/20261205/ec85927569519375fa0.shtml",
      "summary": "乌克兰国家石油天然气公司称，俄罗斯袭击了三个地区的天然气和石油设施。",
      "tags": [
        {
          "id": 21107,
          "name": "美股"
        },
        {
          "id": 21105,
          "name": "港股"
        },
        {
          "id": 21103,
          "name": "A股"
        }
      ],
      "type": 0,
      "create_time_ms": 1796471231000,
      "update_time_ms": 1796471355000,
      "pic_url": null
    },
    {
      "id": "5833503",
      "seq": "682579051",
      "title": "今日已有71个沉寂16至17年的比特币地址被激活 合计3550枚BTC",
      "encoded_url": "https://news.10jqka.com.cn/20261205/0719498072789973765.shtml",
      "summary": "据Whale Alert监测，北京时间12月5日0时至18:17，共有71个沉寂约16至17年的地址被激活，每个地址内含50枚BTC，合计3550枚BTC，按目前比特币44896.8美元计算，合计约1.59亿美元。",
      "tags": [
        {
          "id": 21107,
          "name": "美股"
        },
        {
          "id": 21105,
          "name": "港股"
        },
        {
          "id": 21103,
          "name": "A股"
        }
      ],
      "type": 0,
      "create_time_ms": 1796470612000,
      "update_time_ms": 1796470643000,
      "pic_url": null
    }
  ]
}
```

### 返回字段

`data` 及其嵌套字段：

| 字段                     | 类型           | 说明                                                                           |
| ------------------------ | -------------- | ------------------------------------------------------------------------------ |
| `items`                  | array          | 快讯列表；为空数组表示没有更多历史数据。                                       |
| `items[].id`             | string         | 快讯标识，十进制字符串，保留完整精度。                                         |
| `items[].seq`            | string         | 快讯序号，十进制字符串；翻历史时原样回传。                                     |
| `items[].title`          | string         | 快讯标题。                                                                     |
| `items[].encoded_url`    | string         | 密文文章详情跳转地址，非空；其文件名去掉 `.shtml` 即资讯详情的 `encoded_seq`。 |
| `items[].summary`        | string 或 null | 快讯摘要。                                                                     |
| `items[].tags`           | array          | 快讯栏目标签。                                                                 |
| `items[].tags[].id`      | integer        | 栏目标签 ID。                                                                  |
| `items[].tags[].name`    | string         | 栏目名称。                                                                     |
| `items[].type`           | integer        | 快讯类型。                                                                     |
| `items[].create_time_ms` | integer        | 创建时间，Unix 毫秒时间戳。                                                    |
| `items[].update_time_ms` | integer        | 更新时间，Unix 毫秒时间戳。                                                    |
| `items[].pic_url`        | string 或 null | 封面地址，无配图时可能为空。                                                   |
