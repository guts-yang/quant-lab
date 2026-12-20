# 股票行情

普通行情和本地行情派生能力。优先使用本地库覆盖的历史/面板能力，必要时走远端同花顺金融数据服务。

## 业务选路

| 用户意图                                   | 命令或下一步                                                                                |
| ------------------------------------------ | ------------------------------------------------------------------------------------------- |
| 单票历史日线/K 线                          | `market history-batch`；`--adjust none --source auto` 在日历与行情均覆盖时走本地            |
| 多只 A 股历史 K 线                         | `market history-batch --thscodes <codes>`；不复权日线可补查本地缺口，每批最多 10 个原始代码 |
| 实时或分页行情快照                         | `market snapshot`                                                                           |
| 集合竞价实时/终态快照                      | `market auction-snapshot`                                                                   |
| 集合竞价短期基准                           | `market auction-benchmark`                                                                  |
| 交易日历                                   | `market calendar`                                                                           |
| 复权因子                                   | `market adjustment-factors`                                                                 |
| 公司行动/除权除息事件                      | `market corporate-actions`                                                                  |
| 全市场区间面板/批量研究输入                | `market panel --output <file>`                                                              |
| 涨跌停池、炸板池、连板、热股、龙虎榜、异动 | 切到 [特色数据](special-data.md)                                                            |

## 命令入口

- [market adjustment-factors](market-adjustment-factors.md)：Local capability market.adjustment-factors
- [market auction-benchmark](market-auction-benchmark.md)：Query the short-term auction benchmark; omit date for the Asia/Shanghai current date and read resolved date/date_ms from data
- [market auction-snapshot](market-auction-snapshot.md)：Query auction snapshots whose timestamp is the response assembly timestamp
- [market calendar](market-calendar.md)：Query the one-year A-share trading calendar
- [market corporate-actions](market-corporate-actions.md)：Query adjustment events
- [market history-batch](market-history.md#market-history-batch) / [market history](market-history.md#market-history)：批量优先；单标的命令及差异见同页
- [market panel](market-panel.md)：Local capability market.panel
- [market snapshot](market-snapshot.md)：Query A-share price snapshots

## 领域约束

- 不提供投资建议、买卖判断或收益承诺；只返回数据或中立统计。
- 全市场、长区间、多标的结果必须落盘，只汇报路径、行数和关键元信息。
