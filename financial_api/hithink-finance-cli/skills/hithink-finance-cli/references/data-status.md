# `hithink-finance data status`

## 特有前提

- 查看库路径和 schema 版本；该命令可创建缺失数据库，严格只读任务须先用文件系统确认目标存在。

## 命令

```bash
hithink-finance data status --format json
```

## 参数

- 可用全局 `--db <path>` 指定库。

## 特有错误与验收

- schema 过新时升级 CLI；schema 过旧时看 `data migrate`。
