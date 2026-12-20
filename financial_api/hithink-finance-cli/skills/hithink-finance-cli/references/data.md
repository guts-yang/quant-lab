# 本地数据与 SQL

本地数据生命周期和 SQL 入口。负责让数据可用、可校验、可导出，而不是解释所有研究结论。

## 业务选路

| 用户意图               | 命令或下一步                            |
| ---------------------- | --------------------------------------- |
| 首次建库或从 dump 导入 | `data init`                             |
| 增量/重新同步本地数据  | `data sync`                             |
| 查看库路径和 schema    | `data status`                           |
| 质量校验               | `data validate`                         |
| 迁移计划或应用         | `data migrate`                          |
| 重建复权等派生数据     | `data repair`                           |
| 清理下载缓存           | `data clean`                            |
| 删除本地库             | `data remove --plan` 先预览             |
| 查看表/视图            | `db describe`                           |
| 只读 SQL 查询          | `db query --sql <sql>`                  |
| 大结果导出             | `db export --sql <sql> --output <file>` |

## 命令入口

- [data clean](data-clean.md)：Local capability data.clean
- [data init](data-init.md)：Local capability data.init
- [data migrate](data-migrate.md)：Local capability data.migrate
- [data remove](data-remove.md)：Local capability data.remove
- [data repair](data-repair.md)：Local capability data.repair
- [data status](data-status.md)：Local capability data.status
- [data sync](data-sync.md)：Local capability data.sync
- [data validate](data-validate.md)：Local capability data.validate
- [db describe](db-describe.md)：Local capability db.describe
- [db export](db-export.md)：Local capability db.export
- [db query](db-query.md)：Local capability db.query

## 领域约束

- SQL 必须只读；写入、DDL、删除或外部副作用不属于 `db query`。
- 删除数据库或清除数据前先用 plan/状态输出让用户确认，真正删除需要显式 `--yes`。
- `data init` / `data sync` 下载阶段可立即取消；数据库导入提交后会先完成复权、元数据和质量一致性收尾，再报告取消。
- 需要限制本地资源时使用 `HITHINK_FINANCE_DUCKDB_THREADS` / `HITHINK_FINANCE_DUCKDB_MEMORY_LIMIT`；`DATA_LOCK_OPEN_FAILED` 应检查状态目录权限和存储。
- 查询结果很多时用 `db export --output <file>`，不要回显全表。
