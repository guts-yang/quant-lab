# 财务报表

A 股财务报表和指标入口。把报告期、时间窗口和 limit 约束转成稳定命令。

## 业务选路

| 用户意图                | 命令或下一步                                                                                  |
| ----------------------- | --------------------------------------------------------------------------------------------- |
| 利润表/收入成本利润项目 | `financials income-batch`                                                                     |
| 资产负债结构            | `financials balance-sheet-batch`                                                              |
| 现金流量项目            | `financials cash-flow-batch`                                                                  |
| 多只股票的三大财务报表  | `financials income-batch`、`balance-sheet-batch` 或 `cash-flow-batch`；每批最多 10 个原始代码 |
| 单个报告期的财务指标    | `financials indicators`                                                                       |
| 用户问价格或涨跌        | 切到 [股票行情](market.md)                                                                    |

## 命令入口

- [financials balance-sheet-batch](financials-balance-sheet.md#financials-balance-sheet-batch) / [financials balance-sheet](financials-balance-sheet.md#financials-balance-sheet)：批量优先；单标的命令及差异见同页
- [financials cash-flow-batch](financials-cash-flow.md#financials-cash-flow-batch) / [financials cash-flow](financials-cash-flow.md#financials-cash-flow)：批量优先；单标的命令及差异见同页
- [financials income-batch](financials-income.md#financials-income-batch) / [financials income](financials-income.md#financials-income)：批量优先；单标的命令及差异见同页
- [financials indicators](financials-indicators.md)：Query financial indicators for a report

## 领域约束

- 财务报表窗口最多 10 年；超过时拆分不重叠窗口并合并去重。
- `--limit` 与 `--start-ms/--end-ms` 互斥；不要同时传。
