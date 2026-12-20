# `hithink-finance news notice-list`

## 命令

```bash
hithink-finance news notice-list --thscode <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <value>`      | 是   | single complete thscode, for example 300033.SZ                              |
| `--ctime <value>`        | 否   | opaque paging cursor from next_ctime; first page 0；默认: 0                 |
| `--limit <value>`        | 否   | page rows (1-100)；默认: 20                                                 |
| `--classify <value>`     | 否   | announcement classification; all covers every classification；默认: all     |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 首屏使用 --ctime 0；后续把响应的 next_ctime 作为字符串原样回传，包括科学计数法形式，返回空 items 时结束。把 items[].seq 传给 news notice-detail 查询详情。

## 结果与字段语义

- 响应为 `{ code, message, request_id, data }`；业务结果通过 code 表达。已处理业务错误返回 HTTP 200，接入限流也可能返回 HTTP 429。
- 公告列表查询 A 股个股，`thscode` 使用完整同花顺代码，例如 `300033.SZ`，可通过标的检索取得；未知代码或格式不符返回 `1002`。
- `ctime`、`time` 为字符串游标，使用时保持原值；`date` 为日期字符串。
- 可空字段保留 null；从列表取得 `items[].seq`，再将其原样传给公告详情。

按个股查询公告列表。`ctime` 是分页游标：首屏传字符串 `0`，之后传入上一页响应返回的 `next_ctime`；当 `items` 为空数组时结束。`items[].seq` 可直接用于[公告详情与解读](news-notice-detail.md)。

### 业务数据示例（CLI data）

```json
{
  "items": [
    {
      "seq": "60233885",
      "guid": "4614ce997a1a1ae",
      "title": "同花顺：2026年三季度报告",
      "time": "1.792685248233885E9",
      "date": "2026-10-23",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20261023/60233885.shtml",
      "note_type": "001001001002001"
    },
    {
      "seq": "59886703",
      "guid": "52a4f0b228ca1f1c",
      "title": "同花顺：2026年半年度分红派息实施公告",
      "time": "1.789402004886703E9",
      "date": "2026-09-15",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20260915/59886703.shtml",
      "note_type": "001006003"
    },
    {
      "seq": "59689449",
      "guid": "c493da54ebe5fb8",
      "title": "同花顺：第六届董事会第十三次会议决议公告",
      "time": "1.788797014689449E9",
      "date": "2026-09-08",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20260908/59689449.shtml",
      "note_type": "001011001"
    }
  ],
  "total": 1041,
  "is_classify": true,
  "types": [
    {
      "name": "全部公告",
      "value": "all",
      "stat": "qbgg"
    },
    {
      "name": "业绩公告",
      "value": "eq-f1001",
      "stat": "yjgg"
    },
    {
      "name": "重大事项",
      "value": "eq-f1002",
      "stat": "zdsx"
    },
    {
      "name": "其他公告",
      "value": "nin-f1001-f1002",
      "stat": "qtgg"
    }
  ],
  "next_ctime": "1.788797014689449E9"
}
```

### 返回字段

`data` 元数据与列表条目：

| 字段          | 类型           | 说明                                                  |
| ------------- | -------------- | ----------------------------------------------------- |
| `items`       | array          | 公告列表；可能为空。                                  |
| `total`       | integer        | 数量参考值，可随游标变化；分页结束以空 `items` 为准。 |
| `is_classify` | boolean        | 是否存在公告分类。                                    |
| `types`       | array          | 公告分类列表；无分类时为空数组。                      |
| `next_ctime`  | string 或 null | 下一页游标，取本页末条 `time`；本页为空时不回填。     |

`data.items[]` 字段：

| 字段        | 类型           | 说明                                     |
| ----------- | -------------- | ---------------------------------------- |
| `seq`       | string         | 公告序号，原样传给公告详情。             |
| `guid`      | string 或 null | 公告 GUID。                              |
| `title`     | string         | 公告标题。                               |
| `time`      | string         | 分页时间游标，可用于回填下一页 `ctime`。 |
| `date`      | string 或 null | 发布日期。                               |
| `pc_url`    | string         | 公告详情最终跳转地址，非空。             |
| `type`      | string 或 null | 公告分类。                               |
| `note_type` | string 或 null | 公告类型。                               |

`data.types[]` 字段：

| 字段    | 类型   | 说明           |
| ------- | ------ | -------------- |
| `name`  | string | 分类名称。     |
| `value` | string | 分类取值。     |
| `stat`  | string | 分类英文简称。 |

### 分页与详情联合使用

1. 首屏请求取得 `data.items` 和 `data.next_ctime`。游标始终保留为字符串，不进行数值转换。
2. 将本次响应中的 `next_ctime` 原样回填到下一页的 `ctime`；下面的值取自上方真实响应。

该游标对应的真实下一页响应：

```json
{
  "items": [
    {
      "seq": "59689469",
      "guid": "306a88cb585b2582",
      "title": "同花顺：2026年第二次临时股东会决议公告",
      "time": "1.788797011689469E9",
      "date": "2026-09-08",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20260908/59689469.shtml",
      "note_type": "001011003001"
    },
    {
      "seq": "59689465",
      "guid": "1d397ef5d222dc62",
      "title": "同花顺：关于调整第六届董事会专门委员会委员的公告",
      "time": "1.788796958689465E9",
      "date": "2026-09-08",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20260908/59689465.shtml",
      "note_type": "001031001"
    },
    {
      "seq": "59689475",
      "guid": "d3cc4f7e38bcfc5b",
      "title": "同花顺：同花顺2026年第二次临时股东会法律意见书",
      "time": "1.788796852689475E9",
      "date": "2026-09-08",
      "type": null,
      "pc_url": "http://news.10jqka.com.cn/field/sn/20260908/59689475.shtml",
      "note_type": "001011022001,001014003"
    }
  ],
  "total": 1038,
  "is_classify": true,
  "types": [
    {
      "name": "全部公告",
      "value": "all",
      "stat": "qbgg"
    },
    {
      "name": "业绩公告",
      "value": "eq-f1001",
      "stat": "yjgg"
    },
    {
      "name": "重大事项",
      "value": "eq-f1002",
      "stat": "zdsx"
    },
    {
      "name": "其他公告",
      "value": "nin-f1001-f1002",
      "stat": "qtgg"
    }
  ],
  "next_ctime": "1.788796852689475E9"
}
```

3. 从列表中选取 `items[].seq` 查询[公告详情与解读](news-notice-detail.md)。例如，上方首条公告的 `seq` 为 `60233885`，详情页使用相同值，并核对返回的 `seq`、`title` 与列表一致。

继续翻页时，每次都使用刚收到的 `next_ctime`；返回空 `items` 时结束。`total` 是数量参考值，可能随游标变化，不用于推算固定总页数。
