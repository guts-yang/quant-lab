# `hithink-finance db describe`

## 特有前提

- 查询表和视图清单，并应用普通迁移；严格只读研究使用 db query 查询 information_schema。

## 命令

```bash
hithink-finance db describe --format json
```

## 参数

- 可用全局 `--db <path>` 指定库。

## 特有错误与验收

- 如果库不存在或 schema 不兼容，先处理 `data status|migrate`。
