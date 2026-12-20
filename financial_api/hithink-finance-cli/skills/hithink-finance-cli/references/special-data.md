# 特色数据

特色榜单和事件型数据入口。强调窗口约束和榜单口径，不替代普通行情或财报。

## 业务选路

| 用户意图                     | 命令或下一步                                                                                  |
| ---------------------------- | --------------------------------------------------------------------------------------------- |
| 今日异动列表/异动标签        | `special anomaly-list`，仅今日                                                                |
| 最多 50 只股票的今日异动原因 | `special anomaly-stock`，仅今日                                                               |
| 涨停池分页                   | `special limit-up-pool`                                                                       |
| 跌停池分页                   | `special limit-down-pool`                                                                     |
| 炸板池分页                   | `special limit-break-pool`                                                                    |
| 连板天梯                     | `special limit-up-ladder`                                                                     |
| 飙升榜                       | `special skyrocket`                                                                           |
| 当前热股榜                   | `special hot-stock`                                                                           |
| 历史热股榜                   | `special hot-stock-history`                                                                   |
| 单股热度趋势                 | `special hot-stock-trend`                                                                     |
| 龙虎榜/机构/游资             | `special dragon-tiger`                                                                        |
| 市场涨停汇总与连板统计       | `special limit-up-statistics`                                                                 |
| 单股龙虎榜机构金额           | `special dragon-tiger-stock-institution`                                                      |
| 营业部经典战绩与历史记录     | `special dragon-tiger-department-classic-record` 或 `special dragon-tiger-department-history` |
| 严重异动与重点监控           | `special abnormal-monitor`                                                                    |
| 集合竞价机会与可选日期       | `special auction-opportunities` 与 `special auction-opportunity-dates`                        |

## 命令入口

- [special abnormal-monitor](special-abnormal-monitor.md)：Query severe anomaly and monitored stock records
- [special anomaly-list](special-anomaly-list.md)：Query today-only anomaly analysis rows
- [special anomaly-stock](special-anomaly-stock.md)：Query today-only anomalies for up to 50 raw code tokens
- [special auction-opportunities](special-auction-opportunities.md)：Query real-time or historical auction opportunities
- [special auction-opportunity-dates](special-auction-opportunity-dates.md)：Query available auction opportunity dates
- [special dragon-tiger](special-dragon-tiger.md)：Query dragon-tiger board records
- [special dragon-tiger-department-classic-record](special-dragon-tiger-department-classic-record.md)：Query department classic records
- [special dragon-tiger-department-history](special-dragon-tiger-department-history.md)：Query a page of department historical records
- [special dragon-tiger-stock-institution](special-dragon-tiger-stock-institution.md)：Query institution amounts for a single stock
- [special hot-stock](special-hot-stock.md)：Query the current hot-stock ranking
- [special hot-stock-history](special-hot-stock-history.md)：Query a historical hot-stock ranking
- [special hot-stock-trend](special-hot-stock-trend.md)：Query one stock hot-rank trend
- [special limit-break-pool](special-limit-break-pool.md)：Query the limit-break stock pool
- [special limit-down-pool](special-limit-down-pool.md)：Query the limit-down stock pool
- [special limit-up-ladder](special-limit-up-ladder.md)：Query the 30-day limit-up ladder
- [special limit-up-pool](special-limit-up-pool.md)：Query the limit-up stock pool
- [special limit-up-statistics](special-limit-up-statistics.md)：Query limit-up market and board statistics
- [special skyrocket](special-skyrocket.md)：Query the skyrocket ranking

## 领域约束

- today-only 能力不能补历史；用户要历史时说明边界并选择有历史窗口的命令。
- 榜单热度不是投资建议，不要扩写成推荐或确定性原因。
