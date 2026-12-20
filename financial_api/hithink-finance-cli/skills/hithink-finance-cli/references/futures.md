# 期货

期货公开资料和行情入口。按完整 thscode、品种与日期语义选择稳定命令。

## 业务选路

| 用户意图       | 命令或下一步                                                                    |
| -------------- | ------------------------------------------------------------------------------- |
| 期货品种       | `futures varieties`                                                             |
| 合约详情       | `futures contract-detail`                                                       |
| 品种或公司持仓 | `futures variety-positions` / `futures company-variety-positions`               |
| 合约持仓       | `futures contract-positions` / `futures contract-position-history`              |
| 仓单或基差     | `futures warehouse-receipts` / `futures latest-basis` / `futures basis-history` |
| 交易日程       | `futures trading-schedule`                                                      |
| 分时或日 K     | `futures intraday` / `futures daily`                                            |

## 命令入口

- [futures basis-history](futures-basis-history.md)：Query historical futures basis
- [futures commodity-indexes](futures-commodity-indexes.md)：List futures commodity indexes
- [futures company-variety-positions](futures-company-variety-positions.md)：Query daily company positions by futures varieties
- [futures contract-detail](futures-contract-detail.md)：Query futures contract details
- [futures contract-position-history](futures-contract-position-history.md)：Query up to one year of futures contract positions
- [futures contract-positions](futures-contract-positions.md)：Query daily futures contract positions
- [futures contracts](futures-contracts.md)：List futures contracts
- [futures daily](futures-daily.md)：Query fixed 1d futures prices
- [futures intraday](futures-intraday.md)：Query current futures session intraday prices
- [futures latest-basis](futures-latest-basis.md)：Query latest main-continuous futures basis
- [futures main](futures-main.md)：List futures main contracts
- [futures main-continuous](futures-main-continuous.md)：List futures main-continuous contracts
- [futures position-companies](futures-position-companies.md)：List futures position companies
- [futures secondary-main](futures-secondary-main.md)：List futures secondary-main contracts
- [futures session-timeline](futures-session-timeline.md)：Query futures session timeline
- [futures trading-schedule](futures-trading-schedule.md)：Query futures trading schedule
- [futures varieties](futures-varieties.md)：List public futures varieties
- [futures variety-plates](futures-variety-plates.md)：List futures variety plates
- [futures variety-positions](futures-variety-positions.md)：Query daily futures variety positions
- [futures warehouse-receipts](futures-warehouse-receipts.md)：Query historical futures warehouse receipts

## 领域约束

- 使用完整期货 thscode；品种代码必须大写并与合约匹配。
- 历史持仓开始日在调用日前一年内；daily 的 start/end 必须成对提供。
- 金融数值与日期允许 null，合法无数据数组保留为空数组。
