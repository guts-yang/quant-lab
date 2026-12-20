# `hithink-finance db export`

## 特有前提

- 用于大结果或下游 pandas/notebook 消费。

## 命令

```bash
hithink-finance db export --sql "<readonly sql>" --output <result.parquet> --file-format parquet --format json
```

## 参数

- 必填 `--sql <sql>` 和 `--output <path>`；`--file-format ndjson|csv|parquet`。

## 特有错误与验收

- 导出后只汇报路径、格式、行数，不回显文件内容。
