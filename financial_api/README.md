# 同花顺公开接口

PulseN 通过 `python/toolkit/fuyao/scripts/fuyao_client.py` 调用同花顺金融数据服务 `https://fuyao.aicubes.cn`。

当前只保留这些函数：

- `tickers_search`：标的检索
- `prices_snapshot`：A 股行情快照
- `prices_historical`：A 股历史日 K
- `index_prices_snapshot`：指数快照
- `index_prices_historical`：指数历史日 K
- `special_data_limit_up_statistics`：涨停统计
- `special_data_limit_down_pool`：跌停池

Key 使用 `HITHINK_FINANCE_API_KEY`。缠论分型页直接请求标的检索和 A 股日线，不经过这个客户端。
