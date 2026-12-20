# 新股

新股资料与发行阶段查询入口。区分沪深、北交所和港股；港股发行标识来自日历。

## 业务选路

| 用户意图                       | 命令或下一步                                                                                |
| ------------------------------ | ------------------------------------------------------------------------------------------- |
| A 股发行、可申购或待上市新股   | `ipo a-share-calendar --market sh_sz\|bj --status upcoming\|subscribable\|awaiting_listing` |
| 港股递表记录                   | `ipo hk-applications`                                                                       |
| 港股认购或待上市日历           | `ipo hk-calendar`                                                                           |
| 港股发行价格、每手股数和入场费 | `ipo hk-issue-detail --issue-code <id>`                                                     |

## 命令入口

- [ipo a-share-calendar](ipo-a-share-calendar.md)：Query A-share IPO dates and subscription status
- [ipo hk-applications](ipo-hk-applications.md)：Query a page of Hong Kong IPO applications
- [ipo hk-calendar](ipo-hk-calendar.md)：Query Hong Kong IPO subscription and listing dates
- [ipo hk-issue-detail](ipo-hk-issue-detail.md)：Query Hong Kong IPO issue price range and lot size

## 领域约束

- 发行资料不提供申购、交易或投资建议。
- 发行记录标识与正式证券代码分别使用，不补造 thscode。
