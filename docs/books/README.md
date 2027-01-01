# quant-lab 学习手册

在线阅读：[DCF 估值学习手册](https://guts-yang.github.io/quant-lab/dcf/)

本目录保留 DCF 估值学习手册。五因子说明在 [Fama-French 说明](../valuation/fama_french.md) 和 [五因子案例](../valuation/fama_french_cases.md)。ETF 轮动规则在 [策略说明](../ptrade/strategy/etf_momentum_rotation.md)，PTrade 开通在 [开通与下载](../ptrade/PTrade开通与下载.md)。

研究页：

```bash
pip install -e ".[dev,web]"
pytest -q
streamlit run web/app.py
```

测试使用合成数据，不访问网络。山西证券数据网关凭据只保存在根目录 `.env` 的 `SXSC_TUSHARE_TOKEN`。同花顺接口 Key 保存在同文件的 `HITHINK_FINANCE_API_KEY`。
