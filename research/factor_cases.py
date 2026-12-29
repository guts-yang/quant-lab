"""五因子案例的展示文本。数字只来自已发布快照，残差不写成 alpha。"""

from __future__ import annotations

import json
from pathlib import Path

SNAPSHOT_NAME = "factor_cases.json"

FORMULA = r"""\begin{aligned}
R_i - R_f &= \alpha + \beta_m(MKT-R_f) \\
&\quad + s\cdot SMB + h\cdot HML \\
&\quad + r\cdot RMW + c\cdot CMA + \varepsilon
\end{aligned}"""

MEANINGS: tuple[tuple[str, str, str], ...] = (
    (
        r"R_i",
        "对象收益",
        "这只股票在选定区间里的涨跌幅。价格用前复权收盘价，只回答这段时间价格变了多少。",
    ),
    (
        r"R_f",
        "无风险利率",
        "同期把钱放在国债上能拿到的收益。本页用中债国债收益率。当前短端看三个月，案例区间接近一年，用区间起点的一年期收益率近似这段无风险收益。",
    ),
    (
        r"R_i - R_f",
        "超额收益",
        "对象收益减去无风险利率。它回答的是比无风险资产多赚或少赚多少，不是比别的股票强多少。",
    ),
    (
        r"MKT",
        "市场收益",
        "市场组合这段时间的涨跌。本页用沪深300代替。它是大盘环境，不是某一家公司的成绩。",
    ),
    (
        r"MKT - R_f",
        "市场风险溢价",
        "承担市场风险之后，市场比无风险资产多出来的收益。没有无风险利率时，这一项也留空。",
    ),
    (
        r"\beta_m",
        "市场 beta",
        "市场收益每变动 1，这只股票的收益平均跟着变动多少。它描述一起动的幅度。大于 1，表示历史上比市场更放大；小于 1，表示更钝。beta 不评价公司好坏。本页用周收益回归，样本不足 52 周则留空，并夹在 0.5 到 2.5 之间。",
    ),
    (
        r"\beta_m \times R_m",
        "市场贡献",
        "把这段市场涨跌，按这只股票的 beta 折成它身上的市场带动。市场下跌时，beta 越高，这一项通常越负。它还不是完整的五因子分解。",
    ),
    (
        r"SMB",
        "规模因子收益",
        "小盘组合收益减去大盘组合收益。正数表示这段时间小盘跑赢大盘。这是市场给规模风格的回报，不是某一家公司的市值。",
    ),
    (
        r"s",
        "规模载荷",
        "这只股票的收益有多像小盘组合。它是回归斜率。市值是公司特征，载荷是收益对 SMB 的敏感度，两件事不能互换。没有 SMB 序列时，载荷留空。",
    ),
    (
        r"HML",
        "价值因子收益",
        "高账面市值比组合减去低账面市值比组合。账面市值比是净资产除以总市值。这里不用市盈率代替。",
    ),
    (
        r"h",
        "价值载荷",
        "这只股票的收益有多像高账面市值比那一侧。账面市值比高，只说明特征靠近价值一侧，还不是这段时间价值因子贡献了多少收益。",
    ),
    (
        r"RMW",
        "盈利因子收益",
        "盈利稳健的组合减去盈利疲弱的组合。它是市场对盈利风格的回报。",
    ),
    (
        r"r",
        "盈利载荷",
        "这只股票的收益有多像高盈利那一侧。本页的盈利特征用已公告的归母净利润除以股东权益合计。单季利润跳升不够代替这个特征。",
    ),
    (
        r"CMA",
        "投资因子收益",
        "投资保守的组合减去投资激进的组合。资产扩张慢的一侧，减去资产扩张快的一侧。",
    ),
    (
        r"c",
        "投资载荷",
        "这只股票的收益有多像保守投资那一侧。资产扩张快，是特征上偏激进；载荷要靠回归才能得到，不能把资产增速的正负直接写成载荷。",
    ),
    (
        r"\alpha",
        "回归截距",
        "五种暴露都扣掉之后，平均还剩下的超额收益。它要由五因子回归估计。估计出来以后，还要看成本、样本外、公告日和退市股票，才能讨论是不是能力。",
    ),
    (
        r"\varepsilon",
        "当期扰动",
        "这一期没有被模型解释的部分。单期扰动里混着噪音，也混着模型没放进去的东西。",
    ),
    (
        r"R_i - \beta_m \times R_m",
        "残差",
        "对象收益减去市场贡献。它只扣了市场带动，没有扣规模、价值、盈利和投资，也没有减无风险利率。所以残差的意思是市场解释不了的那段涨跌。残差不是 alpha。",
    ),
)


