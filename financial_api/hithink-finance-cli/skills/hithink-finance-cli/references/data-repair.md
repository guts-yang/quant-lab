# `hithink-finance data repair`

## 特有前提

- 用于重建派生复权因子等本地派生数据。

## 命令

```bash
hithink-finance data repair --format json
```

## 参数

- 可用全局 `--db <path>` 指定库。

## 特有错误与验收

- 修复前后建议跑 `data validate` 复核。
