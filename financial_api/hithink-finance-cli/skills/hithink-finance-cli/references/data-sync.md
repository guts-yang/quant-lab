# `hithink-finance data sync`

## 特有前提

- 命令会持有数据锁，避免并发写库。
- 同步会尝试保存独立交易日历供本地日线校验。日历服务暂不可用时保留上次有效覆盖。

## 命令

```bash
hithink-finance data sync --format json
```

## 参数

- 使用全局 `--db` 指定库路径；默认路径来自平台数据目录。
