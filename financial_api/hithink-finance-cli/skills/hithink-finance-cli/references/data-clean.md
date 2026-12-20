# `hithink-finance data clean`

## 特有前提

- 只清理 CLI 管理的下载缓存，不删除数据库。

## 命令

```bash
hithink-finance data clean --format json
```

## 参数

- 当前实现清理 cache；仍使用 `--format json` 读取结果。

## 特有错误与验收

- 不要把 cache 清理当作数据库删除。
