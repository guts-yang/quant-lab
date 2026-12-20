# `hithink-finance data validate`

## 特有前提

- 质量检查会先应用普通迁移。严格只读研究须先确认目标文件存在，并用 data migrate 的默认计划确认 versions 为空。

## 命令

```bash
hithink-finance data validate --format json
```

## 参数

- 可用全局 `--db <path>` 指定库。

## 特有错误与验收

- 退出码 0 且外层 ok=true 表示检查执行成功；质量通过还要求 data.ok=true。data.issues 非空时按 code/count 报告问题。
- 空库也可能质量通过；研究前另核对目标窗口、样本和行数。
