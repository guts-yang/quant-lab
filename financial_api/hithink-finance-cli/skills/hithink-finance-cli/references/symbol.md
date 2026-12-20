# 标的识别

标的识别和代码表路由。目标是把自然语言名称、ticker、thscode 或代码表需求变成后续可执行的证券标识。

## 业务选路

| 用户意图                           | 命令或下一步                                        |
| ---------------------------------- | --------------------------------------------------- |
| 用户给出名称/简称/ticker，需要消歧 | `symbol search`                                     |
| 用户要股票或指数代码表/全量目录    | `symbol list --output <file>`，按页保存并核对完整性 |
| 用户要价格、K 线、快照             | 切到 [股票行情](market.md)                          |
| 用户要指数成分或指数行情           | 切到 [指数与板块](index.md)                         |

## 命令入口

- [symbol list](symbol-list.md)：List symbols with bounded pagination
- [symbol search](symbol-search.md)：Resolve a name or code to thscode

## 领域约束

- 本领域负责标的识别；需要价格、涨跌、财报或统计结论时，继续读取主入口指向的相应命令文档。
- 名称搜索可能返回多个候选；用于后续精确查询前必须让用户意图或字段证据完成消歧。
