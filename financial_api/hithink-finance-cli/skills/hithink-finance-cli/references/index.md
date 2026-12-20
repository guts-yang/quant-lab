# 指数与板块

指数目录、指数成分和指数行情入口。只处理指数对象及其成分关系。

## 业务选路

| 用户意图                      | 命令或下一步                                                     |
| ----------------------------- | ---------------------------------------------------------------- |
| 找概念/行业/地域/特色指数目录 | `index catalog`                                                  |
| 查某个指数成分股              | `index constituents`                                             |
| 查指数实时快照                | `index snapshot`                                                 |
| 查指数历史日线                | `index history-batch`                                            |
| 多只指数历史日线              | `index history-batch --thscodes <codes>`；每批最多 10 个原始代码 |
| 查个股历史/快照               | 切到 [股票行情](market.md)                                       |

## 命令入口

- [index catalog](index-catalog.md)：List THS indices by category
- [index constituents](index-constituents.md)：Query index constituents
- [index history-batch](index-history.md#index-history-batch) / [index history](index-history.md#index-history)：批量优先；单标的命令及差异见同页
- [index snapshot](index-snapshot.md)：Query index price snapshots

## 领域约束

- 指数代码通常是 `000000.SH/SZ/BJ/TI` 形式；不要把 A 股股票 thscode 当指数代码。
- 成分股结果是指数成员关系，不等于用户的投资组合或推荐清单。
