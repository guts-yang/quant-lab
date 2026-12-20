# `hithink-finance data remove`

## 特有前提

- 高风险操作；先运行 `--plan` 报告路径和大小。

## 命令

```bash
hithink-finance data remove --plan --format json
```

## 参数

- 真正删除需要全局 `--yes`；可用全局 `--db <path>` 指定目标。

## 特有错误与验收

- 没有用户明确确认时不要追加 `--yes`。
