# `hithink-finance news notice-detail`

## 命令

```bash
hithink-finance news notice-detail --seq <value> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--seq <value>`          | 是   | announcement seq taken from notice-list items[].seq                         |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 结果与字段语义

- 响应为 `{ code, message, request_id, data }`；业务结果通过 code 表达。已处理业务错误返回 HTTP 200，接入限流也可能返回 HTTP 429。
- 公告列表查询 A 股个股，`thscode` 使用完整同花顺代码，例如 `300033.SZ`，可通过标的检索取得；未知代码或格式不符返回 `1002`。
- `ctime`、`time` 为字符串游标，使用时保持原值；`date` 为日期字符串。
- 可空字段保留 null；从列表取得 `items[].seq`，再将其原样传给公告详情。

返回公告基本信息及结构化解读。`report_period`、`summary`、`monthly_report_interpretation` 可能为 null。阅读全文时，请打开列表记录中 `pc_url` 指向的公告页。

从[个股公告列表](news-notice-list.md)返回的 `items[].seq` 取得公告序号，并原样传入。公告不存在或不可对外提供时返回 `3001`。

### 业务数据示例（CLI data）

以下响应的 `seq` 和 `title` 对应列表页示例中的首条记录。

```json
{
  "seq": "60233885",
  "guid": "4614ce997a1a1ae",
  "title": "同花顺：2026年三季度报告",
  "report_period": "2026Q3",
  "summary": {
    "notice_type": "FINANCIAL_REPORT",
    "items": [
      {
        "title": "业务规模扩张",
        "content": "报告期内公司紧抓市场机遇，业务规模持续扩大，增值电信业务及广告与互联网推广业务等收入增加，推动营业收入增长。"
      },
      {
        "title": "产品能力升级",
        "content": "公司以人工智能为驱动，持续推进产品创新与服务模式升级，深化金融数据挖掘及大模型应用，提升产品竞争力和用户体验，进而带动收入与利润提升。"
      },
      {
        "title": "经营效率增强",
        "content": "经营活动现金流量净额大幅增加，体现公司经营韧性和现金流管理能力较强，支撑利润实现稳健提升；同时所得税费用随利润总额增加而上升，但整体仍推动净利润增长。"
      }
    ]
  },
  "monthly_report_interpretation": null
}
```

### 返回字段

`data` 及其嵌套字段：

| 字段                                                             | 类型           | 说明                           |
| ---------------------------------------------------------------- | -------------- | ------------------------------ |
| `seq`                                                            | string         | 公告序号，与请求中的取值一致。 |
| `guid`                                                           | string 或 null | 公告 GUID。                    |
| `title`                                                          | string         | 公告标题。                     |
| `report_period`                                                  | string 或 null | 报告期，仅财报类公告有值。     |
| `summary`                                                        | object 或 null | 公告解读。                     |
| `summary.notice_type`                                            | string         | 公告类型。                     |
| `summary.items`                                                  | array          | 解读项列表。                   |
| `summary.items[].title`                                          | string         | 解读项标题。                   |
| `summary.items[].content`                                        | string         | 解读项内容。                   |
| `monthly_report_interpretation`                                  | object 或 null | 月度公告解读。                 |
| `monthly_report_interpretation.notice_type`                      | string         | 公告类型。                     |
| `monthly_report_interpretation.has_findings`                     | boolean        | 是否有解读发现。               |
| `monthly_report_interpretation.findings`                         | array          | 解读发现列表。                 |
| `monthly_report_interpretation.findings[].title`                 | string         | 发现标题。                     |
| `monthly_report_interpretation.findings[].blocks`                | array          | 发现内容块。                   |
| `monthly_report_interpretation.findings[].blocks[].sub_title`    | string         | 内容块小标题。                 |
| `monthly_report_interpretation.findings[].blocks[].content_html` | string         | 内容块 HTML。                  |
| `monthly_report_interpretation.summary_html`                     | string         | 月度解读摘要 HTML。            |
