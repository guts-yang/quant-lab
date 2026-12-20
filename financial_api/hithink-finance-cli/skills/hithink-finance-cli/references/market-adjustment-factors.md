# `hithink-finance market adjustment-factors`

## 特有前提

- 查询本地日级复权因子；需要本地库。

## 命令

```bash
hithink-finance market adjustment-factors --thscode <code> --start <YYYY-MM-DD> --end <YYYY-MM-DD> --format json
```

## 参数

- 必填 `--thscode <code>`；可选 `--start` / `--end`。

## 特有错误与验收

- 日期必须是 `YYYY-MM-DD`；没有本地库先走 `data init|sync`。
