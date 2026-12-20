# 资讯与公告

资讯查询入口。保留正文 HTML、链接、字符串标识、空值与原有顺序。

## 业务选路

| 用户意图             | 命令或下一步                                                                                          |
| -------------------- | ----------------------------------------------------------------------------------------------------- |
| 已知资讯标识的正文   | `news article-detail --client-type WEB --encoded-seq <id>`，`<id>` 取 `encoded_url` 末段去掉 `.shtml` |
| 栏目快讯             | `news flash-list --tag-id 21103 --seq 0`                                                              |
| 刷新快讯             | `news flash-refresh --tag-id 21103 --seq <seq> --create-time-ms <ms>`，取同一条最新已知记录           |
| 个股公告列表         | `news notice-list --thscode 300033.SZ --ctime 0`                                                      |
| 公告详情与结构化解读 | `news notice-detail --seq <seq-from-notice-list>`                                                     |
| 热门深度专题         | `news topic-hot-list`                                                                                 |
| 日期范围异动解读     | `news anomaly-analysis --begin-date <date> --end-date <date>`                                         |
| 个股分时新闻         | `news stock-timeline-list --thscode 300033.SZ --offset first`                                         |

## 命令入口

- [news anomaly-analysis](news-anomaly-analysis.md)：Query anomaly interpretations over a date range
- [news article-detail](news-article-detail.md)：Query news article detail
- [news flash-list](news-flash-list.md)：Query a page of news flashes
- [news flash-refresh](news-flash-refresh.md)：Refresh news flashes from a supplied cursor
- [news notice-detail](news-notice-detail.md)：Query announcement detail and interpretation
- [news notice-list](news-notice-list.md)：Query a page of stock announcements
- [news stock-timeline-list](news-stock-timeline-list.md)：Query stock timeline news
- [news topic-hot-list](news-topic-hot-list.md)：Query hot news topics

## 领域约束

- 资讯详情的 `encoded_seq` 取快讯 `encoded_url` 的末段，去掉 `.shtml` 后传入。
- 快讯翻历史使用上一页末条 seq，空 items 时结束；seq 使用字符串。
- 公告详情使用公告列表的 items[].seq；公告原文通过列表中的 pc_url 打开。
