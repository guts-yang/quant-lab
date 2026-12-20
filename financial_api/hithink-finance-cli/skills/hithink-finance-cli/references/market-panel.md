# `hithink-finance market panel`

## 特有前提

- 需要本地库覆盖请求窗口；适合作为研究样本输入。

## 命令

```bash
hithink-finance market panel --start <YYYY-MM-DD> --end <YYYY-MM-DD> --output <panel.parquet> --file-format parquet --format json
```

## 参数

- 必填 `--start YYYY-MM-DD --end YYYY-MM-DD --output <path>`；默认 parquet。

## 特有错误与验收

- 日期必须是 `YYYY-MM-DD`；大面板永远落盘。
