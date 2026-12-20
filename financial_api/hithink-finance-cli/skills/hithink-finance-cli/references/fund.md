# 基金

基金资料、机构与经理、财务、业绩、披露和场内行情入口。根据基金类型、标识来源与市场形态选择稳定命令。

## 业务选路

| 用户意图                             | 命令或下一步                                                                         |
| ------------------------------------ | ------------------------------------------------------------------------------------ |
| 基金档案                             | `fund profile`                                                                       |
| 基金持仓                             | `fund holdings`                                                                      |
| 基金净值                             | `fund nav`                                                                           |
| 最新单位净值与复权净值（最多 20 只） | `fund nav-snapshot --thscodes <codes>`                                               |
| 基金区间收益与回撤（单只或批量）     | `fund returns`、`fund drawdowns`                                                     |
| 基金持有人结构                       | `fund holders`                                                                       |
| 基金在线回测                         | 先用 `fund backtest-indicators` 获取指标规则，再调用 `fund backtest-result`          |
| 基金画线/表格指标                    | `fund indicators-line` / `fund indicators-table`                                     |
| QDII 额度汇总/列表                   | `fund quota-summary` / `fund quota-list`                                             |
| 基金公司详情                         | `fund company-detail`                                                                |
| 基金经理资料/经历/业绩/风格          | `fund manager-detail/manager-experience/manager-performance/manager-style`           |
| 基金财务指标/利润表/资产负债表       | `fund financial-indicators/income-statements/balance-sheets`                         |
| 基金诊断                             | `fund diagnostics`                                                                   |
| 基金资讯                             | `fund news`                                                                          |
| 在售或待售基金                       | `fund offerings`                                                                     |
| 历史股票/债券持仓                    | 先用对应 `report-dates`，再调用 `stock-history` 或 `bond-history`                    |
| ETF/LOF 快照                         | `fund snapshot`                                                                      |
| ETF 历史日线                         | `fund history-batch`                                                                 |
| 多只场内基金行情                     | `fund snapshot --thscode <CSV>` 最多 100 个原始代码；`fund history-batch` 最多 10 个 |
| 基金代码或名称搜索                   | 切到 [标的识别](symbol.md)                                                           |

## 命令入口

- [fund asset-allocation](fund-asset-allocation.md)：Query fund asset allocation
- [fund backtest-indicators](fund-backtest-indicators.md)：List indicators supported by the fund backtest service
- [fund backtest-result](fund-backtest-result.md)：Run a stateless online fund backtest
- [fund balance-sheets](fund-balance-sheets.md)：Query fund balance sheets
- [fund bond-history](fund-bond-history.md)：Query historical fund bond holdings; rank is populated only for the top 10
- [fund bond-report-dates](fund-bond-report-dates.md)：Query fund bond holding report dates
- [fund company-detail](fund-company-detail.md)：Query fund company detail
- [fund diagnostics](fund-diagnostics.md)：Query fund diagnostics
- [fund dividends](fund-dividends.md)：Query fund dividend records
- [fund drawdowns](fund-drawdowns.md)：Query fund drawdown periods
- [fund financial-indicators](fund-financial-indicators.md)：Query fund financial indicators
- [fund history-batch](fund-history.md#fund-history-batch) / [fund history](fund-history.md#fund-history)：批量优先；单标的命令及差异见同页
- [fund holders](fund-holders.md)：Query fund holder structure by disclosure scope
- [fund holdings](fund-holdings.md)：Query fund portfolio holdings
- [fund income-statements](fund-income-statements.md)：Query fund income statements
- [fund indicators-history](fund-indicators-history.md)：Query historical fund performance indicators with data timestamp/item only and no top-level thscode/interval
- [fund indicators-line](fund-indicators-line.md)：Query line-oriented fund indicators
- [fund indicators-table](fund-indicators-table.md)：Query table-oriented fund indicators
- [fund industry-allocation](fund-industry-allocation.md)：Query fund industry allocation
- [fund manager-detail](fund-manager-detail.md)：Query fund manager detail
- [fund manager-experience](fund-manager-experience.md)：Query fund manager experience
- [fund manager-performance](fund-manager-performance.md)：Query fund manager performance
- [fund manager-style](fund-manager-style.md)：Query fund manager investment style
- [fund nav](fund-nav.md)：Query fund net asset value series
- [fund nav-snapshot](fund-nav-snapshot.md)：Query latest unit and adjusted fund NAV
- [fund news](fund-news.md)：Query cursor-paginated public fund article metadata with has_more and no total
- [fund offerings](fund-offerings.md)：Query active or upcoming fund offerings
- [fund profile](fund-profile.md)：Query fund profile detail
- [fund quota-list](fund-quota-list.md)：Query QDII fund quotas by category
- [fund quota-summary](fund-quota-summary.md)：Query QDII quota summaries by category
- [fund returns](fund-returns.md)：Query fund interval returns
- [fund snapshot](fund-snapshot.md)：Query exchange-traded fund market snapshot
- [fund stock-history](fund-stock-history.md)：Query historical fund stock holdings; rank is populated only for the top 10
- [fund stock-report-dates](fund-stock-report-dates.md)：Query fund stock holding report dates
- [fund top-holders](fund-top-holders.md)：Query top fund holders

## 领域约束

- 基金详情按单个 `thscode` 定位；场内快照使用原 `--thscode` 接收最多 100 个原始代码的 CSV，并返回平铺报价。
- 复杂对象和数组参数使用 JSON 字符串；绝对时间使用 Unix 毫秒，动态字段与局部空值保持原义。
- `fund snapshot` 只支持 ETF/LOF；`fund history` 只支持 ETF、固定 `1d` 且窗口最多 5 年。
- 基金数据不是投资建议，不要据此扩写买卖或收益承诺。
