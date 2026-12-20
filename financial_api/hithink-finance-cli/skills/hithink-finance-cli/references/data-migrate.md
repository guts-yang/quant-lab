# `hithink-finance data migrate`

## 特有前提

- 默认只输出迁移计划；应用迁移前让用户确认。

## 命令

```bash
hithink-finance data migrate --format json
```

## 参数

- `--apply` 应用迁移；重型迁移需要 `--allow-heavy`。

## 特有错误与验收

- 看到重型迁移提示时不要自动加 `--allow-heavy`。
