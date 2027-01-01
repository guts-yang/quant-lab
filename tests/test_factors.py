"""公告日辅助函数。不访问网络。"""

import pandas as pd

from factors.fundamental.common import shift_quarter_end


def test_shift_quarter_end_moves_by_reported_quarters():
    assert shift_quarter_end("2024-03-31", -4) == pd.Timestamp("2023-03-31")
    assert shift_quarter_end("2024-03-31", -1) == pd.Timestamp("2023-12-31")
