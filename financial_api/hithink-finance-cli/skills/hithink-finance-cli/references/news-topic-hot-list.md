# `hithink-finance news topic-hot-list`

## 命令

```bash
hithink-finance news topic-hot-list --format json
```

## 参数

| 参数                       | 必填 | 说明                                                                                                         |
| -------------------------- | ---- | ------------------------------------------------------------------------------------------------------------ |
| `--cursor <value>`         | 否   | opaque next_cursor from previous response                                                                    |
| `--limit <value>`          | 否   | normal rows (1-10); pinned topics are returned in addition；默认: 10                                         |
| `--important-only <value>` | 否   | only important topics; normal rows only, pinned topics still returned；默认: false；上游参数: important_only |
| `--output <path>`          | 否   | write the response or data rows to a file                                                                    |
| `--file-format <format>`   | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json                                  |

## 窗口与分页

- 首屏省略 --cursor；后续原样回传 next_cursor，以 has_more=false 判断结束。--limit 控制普通条目数量，首屏的置顶条目另外返回；--important-only true 筛选重要的普通条目，置顶条目仍返回。

## 结果与字段语义

- 响应为 `{ code, message, request_id, data }`；业务结果通过 code 表达。已处理业务错误返回 HTTP 200，接入限流也可能返回 HTTP 429。
- 带 `_ms` 的时间字段为 Unix 毫秒时间戳；日期为 `yyyy-MM-dd`。其它时间字段详见返回字段说明。
- 可空字段保留 null；长整数内容标识使用字符串，游标原样回传。

查询热门深度专题。首屏不传 `cursor`；后续把上一页响应的 `next_cursor` 原样传回。`has_more` 表示是否还有下一页，为 `false` 时结束。`limit` 默认且最多 10 条，只约束普通条目；置顶条目不计入该名额，因此单页返回条数可能多于 `limit`。后续分页不重复返回置顶条目。`important_only=true` 时，普通条目只保留 `important_flag=1` 的内容，置顶条目仍会返回。`source_created_at`、`source_updated_at` 为日期时间字符串。

### 业务数据示例（CLI data）

```json
{
  "items": [
    {
      "id": "5093",
      "title": "MiniMax M4 发布：2.74万亿参数，显存压力转给SSD",
      "cover": "http://u.thsi.cn/imgsrc/news/92c8f9c3809d5c49e4ca7ada363d7ce4.jpg",
      "url": "https://news.10jqka.com.cn/deep-topic/topic/dt_01M8ZEZ1BCKWZC1E2J1N5SVA1J",
      "type": "DEEP_TOPIC",
      "seo_key": null,
      "propagation_chain": "显存瓶颈->SSD扩容->存储链量升",
      "important_flag": 0,
      "pinned_flag": 1,
      "pin_label": "架构升级！",
      "source_created_at": "2026-12-04 10:43:34",
      "source_updated_at": "2026-12-04 10:45:09"
    },
    {
      "id": "5033",
      "title": "一文看懂新央企：排名第10，专攻特种化学（附央企合并行情回顾）",
      "cover": "http://u.thsi.cn/imgsrc/news/c8f8cb0e558f2eae09b47bf7ee0e6587.jpg",
      "url": "https://news.10jqka.com.cn/deep-topic/topic/dt_01M8WVBYMA0JV2RDD4F4FYKYKZ",
      "type": "DEEP_TOPIC",
      "seo_key": null,
      "propagation_chain": "央企重组->资产注入->估值溢价",
      "important_flag": 1,
      "pinned_flag": 1,
      "pin_label": "一文看懂",
      "source_created_at": "2026-12-03 10:22:37",
      "source_updated_at": "2026-12-03 10:24:37"
    },
    {
      "id": "5115",
      "title": "AI眼镜放量、AI手机升级，核心零件价值占比走高",
      "cover": "http://u.thsi.cn/imgsrc/news/075ad3653e33303f0f23aebf7a3d9847.jpg",
      "url": "https://news.10jqka.com.cn/deep-topic/topic/dt_01M906CECPR3BKH6AATJPG5MFS",
      "type": "DEEP_TOPIC",
      "seo_key": null,
      "propagation_chain": "AI端侧放量->零件价值提升->组装毛利上移",
      "important_flag": 0,
      "pinned_flag": 0,
      "pin_label": "",
      "source_created_at": "2026-12-04 17:32:51",
      "source_updated_at": "2026-12-04 17:34:42"
    }
  ],
  "next_cursor": "p_20261204133941_5102",
  "has_more": true
}
```

### 返回字段

`data` 及其嵌套字段：

| 字段                        | 类型            | 说明                                   |
| --------------------------- | --------------- | -------------------------------------- |
| `items`                     | array           | 专题内容列表。                         |
| `items[].id`                | string          | 专题标识，十进制字符串，保留完整精度。 |
| `items[].title`             | string          | 标题。                                 |
| `items[].cover`             | string 或 null  | 封面地址。                             |
| `items[].url`               | string          | 专题内容最终跳转地址，非空。           |
| `items[].type`              | string 或 null  | 内容类型。                             |
| `items[].seo_key`           | string 或 null  | SEO 标识。                             |
| `items[].propagation_chain` | string 或 null  | 传播链路字段。                         |
| `items[].important_flag`    | integer 或 null | 重要标识。                             |
| `items[].pinned_flag`       | integer 或 null | 置顶标识。                             |
| `items[].pin_label`         | string 或 null  | 置顶标签。                             |
| `items[].source_created_at` | string 或 null  | 来源创建时间。                         |
| `items[].source_updated_at` | string 或 null  | 来源更新时间。                         |
| `next_cursor`               | string 或 null  | 下一页游标。                           |
| `has_more`                  | boolean         | 是否还有下一页。                       |

可根据 `pinned_flag` 和 `pin_label` 展示置顶状态，根据 `important_flag` 展示重要标识。
