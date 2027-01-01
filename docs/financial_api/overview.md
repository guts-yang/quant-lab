# 同花顺公开接口

PulseN 和缠论分型页读取同花顺金融数据服务 `https://fuyao.aicubes.cn`。Key 放在仓库根 `.env` 的 `HITHINK_FINANCE_API_KEY`。管理页是 <https://fuyao.aicubes.cn/admin/>。

缠论分型页直接请求：

- `GET /api/meta/tickers/search`
- `GET /api/a-share/prices/historical`

PulseN 通过仓库内精简客户端调用：

- `GET /api/meta/tickers/search`
- `GET /api/a-share/prices/snapshot`
- `GET /api/a-share/prices/historical`
- `GET /api/a-share-index/prices/snapshot`
- `GET /api/a-share-index/prices/historical`
- `GET /api/a-share/special-data/limit-up-statistics`
- `GET /api/a-share/special-data/limit-down-pool`

请求头是 `X-api-key`。业务成功要求 HTTP 200 且响应 `code == 0`。DCF、五因子和 ETF 回测仍走山西证券 Tushare。