def snapshot_path(root: Path | None = None) -> Path:
    base = root or Path(__file__).resolve().parent.parent
    return base / "web" / SNAPSHOT_NAME


def load_snapshot(path: Path | None = None) -> dict:
    target = path or snapshot_path()
    if not target.exists():
        return {}
    payload = json.loads(target.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def rate_pct(value: object) -> str:
    number = _number(value)
    if number is None:
        return "留空"
    return f"{number:.4%}"


def pct(value: object) -> str:
    number = _number(value)
    if number is None:
        return "留空"
    return f"{number:.2%}"


def yi(value: object) -> str:
    number = _number(value)
    if number is None:
        return "留空"
    return f"{number / 1e8:.1f} 亿元"


def ratio(value: object) -> str:
    number = _number(value)
    if number is None:
        return "留空"
    return f"{number:.3f}"


def beta_text(value: object) -> str:
    number = _number(value)
    if number is None:
        return "留空"
    return f"{number:.2f}"


def model_brief() -> str:
    return "\n".join(
        [
            "## 这个模型的意义",
            "",
            "Fama-French 五因子模型用来拆一段收益从哪里来。它不给公司估一个内在价值。它问的是：这段涨跌里，有多少是市场带动，有多少是规模、账面市值比、盈利和投资这些风格，剩下多少还解释不了。",
            "",
            "## 它会产生什么结果",
            "",
            "完整结果包括对象收益、无风险收益、超额收益、市场 beta、四个风格载荷、各因子贡献，以及回归截距 alpha。本页现在能给出的是：区间收益、中债国债收益率、超额收益、市场 beta、市场贡献、四个特征和残差。SMB、HML、RMW、CMA 的收益序列还没有，所以因子贡献和 alpha 留空。残差不是 alpha。",
            "",
            "## 对价值判断有什么影响",
            "",
            "它改变的是你怎么读涨跌，不代替估值。股票涨了或跌了，先看是不是大盘和风格带着走，再回到收入、利润、现金流和价格。账面市值比高，只说明特征靠近价值一侧，不等于现在便宜到可以买。残差大，也不等于有选股能力。质量、价值、成长打分仍是另一套排序。价值判断仍要看已公告报表、情景估值和现价之间的差距。",
            "",
        ]
    )


def risk_free_markdown(snapshot: dict) -> str:
    rf = snapshot.get("risk_free") or {}
    if not rf:
        return "无风险利率还没有写入快照。"
    return "\n".join(
        [
            "## 国内无风险利率",
            "",
            f"来源：{rf.get('source')}。曲线日期 {rf.get('curve_date')}。{rf.get('published_note')}。",
            "",
            f"- 当前三个月国债收益率 {rate_pct(rf.get('tenor_3m'))}。中债说明里，三个月期限国债收益率是计算 SDR 利率的人民币代表性利率。",
            f"- 当前一年期国债收益率 {rate_pct(rf.get('tenor_1y'))}。",
            f"- 当前十年期国债收益率 {rate_pct(rf.get('tenor_10y'))}。这是更长的利率，估值折现里的无风险利率与它同类，但不和本页短端利率混用。",
            "",
            f"案例区间 {snapshot.get('price_start')} 到 {snapshot.get('price_end')} 接近一年。这段无风险收益用区间起点 {rf.get('interval_start')} 的一年期国债收益率 {rate_pct(rf.get('interval_return'))} 近似。超额收益等于区间收益减去这个数。",
            "",
        ]
    )


def meaning_markdown() -> str:
    lines = [
        "## 每一项的物理意义",
        "",
        "先把公式里的符号看成三种东西：收益、暴露、剩下的部分。收益是这段时间实际发生的涨跌。暴露是这只股票长什么样、收益跟着谁动。剩下的部分在五个因子都进去之前，不能叫能力。",
        "",
        "$$",
        FORMULA,
        "$$",
        "",
    ]
    for symbol, title, text in MEANINGS:
        lines.append(f"- **{title}** `{symbol}`：{text}")
    lines.extend(
        [
            "",
            "特征、载荷、因子收益要分开。市值、账面市值比、盈利、资产增速是特征。`s`、`h`、`r`、`c` 是载荷。`SMB`、`HML`、`RMW`、`CMA` 是因子收益。只有特征、没有因子收益时，只能说这家公司押在哪一侧，不能说这段收益里风格贡献了多少。",
            "",
            "$$",
            r"\text{市场贡献} = \beta_m \times R_m",
            "$$",
            "",
            "$$",
            r"\text{残差} = R_i - \beta_m \times R_m",
            "$$",
            "",
        ]
    )
    return "\n".join(lines)


def company_markdown(snapshot: dict, case: dict) -> str:
    market = pct(snapshot.get("market_return"))
    start = snapshot.get("price_start") or "留空"
    end = snapshot.get("price_end") or "留空"
    lines = [
        f"## {case.get('name')}（{case.get('code')}）",
        "",
        f"入选原因：{case.get('why')}。行业：{case.get('industry') or '留空'}。",
        "",
        "### 第 1 步：先定对象和区间",
        "",
        f"对象是 {case.get('name')}。区间是 {start} 到 {end}。股票和沪深300都用前复权收盘价。财报只在披露日不晚于 {snapshot.get('asof')} 时进入。",
        "",
        "### 第 2 步：先看自己涨了多少，大盘涨了多少",
        "",
        f"{case.get('name')} 区间收益是 {pct(case.get('stock_return'))}。沪深300同期是 {market}。这段无风险收益按 {rate_pct(snapshot.get('risk_free', {}).get('interval_return') if isinstance(snapshot.get('risk_free'), dict) else None)} 近似。公司超额收益是 {pct(case.get('excess_return'))}，市场超额收益是 {pct(snapshot.get('market_excess_return'))}。",
        "",
        _relative_sentence(case, snapshot),
        "",
        "### 第 3 步：看市场 beta 和市场贡献",
        "",
        f"市场 beta 是 {beta_text(case.get('beta'))}。它的意思是：沪深300每变动 1，这只股票的周收益平均跟着变动约 {beta_text(case.get('beta'))}。",
        "",
        f"市场贡献等于 beta 乘以市场收益，结果是 {pct(case.get('market_contribution'))}。这是按历史同向幅度，市场这段涨跌大约会带到这只股票上的部分。",
        "",
        "### 第 4 步：看四个特征，先不要写成因子收益",
        "",
            f"总市值 {yi(case.get('total_mv'))}，日期 {case.get('market_cap_date') or snapshot.get('market_cap_date')}，来源是当日总市值。当日样本中位数 {yi(snapshot.get('market_cap_median'))}。样本里有 {pct(case.get('market_cap_percentile'))} 的股票总市值不高于它。这个比例只描述大小，不是 SMB 收益，也不是规模载荷。",
        "",
        f"年报账面市值比 {ratio(case.get('book_to_market_annual'))}。算法是 {case.get('annual_fiscal_year')} 年报股东权益合计，除以 {snapshot.get('market_cap_date')} 总市值。利润表披露日 {case.get('income_report_date') or '留空'}，资产负债表披露日 {case.get('balance_report_date') or '留空'}。",
        "",
        f"对照：市净率 MRQ 是 {ratio(case.get('pb_mrq'))}，倒数是 {ratio(case.get('book_to_market_from_pb'))}。最近一期股东权益对应的账面市值比是 {ratio(case.get('book_to_market_latest'))}，报告期 {case.get('latest_equity_period') or '留空'}，披露日 {case.get('latest_equity_report_date') or '留空'}。市净率更接近最近一期净资产，和年报口径不是同一个数。",
        "",
        f"盈利特征 {pct(case.get('profitability'))}。算法是 {case.get('annual_fiscal_year')} 年报归母净利润 {yi(case.get('parent_net_profit'))}，除以同年股东权益合计 {yi(case.get('equity'))}。股东权益合计含少数股东权益，所以它不是严格的归母净资产收益率。",
        "",
        f"投资特征 {pct(case.get('investment'))}。算法是 {case.get('annual_fiscal_year')} 年报总资产 {yi(case.get('assets'))}，相对上一年总资产 {yi(case.get('prev_assets'))} 的变化。资产增速不是资本开支增速。",
        "",
        _characteristic_sentence(case),
        "",
        "### 第 5 步：问这段时间市场奖励了哪种特征",
        "",
        "SMB、HML、RMW、CMA 的收益序列仍然缺失。这一步停住。四个载荷留空，四项因子贡献留空。不能用特征的高低代替因子收益。无风险利率已经补上，但它只能用来算超额收益，不能代替因子收益。",
        "",
        "### 第 6 步：最后才看残差",
        "",
        f"残差等于对象收益减去市场贡献，结果是 {pct(case.get('residual'))}。",
        "",
        _residual_sentence(case),
        "",
        "残差不是 alpha。规模、账面市值比、盈利、投资都还没从这段涨跌里扣掉，交易成本也还没扣。热度、涨幅和残差都不能直接写成选股能力。",
        "",
        "### 读完以后可以停在哪里",
        "",
        _stop_sentence(case, snapshot),
        "",
    ]
    return "\n".join(lines)


def document_markdown(snapshot: dict) -> str:
    cases = snapshot.get("cases") or []
    hot = snapshot.get("hot_list") or {}
    lines = [
        "# 五因子案例：五家公司手把手拆解",
        "",
        "这份拆解只使用已经取得并写下日期的数字。缺因子收益时，因子贡献留空。残差不是 alpha。这不是买卖建议。",
        "",
        "## 这五家公司怎么选出来",
        "",
        "指定的两家按简称检索。口头名称没有直接命中时，页面写明实际对应的上市公司。另外三家取自同花顺热股榜，排除已经指定的公司后，按当时排名取前三。",
        "",
    ]
    for item in snapshot.get("name_resolution") or []:
        lines.append(
            f"- 检索「{item.get('asked')}」：{item.get('note')} 对应 {item.get('matched')}（{item.get('code')}）。"
        )
    lines.extend(
        [
            "",
            f"热股榜来源：{hot.get('source')}，接口 `{hot.get('endpoint')}`，周期 {hot.get('period_label')}，拉取时间 {hot.get('fetched_at')}。当时前三是："
            + "、".join(f"{item.get('name')}（{item.get('code')}，第 {item.get('rank')}）" for item in hot.get("selected") or [])
            + "。热股榜会变，这里固定的是这一次拉取。",
            "",
            f"价格区间 {snapshot.get('price_start')} 到 {snapshot.get('price_end')}，前复权。总市值日期 {snapshot.get('market_cap_date')}。分析日 {snapshot.get('asof')}。",
            "",
            model_brief(),
            risk_free_markdown(snapshot),
            meaning_markdown(),
            "## 五家公司对照",
            "",
            "| 公司 | 区间收益 | beta | 市场贡献 | 残差 | 总市值 | 年报账面市值比 | 盈利特征 | 资产增速 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for case in cases:
        lines.append(
            "| {name} | {ret} | {beta} | {contrib} | {resid} | {mv} | {bm} | {profit} | {invest} |".format(
                name=case.get("name"),
                ret=pct(case.get("stock_return")),
                beta=beta_text(case.get("beta")),
                contrib=pct(case.get("market_contribution")),
                resid=pct(case.get("residual")),
                mv=yi(case.get("total_mv")),
                bm=ratio(case.get("book_to_market_annual")),
                profit=pct(case.get("profitability")),
                invest=pct(case.get("investment")),
            )
        )
    lines.extend(
        [
            "",
            f"同一区间沪深300收益是 {pct(snapshot.get('market_return'))}。表里的残差都还不是 alpha。",
            "",
        ]
    )
    for case in cases:
        lines.append(company_markdown(snapshot, case))
    lines.extend(
        [
            "## 五家公司一起看时记住什么",
            "",
            "市场下跌的区间里，beta 高的公司，市场贡献通常更负。股票自己上涨，残差就会很大。残差大，只说明市场带动解释不了这段涨跌。",
            "",
            "这五家的总市值都高于当日样本中位数。热门和上涨，都不等于小盘。没有 SMB 收益时，仍然不能计算规模贡献。",
            "",
            "账面市值比、盈利和资产增速只说明特征落在哪一侧。要知道市场这段时间奖励了哪一侧，必须先有因子收益。",
            "",
        ]
    )
    return "\n".join(lines)


def comparison_rows(snapshot: dict) -> list[dict[str, str]]:
    rows = []
    for case in snapshot.get("cases") or []:
        rows.append(
            {
                "公司": f"{case.get('name')} {case.get('code')}",
                "入选": str(case.get("why") or ""),
                "区间收益": pct(case.get("stock_return")),
                "beta": beta_text(case.get("beta")),
                "市场贡献": pct(case.get("market_contribution")),
                "超额收益": pct(case.get("excess_return")),
                "残差": pct(case.get("residual")),
                "总市值": yi(case.get("total_mv")),
                "年报账面市值比": ratio(case.get("book_to_market_annual")),
                "盈利特征": pct(case.get("profitability")),
                "资产增速": pct(case.get("investment")),
            }
        )
    return rows


def _relative_sentence(case: dict, snapshot: dict) -> str:
    stock = _number(case.get("stock_return"))
    market = _number(snapshot.get("market_return"))
    if stock is None or market is None:
        return "对象收益或市场收益缺失，这一步先停住。"
    if stock > market:
        return "这只股票这段时间比沪深300少跌，或者涨得更多。这只是相对涨跌，还没有扣 beta，也还没有扣风格。"
    if stock < market:
        return "这只股票这段时间比沪深300更弱。下一步要看，这是因为它的 beta 更高，还是扣掉市场带动以后仍然更弱。"
    return "这只股票这段时间的涨跌和沪深300相同。相同不等于没有市场暴露，还要看 beta。"


def _characteristic_sentence(case: dict) -> str:
    profit = _number(case.get("profitability"))
    invest = _number(case.get("investment"))
    parts = []
    if profit is None:
        parts.append("盈利特征留空。")
    elif profit < 0:
        parts.append("盈利特征为负，说明这份年报的归母净利润相对股东权益是负的。")
    else:
        parts.append("盈利特征为正，说明这份年报的归母净利润相对股东权益是正的。高低要放到有因子收益之后再谈贡献。")
    if invest is None:
        parts.append("投资特征留空。")
    elif invest > 0:
        parts.append("总资产比上一年增加，投资特征偏向扩张。")
    elif invest < 0:
        parts.append("总资产比上一年减少，投资特征偏向收缩。")
    else:
        parts.append("总资产与上一年相同。")
    parts.append("这些句子只描述特征，不描述因子收益。")
    return "".join(parts)


def _residual_sentence(case: dict) -> str:
    stock = _number(case.get("stock_return"))
    residual = _number(case.get("residual"))
    if stock is None or residual is None:
        return "残差留空。"
    if stock < 0 and residual > 0:
        return "股票下跌，残差仍为正。意思是它跌了，但跌得比市场贡献所暗示的少。残差为正不等于这段时间赚钱。"
    if residual > 0:
        return "残差为正，意思是实际涨跌高于市场贡献。高出的部分还混着其他暴露，不能直接叫能力。"
    if residual < 0:
        return "残差为负，意思是实际涨跌低于市场贡献。低出的部分同样还不能叫能力差。"
    return "残差为零，意思是这段涨跌刚好等于市场贡献。这仍然不是五因子回归的结论。"


def _stop_sentence(case: dict, snapshot: dict) -> str:
    return (
        f"对 {case.get('name')}，现在可以读成：区间 {snapshot.get('price_start')} 到 {snapshot.get('price_end')}，"
        f"公司收益 {pct(case.get('stock_return'))}，市场收益 {pct(snapshot.get('market_return'))}，"
        f"beta {beta_text(case.get('beta'))}，市场贡献 {pct(case.get('market_contribution'))}，"
        f"残差 {pct(case.get('residual'))}。"
        "还可以读出四个特征的大小和日期。不能读成五因子 alpha，也不能读成买卖结论。"
    )


def _number(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number
