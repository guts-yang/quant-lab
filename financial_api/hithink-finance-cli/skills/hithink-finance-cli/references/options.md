# 期权

期权公开资料和行情入口。按完整 thscode 和固定行情参数查询。

## 业务选路

| 用户意图   | 命令或下一步                         |
| ---------- | ------------------------------------ |
| 期权品种   | `options varieties`                  |
| 合约详情   | `options contract-detail`            |
| 分时或日 K | `options intraday` / `options daily` |

## 命令入口

- [options contract-detail](options-contract-detail.md)：Query options contract details
- [options contracts](options-contracts.md)：List options contracts
- [options daily](options-daily.md)：Query fixed 1d options prices
- [options intraday](options-intraday.md)：Query current options session intraday prices
- [options session-timeline](options-session-timeline.md)：Query options session timeline
- [options varieties](options-varieties.md)：List public options varieties

## 领域约束

- 分时 session 仅为 pre_market、intraday 或 post_market。
- 日 K 周期固定 1d；start/end 必须成对提供。
- 金融数值与日期允许 null，未知期权枚举保留原始编码。
