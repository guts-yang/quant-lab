# `hithink-finance data init`

## 特有前提

- 本地文件导入必须同时提供 `--kline` 和 `--events`。
- 远端全量初始化包含下载、导入和复权重建；使用可等待全部子进程的前台执行器，超时不少于 15 分钟。下载完成不表示命令已结束或数据库已解锁。
- 仅在退出码 0 且 JSON 信封 `ok=true` 后，才对同一 `--db` 继续状态、行情或 SQL 查询。

## 命令

```bash
hithink-finance data init --kline <kline.parquet> --events <events.parquet> --format json
```

## 参数

- `--kline <path>` 与 `--events <path>` 成对出现；可选 `--symbols <path>`。
- 省略本地文件时从远端 Market Dump 初始化，使用当前全局凭据或本次显式 `--api-key-stdin`。

## 特有错误与验收

- 只给 `--kline` 或只给 `--events` 会失败；两者必须成对。
- 执行器超时或非零退出时，检查锁文件或错误中的存活 PID；PID 仍存活则继续等待，不得在该 DB 上继续执行或删除活锁。用户明确取消时才终止对应进程。
