"""账户费用配置：公示上限、最低佣金和卖出印花税。"""

import pytest

from core.account import load_account, order_cost


def test_account_records_capital_and_etf_ceiling():
    account = load_account()
    etf = account.schedule("etf")
    assert account.broker == "山西证券"
    assert account.capital == 20_000
    assert etf.commission.applied_rate == 0.003
    assert order_cost(20_000, etf, "buy") == 60
    assert order_cost(20_000, etf, "sell") == 60
    assert order_cost(1_000, etf, "buy") == 5


def test_a_share_sell_adds_stamp_and_transfer_fee():
    account = load_account()
    stock = account.schedule("a_share")
    assert order_cost(20_000, stock, "buy") == pytest.approx(60.2)
    assert order_cost(20_000, stock, "sell") == pytest.approx(80.2)


def test_negotiated_rate_cannot_exceed_published_cap(tmp_path):
    source = load_account()
    copied = tmp_path / "account.yaml"
    text = """
accounts:
  测试:
    broker: 测试
    capital: 20000
    fees:
      etf:
        commission:
          cap: 0.003
          minimum: 5
          rate: 0.004
"""
    copied.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="高于公示上限"):
        load_account("测试", copied)
    assert source.schedule("etf").stamp_tax == 0
    assert load_account("平安证券").schedule("a_share").commission.applied_rate == pytest.approx(0.001035)
