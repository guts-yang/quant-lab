# ptrade

放到山西证券 PTrade 客户端里的 ETF 动量轮动策略。研究进程不下单。终端手册在 `docs/ptrade/`。

| 文件 | 作用 |
| --- | --- |
| `__init__.py` | 把本目录标成 Python 包，方便测试导入里面的纯函数。 |
| `etf_momentum_rotation.py` | 创业板 ETF / 纳指 ETF / 上证指数动量轮动策略。复制到 PTrade 后频率选**分钟级（1m）**，每日 14:50 定时触发，空仓持现金。 |
| `etf_momentum_rotation_5d.py` | 每 5 个交易日才允许新开仓或互换，转空仓仍当天 14:50 执行。频率选**分钟级（1m）**。 |
| `plugins/` | 轮动策略可选的风控插件。 |

上海代码在研究侧是 `.SH`，进客户端后改成 `.SS`。
