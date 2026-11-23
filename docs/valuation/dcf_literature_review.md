# DCF 股权价值计算的理论恒等式与实证边界：面向自动化估值引擎的文献综述与逻辑审计

## Abstract

贴现现金流（Discounted Cash Flow, DCF）估值在教科书公式上看似只依赖未来现金流序列与折现率两个输入，但在基于财务报表自动推导参数的量化实现中，微小的会计勾稽偏离会被终值分母放大为数量级失真。本文围绕自动化股权估值引擎的三项核心问题展开系统性文献调查：（1）自由现金流（FCFF / FCFE）与会计剩余收益（Residual Income, RI）在何种报表勾稽条件下严格等价，以及常见“收入 × 净利率 × 固定现金转换率”捷径在何处违背清洁盈余与资本结构恒等式；（2）企业增长率、再投资率与盈利能力在有限预测期及永续终值期遵循怎样的理论约束与实证均值回归规律；（3）非经营性现金、有息负债缺口、营运资本应计误差、研发无形资本与折现率估计噪声如何系统性扭曲自动化 DCF 输出。检索覆盖公司金融、资本市场会计与实证资产定价三大领域的 31 篇经核验权威文献（1956–2020）。证据一致表明：DCF 的有效性不取决于现金流名称本身，而取决于增长率、净再投资与投入资本回报率三者的跨期守恒（$c_t = 1 - g_t / \text{ROE}_t$ 或 $1 - g_t / \text{ROIC}_t$）；将高成长期现金转换率与预测期增长率解耦、混用毛资本开支与净再投资、忽略资产负债表非经营性净现金桥接，或在牛熊情景中同向叠加极端历史样本增速与折现率点差，均会直接触发文献所界定的“不一致预测误差”与“缺失现金流误差”。文末对照现有 `valuation/` 代码逐项定位八处结构性逻辑缺陷，并给出符合学术恒等式的重构路径。

## 1. Introduction

自动化基本面估值系统试图仅凭已公告财务报表与行情数据计算出无偏的内在股权价值，从而规避卖方分析师主观预期乐观偏差与人工调参随意性。然而，实务与开源量化工具中最常见的“两阶段收入驱动型 FCFE 捷径”——即先预测收入增速路径与净利率路径，再乘以历史固定的 $(\text{OCF} - \text{CapEx}) / \text{NI}$ 现金转换率，最后在终值期切换到永续增长公式——在实际标的上频繁出现两极分化：要么因单一现金流子项空白而无法计算（如无有息负债的现金牛企业），要么在牛市情景下算出数倍乃至数十倍于市价的极端估值（如历史高增长样本叠加低折现率点差）。现有估值综述多停留在公司金融层面的公式罗列，缺乏将会计清洁盈余理论、大样本增长持续性实证证据与代码级公式约束贯通起来的诊断框架。

为建立严谨的逻辑基准，本文冻结并逐一回答以下三个具体研究问题（Research Questions）：

- **RQ1（跨模型恒等与现金流定义）：** 企业自由现金流（FCFF）、股权自由现金流（FCFE）与剩余收益模型（RIM）在满足何种资产负债表与资本结构跨期勾稽时严格等价？固定现金转换率与毛资本开支口径为何违背这一等价条件？
- **RQ2（增长、再投资与终值收敛）：** 显式预测期与永续终值期的增长率、再投资率及资本回报率（ROIC / ROE）受哪些竞争均衡约束与大样本均值回归速率支配？多情景参数设定为何会产生复合失真？
- **RQ3（报表测量误差与折现率不确定性）：** 非经营性金融资产（超额现金）、零负债企业现金流表空值、营运资本变动（$\Delta\text{NWC}$）口径、无形研发支出以及时变 $\beta$ 估计误差，分别通过何种机制破坏自动化 DCF 的横截面准确性？

全文结构安排如下：第 2 节说明多视角检索策略、文献纳入标准与证据等级体系；第 3 节构建互斥且完备（MECE）的四维分类框架；第 4 至第 7 节按四个理论分支对经核验文献进行句内交叉比对与条件辨析；第 8 节展开跨分支综合讨论，并将学术判据逐条映射至当前 `quant-lab/valuation` 模块的代码实现以定位具体缺陷；第 9 节指出尚未完全解决的开放性问题；第 10 节逐一回答三个研究问题。

## 2. Methodology

本次文献调研采用四视角对抗式检索策略：（1）主流公司金融与价值评估学派（检索词涵盖 `Modigliani Miller cost of capital`、`Miles Ezzell WACC`、`Inselbag Kaufold DCF financing`、`Fernandez ten methods cash flow discounting`、`Damodaran equity reinvestment FCFE non-cash ROE`、`Koller value driver ROIC`）；（2）资本市场会计与估值模型比较学派（检索词涵盖 `Ohlson 1995 clean surplus`、`Feltham Ohlson operating financial activities`、`Penman Sougiannis 1998 cash flow earnings`、`Francis Olsson Oswald 2000`、`Lundholm O'Keefe 2001 reconciling DCF`）；（3）实证盈利持续性与资产定价批评学派（检索词涵盖 `Fama French 2000 forecasting profitability`、`Nissim Penman 2001 ratio analysis`、`Chan Karceski Lakonishok 2003 persistence growth`、`Peters Taylor 2017 intangible capital`）；（4）报表应计测量与资本成本估计方法学派（检索词涵盖 `Hribar Collins 2002 accruals`、`Bradley Jarrell 2008 inflation constant growth`、`Fama French 1997 industry costs of equity`、`Levi Welch 2017 cost of capital`、`Gebhardt Lee Swaminathan 2001 implied cost of capital`）。

所有候选文献均通过 Crossref 书目数据库 API、期刊原始出版记录与全文工作论文执行两步核验（存在性核验与引述准确性核验），剔除元数据无法核实的条目，最终纳入 31 项权威文献（时间跨度 1956–2020，包含 *American Economic Review*、*Journal of Finance*、*Journal of Financial Economics*、*Journal of Financial and Quantitative Analysis*、*Journal of Accounting Research*、*Contemporary Accounting Research*、*Review of Accounting Studies*、*Management Science* 等顶级期刊论文及两部公认估值专著）。鉴于金融与会计研究横跨纯代数证明与大样本归档数据检验，表 1 给出了本文采用的证据权重分级。

| 证据类别 | 方法论特征 | 可信度与适用边界 | 代表性文献 |
|---|---|---|---|
| 无套利与会计恒等代数证明 | 在给定公理（无摩擦市场或清洁盈余关系）下推导严格充要条件 | 逻辑内部无条件成立；违背即构成数学或会计双重记账错误 | Modigliani & Miller [1, 2]; Feltham & Ohlson [16]; Fernández [6]; Lundholm & O'Keefe [19] |
| 大样本历史归档外推与横截面检验 | 数千家上市公司跨 20–50 年面板数据的样本外估值误差与持续性分布 | 刻画真实世界均值回归速率与误差量级；受会计准则时代与国家制度调节 | Penman & Sougiannis [17]; Francis et al. [18]; Fama & French [21, 26]; Chan et al. [23] |
| 结构化微观建模与计量修正 | 引入通胀重置成本、无形资本永续盘存或贝叶斯收缩估计量的参数化检验 | 提供可直接落地的参数修正公式；依赖折旧率或收缩目标等先验设定 | Jennergren [12]; Kiechle & Lampenius [14]; Peters & Taylor [24]; Levi & Welch [30] |
| 体系化估值专著与实务规范 | 整合公司金融恒等式与财务报表重分类规则的操作框架 | 适合作为工程架构蓝图；需对照同行评审实证文献校验经验法则 | Damodaran [7, 8, 27]; Koller et al. [9] |

*表 1：金融与会计估值文献的证据类型分级——代数恒等式决定模型“对错边界”，大样本实证决定参数“合理分布”。*

## 3. Taxonomy

为避免按单篇论文罗列摘要，本文沿 DCF 估值链条的四个正交环节构建 MECE 分类体系（表 2）：（A）跨表勾稽与融资结构恒等式（决定选 FCFF、FCFE 还是 RIM）；（B）再投资、增长衰减与终值结构（决定现金流如何随时间演化及终值如何闭合）；（C）会计计量偏差与资产重分类（决定原始财报科目如何清洗为经济本金与现金流）；（D）折现率与情景风险参数化（决定分母的横截面锚定与不确定性表达）。

| 分类分支 | 核心理论约束 | 自动化实现最常触犯的错误 | 纳入核验文献 |
|---|---|---|---|
| 4. 融资策略、清洁盈余与跨模型等价性 | $\text{ECF}_t = \text{NI}_t - \Delta B_t$；资本结构变动必须同步调整 $k_{e,t}$ 与税盾风险 | 固定 `FCFE/NI` 忽略债务变动；直接用 FCFE 估非金融企业却令杠杆隐含漂移 | [1, 2, 3, 4, 5, 6, 9, 15, 16, 17, 18, 19, 20] |
| 5. 内生增长、盈利均值回归与永续终值 | $g_t = \text{ERR}_t \cdot \text{ROE}_t + \Delta\text{ROE}_t/\text{ROE}_{t-1}$；竞争均衡下超额回报趋向衰减 | 增速下降但高成长现金转换率锁死不变；牛熊情景极值增速与折现率点差双重叠加 | [6, 7, 9, 10, 11, 12, 13, 14, 21, 22, 23] |
| 6. 经营与金融资产分离、应计误差与无形资本 | $V_E = V_{\text{op}} + \text{FA}_0 - D_0$；研发属无形投资；金融机构受监管资本约束 | 忽略账面巨额净现金；用资产负债表差分算 $\Delta\text{NWC}$；银行直接把全部净利当可分派现金 | [7, 8, 9, 16, 22, 24, 25, 27] |
| 7. 股权资本成本估计噪声与收缩校准 | 单票 CAPM 标准误逾 3%/年；日频多步收缩优于月/周频及行业均值 $\beta$ | 折现率硬截断导致跨股无区分度；在基准折现率上机械加减固定牛熊点差 | [18, 26, 28, 29, 30, 31] |

*表 2：DCF 估值逻辑的四维分类体系。值得注意的是，目前尚无同行评审文献支持在多阶段 DCF 中将“历史多年固定毛自由现金流转换率”与“时变线性衰减收入增速”直接相乘——这一空白本身印证该做法属于工程简化失误而非合法估值流派。*

其中，Feltham & Ohlson [16] 与 Koller et al. [9] 同时横跨分支 4 与分支 6，因为二者均证明：只有先把资产负债表严格拆分为净经营资产（NOA）与净金融负债/资产（NFO / NFA），跨模型等价性与非经营性现金定价才能同时闭合。

## 4. Financing Policy, Clean Surplus, and Cross-Model Equivalence

贴现现金流各变体在数学上并非彼此竞争的估值结果，而是同一套清洁盈余（Clean Surplus）预计财务报表在不同现金流切面上的投影。Modigliani & Miller [1] 在无税无摩擦市场下证明企业总价值独立于资本结构（$V_L = V_U$），股权成本随市场杠杆线性上升（$k_e = \rho_k + (\rho_k - r)D/E$）；Modigliani & Miller [2] 引入公司税后指出固定金额永续债务税盾使杠杆价值增厚 $\tau D_L$，且仅当固定资产处于重置资本开支恰好等于会计折旧的稳态年龄分布时，税后经营利润才等于自由现金流。Myers [3] 提出调整现值法（APV），证明教科书式固定 WACC 仅在永续项目且企业维持固定目标负债率时精确成立，若债务按既定绝对金额偿还则必须将投资价值与融资边际效应拆开折现；Miles & Ezzell [4] 与 Inselbag & Kaufold [5] 进一步区分了“固定负债金额策略（$D$-strategy）”与“固定市场杠杆率再平衡策略（$L$-strategy）”，证明在前者下市场杠杆与股权成本 $k_{e,t}$ 逐年变动，若把时变的净借债现金流与恒定 $k_e$ 混用，FCFE 与企业端 DCF 会产生系统性背离。

将公司金融的杠杆定理与会计学的清洁盈余关系（$B_t = B_{t-1} + \text{NI}_t - d_t$）联立后，Fernández [6] 与 Lundholm & O'Keefe [19] 从代数上证明：FCFF（以 WACC 折现）、FCFE（以 $k_e$ 折现）、APV 与 Ohlson [15] 的剩余收益模型（$P_0 = B_0 + \sum (1+k_e)^{-t} \mathbb{E}_0[\text{NI}_t - k_e B_{t-1}]$）在任意有限预测期下必然给出分毫不差的同一股权价值，但前提是同时满足三项严格条件：（1）预期现金流满足逐期账面权益守恒 $\text{FCFE}_t = \text{NI}_t - (B_t - B_{t-1})$；（2）折现率与估值内生隐含的市场价值杠杆比率动态一致；（3）终值期的增长率 $g$ 同时支配账面净资产扩张与自由现金流扣减。针对这一理论等价性，实证文献却观测到巨大的有限期准确度鸿沟：Penman & Sougiannis [17] 对 1973–1992 年美国非金融企业按事后实现值检验发现，4 年期截断 DCF 的平均估值误差高达 76.5%–111.2%，而同等期限的剩余收益模型（RIM）误差仅为 8.3%–10.3%；Francis, Olsson & Oswald [18] 使用 1989–1993 年 Value Line 事前 5 年预测进一步证实，异常盈余模型的中位绝对误差（30.3%）与股价解释度（$R^2 = 0.71$）显著优于自由现金流模型（中位绝对误差 41.0%，$R^2 = 0.35$），根源在于 FCF 模型有高达 82% 的内在价值悬系于噪声极大的终值项，而异常盈余模型有 72% 的价值已锚定在当期经审计的账面净资产 $B_0$ 上。

围绕“为何理论上等价的模型在实证中悬殊巨大”，Lundholm & O'Keefe [19] 与 Penman [20] 在 *Contemporary Accounting Research* 展开了著名交锋。Lundholm & O'Keefe [19] 指出实证研究中的差异源于三类人为实现错误：**不一致预测误差**（终值现金流未扣除维持增长所需的净资产扩张 $g \cdot \text{NOA}_T$）、**不一致折现率误差**（杠杆变化但 $k_e$ 或 WACC 固定）与**缺失现金流误差**（脏盈余或遗漏权益/债务现金流）；Penman [20] 则反驳指出，即便消除上述代数错误，在企业处于门店扩张或产能建设等“非广义稳态”的有限预测窗口内，现金流会计将创造未来价值的正 NPV 资本开支在当期全额扣作负面现金流出（如 Home Depot 在营业利润翻近三倍期间 FCF 持续为负），导致有限期 FCF 无法像权责发生制盈余那样区分“价值创造”与“投资时点”，进而在终值外推时崩溃。正是由于直接预测 FCFE 极易在无意间隐含改变企业杠杆率却忘记重算 $k_e$，Koller, Goedhart & Wessels [9] 明确警告非金融企业估值应优先采用企业级 FCFF（或等价的经济利润模型）再扣减净债务桥接至股权价值，而不应直接对 FCFE 建模（表 3）。

| 模型范式 | 核心估值方程 | 有限期截断稳健性 | 适用条件与致命陷阱 | 代表文献 |
|---|---|---|---|---|
| 企业端 FCFF | $V_0 = \sum \frac{\text{NOPLAT}_t(1 - g_t/\text{RONIC}_t)}{(1+\text{WACC})^t} + \text{NFA}_0$ | 中等（约 80% 权重在终值，重资本扩张期易为负） | 要求目标杠杆稳定；若杠杆剧变须改用 Myers [3] 的 APV | [2, 4, 5, 9, 18] |
| 股权端 FCFE | $E_0 = \sum \frac{\text{NI}_t - (\text{NetCapEx}_t + \Delta\text{NCWC}_t - \Delta D_t)}{(1+k_{e,t})^t}$ | 低（同时混入经营投资周期与债务发行/偿还噪声） | 除非债务严格按目标比例随价值同步扩张，否则恒定 $k_e$ 违背 MM 定理 | [5, 6, 7, 9] |
| 剩余收益 / 经济利润 (RIM) | $E_0 = B_0 + \sum \frac{\text{NI}_t - k_e B_{t-1}}{(1+k_e)^t}$ | 高（72% 价值锚定 $B_0$，权责发生制平滑资本开支） | 依赖清洁盈余关系；研发全额费用化压低 $B_0$ 时需无形资本调整 | [15, 16, 17, 18, 20] |

*表 3：三大主流内在估值模型的结构对比——FCFE 对单期债务偿还与资本开支脉冲最为脆弱，必须与账面净资产增量保持严格逐期勾稽。*

## 5. Endogenous Growth, Profitability Mean Reversion, and Terminal Value

任何脱离再投资率的增长率假设在经济学上都等同于假设“无本万利”。Gordon & Shapiro [10] 最早从连续时间股利留存推导出常数增长估值公式 $P_0 = D_0 / (k - g)$，其成立前提是留存比例 $b$ 与账面权益回报率 $r$ 永久恒定，从而内生决定 $g = b \cdot r$；Miller & Modigliani [11] 则进一步证明了著名的**投资机会估值公式**，指出企业增长本身并不创造价值，唯有新增投资的边际资本回报率 $\rho^*(t)$ 高于市场资本成本 $\rho$ 时增长才有正净现值——一旦在竞争均衡期 $T$ 之后边际超额回报消失（$\rho^* = \rho$，即 $\text{RONIC} = \text{WACC}$ 或边际 $\text{ROE} = k_e$），无论企业此后以多快速度扩张规模，终值都严格退化为零增长永续年金 $V_T = X_T / \rho$。

当预测期内的利润率、资产周转率或杠杆率发生变动时，恒定回报率下的 $g = b \cdot \text{ROE}$ 公式同样不再精确。Damodaran [7] 推导出时变 ROE 下的净利润基本面增长恒等式：

$$g_{\text{NI}, t} = \text{ERR}_{t-1} \cdot \text{ROE}_t + \frac{\text{ROE}_t - \text{ROE}_{t-1}}{\text{ROE}_{t-1}}$$

这一定理揭示了两项对工程实现至关重要的推论：第一，高成长期的现金转换率 $\text{FCFE}_t / \text{NI}_t = 1 - \text{ERR}_t$ 是增长率与资本回报率的**内生函数**——当企业在预测期内收入增速从第 1 年的高位线性衰减至第 $N$ 年的 2.5% 时，维持单位增速所需的净资本开支（$\text{CapEx}_t - \text{Dep}_t$）与新增营运资本（$\Delta\text{NCWC}_t$）必然同步下降，现金转换率应当随增速放缓而内生上升，绝不可能在 7 年内固定在重资本扩张期的历史低值（甚至负值），也绝不可能在牛市情景将收入增速拔高至 50%–150% 的同时仍保留大于 100% 的历史现金转换率；第二，Fernández [6] 与 Jennergren [12] 均从微观固定资产寿命周期证明，即使损益表从第 $N+1$ 年起进入常数增长 $g$，由于第 $N$ 年末既有固定资产存量的历史折旧税盾与稳态重置资本开支存在过渡跳变，把扩张期毛资本开支（Gross CapEx）而非净资本开支带入现金流转换率会造成严重的终值截断偏差。此外，Bradley & Jarrell [13] 与 Kiechle & Lampenius [14] 围绕通胀下的 Gordon 终值展开辩论并最终达成代数调和：在正预期通胀 $p > 0$ 下，会计历史成本折旧（DEP）低于当期名义重置资本开支（REP），只有将名义增长率拆解为通胀维持部分与真实净新投资部分，才能避免用名义 $g / \text{ROE}$ 对会计利润造成双重通胀惩罚。

大样本实证研究进一步为预测期的增长率与利润率演化划定了坚硬的客观边界。Chan, Karceski & Lakonishok [23] 检验 1951–1997 年美国全部上市公司发现，企业 10 年期实际经营增速中位数仅为 3.0%–3.5%（与实际 GDP 持平），连续 5 年跑赢中位数的盈利增长概率仅为 3%（与掷硬币无异），排名前两成的大市值企业中仅有不足 1% 能维持 10 年年化 29% 以上的增长，而卖方长期增长一致预期存在高达一倍以上的系统性高估。与此同时，Fama & French [21] 证实企业资产盈利能力向均衡均值回归的速度高达每年约 38%，且偏离均值越远（无论极端高利还是极端低利）均值回归越呈非线性加速；Nissim & Penman [22] 对 34 年财务比率层级的追踪亦表明，净经营资产增长率（Growth in NOA）在 5 年内的方差留存比仅为 0.005（斯皮尔曼秩相关从第 1 年的 0.583 骤降至第 5 年的 0.047），净经营资产回报率（RNOA）与剩余经营收益均在约 5 年内显著向稳态收敛。将上述理论与实证合并审视即可发现：若在牛市情景中把单一年份脉冲式的历史最高收入增速（如并购或低基数反弹年份的 96% 或 159%）作为起点，线性延展 7 年，同时还把终值净利率推升至历史最高点并下调折现率，在统计上违背了 Chan et al. [23] 与 Fama & French [21] 的均值回归定律，在会计上违背了 Nissim & Penman [22] 的净经营资产扩张约束。

## 6. Operating–Financial Separation, Accrual Pitfalls, and Intangible Capital

即使贴现公式无误，直接把原始合并报表科目塞入公式仍会因三类会计计量错位而产生数量级偏差。第一类错位是**非经营性金融资产（超额现金）与有息负债的混淆**。Feltham & Ohlson [16] 建立的经营与金融活动分离清洁盈余框架证明，金融资产与金融负债在无套利市场中属于零净现值（Zero-NPV）工具（账面价值等于市场价值），唯有净经营资产（NOA）创造超额剩余收益；Damodaran [8] 与 Koller et al. [9] 进一步明确指出，若在股权端 FCFE 估值中不剥离巨额账面现金及交易性金融资产：一方面，现金产生的低风险税后利息收入混入归母净利润后被高达 8%–12% 的股权成本 $k_e$ 折现，人为毁灭了账面现金的等额市值；另一方面，巨额现金沉淀在归属母公司股东权益分母中，严重摊薄了会计 ROE，导致由 $g = \text{ERR} \times \text{ROE}$ 算出的内生增长率被系统性压低——正确做法是计算剔除超额现金及其利息后的**非现金 ROE（Non-Cash ROE）**，对核心经营股权现金流折现后再将超额现金按账面/市场价值一比一加回（或在 FCFF 框架下减去净债务 $D_0 - \text{ExcessCash}_0$）。同理，当零有息负债的现金牛企业（如贵州茅台）因历史上无借款动作而在现金流量表中出现“取得借款收到的现金”与“偿还债务支付的现金”整列为空（NULL）时，Feltham & Ohlson [16] 的金融清洁盈余恒等式要求通过核对资产负债表有息负债期末余额（短期借款、一年内到期非流动负债、长期借款、应付债券均为零）确认净债务发行严格等于 0，而非将其判定为“数据缺失无法估值”。

第二类错位源于**营运资本变动（$\Delta\text{NWC}$）的非勾稽测量误差与单期噪声**。Hribar & Collins [25] 对比 1988–1997 年美国 SFAS No. 95 现金流量表直接披露的营运资本现金流与连续两期资产负债表差分计算的应计项，证明在超过三分之一涉及企业并购（M&A）、剥离终止经营或外币报表折算的样本年中，资产负债表期末营运资本的跳变并非经营现金流出（例如并购带入的应收与存货属于投资活动收购对价），直接对资产负债表作差会产生严重的“非勾稽误差（Non-articulation error）”；但反过来，即便采用现金流量表间接法附注中的存货与经营性应收应付变动，单一年份的营运资本现金流也受季末回款节奏、预收账款（合同负债）跨期确认或渠道压货剧烈扰动，若用最近单一年度的 $\Delta\text{NWC}$ 直接决定未来 7 年的股权再投资率，会把短期营运资本释放误判为永久负再投资，或把短期备货误判为永久价值毁灭。

第三类错位涉及**轻资产研发型企业与金融机构的行业会计异质性**。对于科技、医药与消费品牌企业，Peters & Taylor [24] 构建了包含知识资本（100% 研发支出按行业折旧率累积）与组织资本（30% 销售管理费用按 20% 折旧率累积）的广义托宾 $q$ 投资模型，在 141,800 个公司年样本上证明：现行会计准则将物理资本开支资本化却将研发投入 100% 当期费用化，导致软件与医药企业的会计账面净资产严重低估真实投入资本、会计 ROE 虚高，而仅统计固定资产购建的传统再投资率则严重漏算了无形资本再投资（Damodaran [7] 同样指出需将研发支出资本化并摊销后重算调整后净利与再投资率）。对于银行、保险与证券等金融机构，Damodaran [27] 专门论证：金融企业的债务（如吸收存款、同业拆借）本身是经营原材料而非融资工具，资本开支与营运资本均无经济学定义，绝不能简单令高成长期现金转换率等于 100%（若 $\text{FCFE}_t = 1.0 \times \text{NI}_t$，留存收益为零，账面核心一级资本无法扩张，在巴塞尔监管资本充足率约束下风险加权资产与未来净利润增速在逻辑上只能为零）；金融机构唯一自洽的估值范式是基于监管资本留存需求的股利折现模型（$\text{Dividend}_t = \text{NI}_t - \Delta\text{RegulatoryCapital}_t$）或直接锚定账面净资产的剩余收益（Excess Return）模型。

## 7. Cost of Equity Uncertainty, Beta Shrinkage, and Scenario Calibration

由于 DCF 终值现值占比普遍超过 70%–80% [18]，折现率分母上 1 个百分点的微小偏误对估值结果的影响往往超过分子端数年的经营预测努力。Fama & French [26] 对美国 48 个行业长达 32 年的月度收益检验表明，无论是单因子 CAPM 还是三因子模型，行业股权资本成本估计值的典型标准误均超过**每年 3.0 个百分点**，单家公司的标准误更大，主要源于市场风险溢价估计噪声与风险暴露的时变漂移。面对如此巨大的统计不确定性，Blume [28] 发现历史估计 $\beta$ 向全市场均值 1.0 系统性回归，Vasicek [29] 提出按样本方差与横截面先验方差加权的贝叶斯收缩；Levi & Welch [30] 在覆盖美股及多国市场的预测竞赛中进一步推翻了两项流行教条：其一，5 年月度（或低频）回归 $\beta$ 损失了近一半的前瞻预测力，1–4 年**日频收益率**回归显著更优；其二，行业平均 $\beta$ 对个股未来真实 $\beta$ 的样本外解释力几乎为零（$R^2 \approx 4\%$，远低于经恰当收缩的个股自身日频 $\beta$ 的 $R^2 \approx 50\%$），最优实践是在 Vasicek 收缩基础上向按市值分层锚定的目标值（小盘 0.5、中盘 0.7、大盘 0.9）实施二次收缩，且面向 10 年长期现金流时收缩权重应进一步加大。

作为事前无偏检验的补充，Gebhardt, Lee & Swaminathan [31] 利用剩余收益模型从市场现价反解事前隐含股权资本成本（Implied Cost of Capital），证实账面市值比（B/M）、行业属性、长期增长预期与预测离散度共同解释了约 60% 的横截面折现率差异。对比学术界处理折现率不确定性的规范方法（敏感性区间、概率加权情景或反解隐含回报率），机械式“折现率硬下限截断 + 牛熊固定点差叠加”会产生严重的非对称扭曲：当低 $\beta$ 蓝筹股的基准折现率被硬下限卡在 6.0%，而牛市情景又越过下限直接减去 1.0 个百分点降至 5.0%，同时永续增速上调 0.5 个百分点至 3.0% 时，终值分母 $(r - g)$ 从 $6.0\% - 2.5\% = 3.5\%$ 骤缩至 $5.0\% - 3.0\% = 2.0\%$——仅分母一项人为情景设定就将终值倍数从 $28.6\times$ 放大至 $50.0\times$（膨胀 75%），若再与分子端历史最高增速复合，必然制造出脱离现实的泡沫化牛市估值。

## 8. Synthesis Discussion and Code-Level Audit of Current Quant-Lab DCF

综合四大分支的 31 篇文献可以提炼出一条贯穿公司金融与资本市场会计的核心铁律：**有效的 DCF 模型本质上必须是一套满足清洁盈余守恒的简化预计三张表（Articulated Pro Forma Statements）**。任何把“收入增速”“利润率”“现金转换率”“折现率”当成四个彼此独立旋钮分别取历史统计量再拼装起来的公式，都会在跨期动态中破坏 $B_t = B_{t-1} + \text{NI}_t - \text{FCFE}_t$ 这一守恒律。

将上述文献判据逐一对照当前仓库 `valuation/`（`model.py`、`assumptions.py`、`data.py`、`discount.py`）的实现与已发布快照实测输出（神州数码、比亚迪、宁德时代、招商银行、贵州茅台、中国移动），可以精确定位当前 DCF 计算逻辑存在的 **8 处核心学术与会计缺陷**（表 4）：

| 编号 | 当前代码位置与实现逻辑 | 实测异常表征 | 违背的学术定理与文献依据 | 规范修正方向 |
|---|---|---|---|---|
| **缺陷 1** | `model.py:107` 显式期令 $\text{FCFE}_t = \text{Rev}_t \times m_t \times c$，其中 $c$ 取近 5 年 $(\text{OCF} - \text{GrossCapEx})/\text{NI}$ 中位数且 7 年恒定不变 | 宁德时代牛市以 $g_0 = 159.1\%$ 狂飙时仍按 $c = 125.9\%$ 产出现金（每股 16,710 元）；神州数码增速收敛至 2.5% 时仍每年按 $c = -47.7\%$ 净失血 | **不一致预测误差**：违背 $c_t = 1 - \text{ERR}_t$ 内生关系及毛/净资本开支区分 [6, 7, 9, 12, 19] | 显式期现金流必须随当期增长需求内生决定（$\text{FCFE}_t = \text{NI}_t - \Delta B_t$ 或 $\text{NOPLAT}_t - \Delta\text{NOA}_t$），不能锁死历史固定 $c$ |
| **缺陷 2** | `assumptions.py:224` 令收入起始增速 $g_{\text{rev},1} = \text{ERR} \times \text{ROE}$，同时又令净利率从 $m_0$ 变向 $m_N$ | 股权再投资率 × ROE 决定的是**归母净利润增速** $g_{\text{NI}}$，而非营业收入增速；当净利率变动时二者不等 | 违背 Damodaran [7] 时变 ROE 增长公式与 Gordon & Shapiro [10] 盈余留存推导 | 区分收入驱动与利润驱动：若走企业端 FCFF 用销售资本比（Sales-to-Capital / ATO [22]）推再投资；若走股权端需计入利润率变动项 |
| **缺陷 3** | `data.py:376`、资产负债表与 `model.py:171` 全程未剥离超额现金（货币资金+交易性金融资产）与有息负债桥接 | 账上躺着数千亿净现金的蓝筹股（如茅台、移动），净现金既未加回股权价值，又压低了账面 ROE | 违背 Feltham & Ohlson [16] 经营/金融分离定理及 Damodaran [8]、Koller et al. [9] 非现金 ROE 规范 | 改为企业端 FCFF（$\text{EV} + \text{超额现金} - \text{有息负债} - \text{少数股东权益}$）或计算 Non-cash ROE 并单独加回超额现金 |
| **缺陷 4** | `data.py:420` 仅从现金流量表 `debt_issued - debt_repaid` 取净发债，两列为空即判 `reinvestment = None` | 贵州茅台因常年零有息负债，筹资表借款/偿债科目天然为空，导致基准估值永久“无法计算” | 违背 Feltham & Ohlson [16] 金融清洁盈余：资产负债表期末期初有息负债均为 0 时，净发债恒等于 0 | 当现金流表借债项为空时，核验资产负债表有息负债科目：若相邻两期均为 0（或无有息负债），净债务发行精确记为 0 |
| **缺陷 5** | `data.py:381` 取**最近单一年度**的 $\text{NetCapEx} + \Delta\text{NWC} - \Delta D$ 计算股权再投资率 | 单年预收款/应收款脉冲或单笔偿债直接让再投资率剧烈跳变（甚至变负或超 100%） | 违背 Hribar & Collins [25] 应计噪声诊断与 Damodaran [7] 多期归一化再投资率原则 | 采用近 3–5 年累计 $(\sum \text{NetCapEx} + \sum \Delta\text{NWC}) / \sum \text{NOPLAT}$（或归一化营运资本占收入比）平滑单年脉冲 |
| **缺陷 6** | `assumptions.py:194, 443` 金融业（银行/保险/证券）直接令高成长期 `cash_conversion = 1.0` | 招商银行一边每年分掉 100% 净利润（零留存补充核心资本），一边牛市按 14% 增速扩张，算出每股 364 元（现价 8.5 倍） | 违背 Damodaran [27] 金融机构监管资本约束与清洁盈余守恒（零留存下风险加权资产无法内生扩张） | 金融股单独采用剩余收益模型（$V_E = B_0 + \sum \text{PV}(\text{ROE}_t - k_e)B_{t-1}$）或 $c_t = 1 - g_t / \text{ROE}_t$ 留存自洽股利模型 |
| **缺陷 7** | `assumptions.py:365` 牛熊情景同时叠加“近 5 年单年极值增速 + 极值净利率 + 折现率越界减 1% + 永续增速加 0.5%” | 宁德时代牛市 16,710 元（现价 67 倍）、比亚迪牛市 1,204 元（14 倍）、茅台牛市终值权重达 89.4%（$r=5\%, g=3\%$） | 违背 Chan et al. [23] 增长非持续性、Fama & French [21] 38%/年非线性均值回归及 M&M [11] 竞争均衡衰减 | 剔除突破折现率下限的双重优惠；增速路径引入指数衰减（Exponential Fade）而非慢速线性衰减；终值期边际回报率向资本成本收敛 |
| **缺陷 8** | `model.py:126` 稳定期转换率 $c_{\text{stable}} = 1 - g/\text{ROE}_{\text{median}}$ 永久锁定历史超额 ROE（如茅台 34.5%）且无竞争衰减，同时忽略研发资本化 | 终值隐含公司永远在新投入资本上赚取 34.5% 回报率；而高研发科技股因研发费用化导致账面 ROE 失真 | 违背 Miller & Modigliani [11] 超额利润有限竞争期定理及 Peters & Taylor [24] 无形资本计量理论 | 终值增量资本回报率（RONIC / 边际 ROE）应向行业均衡或 $k_e$（加适度护城河溢价上限）衰减，区别对待存量资产回报与增量投资回报 [11] |

*表 4：当前 `quant-lab/valuation` 计算逻辑与学术文献准则的逐项审计对照表。*

深入剖析表 4 可以看到，当前代码之所以在“严谨不编造数据”的设计初衷下依然产出不合理的估值数字，是因为**把“不编造原始报表科目”与“模型代数结构自洽”混为一谈**。例如，神州数码在批准了 `-47.7%` 的历史现金转换率后，显式预测期 1–7 年每年都在扣减负的自由现金流，到了第 8 年（终值期）却突然切换到 $1 - 2.5\% / 8.46\% = +70.4\%$ 的正现金转换率，导致终值现值占总股权价值的比例出现 `246.7%`（熊市为 `-643.8%`）的极端畸形结构——这正是 Fernández [6] 与 Penman & Sougiannis [17] 反复指出的“显式期投资现金流出与稳态终值断层”。再如，中国移动和贵州茅台的基准折现率因低 $\beta$ 触及 `RATE_FLOOR = 6.0%`，而 `derive_scenarios` 在牛市情景中直接在 6.0% 基础上减去 1.0% 得到 `5.0%`（不再受 6.0% 下限约束），配合 `3.0%` 的永续增速，仅永续分母 $(r - g) = 2.0\%$ 就令两家万亿巨头的牛市估值飙升至现价的 3 倍以上，终值占比逼近 90%。

因此，学术文献给出的根本解决之道并非给现有公式打零碎补丁，而是**双轨制重构**：
1. **非金融企业采用“清洁盈余内生再投资 FCFF / 剩余经营收益（ReOI）双校验架构”**[9, 16, 19, 22]：以销售收入、核心营业利润率（NOPAT Margin）与净经营资产周转率（$\text{Sales} / \text{NOA}$，即 Sales-to-Capital 比率）预测各年所需净经营资产 $\text{NOA}_t = \text{Rev}_t / \text{ATO}_t$，从而内生得出净再投资 $\Delta\text{NOA}_t = \text{NOA}_t - \text{NOA}_{t-1}$ 与企业自由现金流 $\text{FCFF}_t = \text{NOPAT}_t - \Delta\text{NOA}_t$；折现得到经营企业价值后，显式加回期末非经营性超额现金、减去有息负债与少数股东权益得到归母股权价值，并用等价的剩余经营收益公式 $V_{\text{op}} = \text{NOA}_0 + \sum \text{PV}(\text{NOPAT}_t - \text{WACC} \cdot \text{NOA}_{t-1})$ 做机器级恒等断言（误差必须小于 $10^{-6}$）。这一重构同时消除了毛资本开支偏差、单年借债现金流空值（茅台问题迎刃而解）、负转换率外推断层（神州数码问题迎刃而解）与账面净现金漏算。
2. **金融机构单独采用“账面净资产锚定的剩余收益模型（Excess Return / RIM）”**[15, 17, 27]：以当期归属母公司普通股净资产 $B_0$ 为锚（占估值权重的 60%–75%），预测未来 ROE 向长期可持续水平衰减的路径，逐期计算超额股权收益 $(\text{ROE}_t - k_e) B_{t-1}$ 并令账面净资产按清洁盈余 $B_t = B_{t-1}(1 + g_t)$（隐含派息率 $1 - g_t/\text{ROE}_t$）内生积累，彻底杜绝“100% 分红却仍高速增长”的逻辑悖论。

## 9. Open Problems and Future Directions

尽管上述双轨架构能够解决当前引擎中的全部代数不一致问题，面向 A 股全市场自动化落地仍有三项经文献揭示但尚无单一标准答案的开放性问题：

1. **A 股受限货币资金与超额现金的自动化界定边界：** Feltham & Ohlson [16] 与 Damodaran [8] 要求仅将“非经营必需的超额现金”按等额市值加回，但在自动化三张表接口中，受限资金（承兑汇票保证金、保函保证金）、集团财务公司归集资金与日常营运周转必需现金往往混在 `money_cap` 科目内；若全额加回会高估高应付票据企业（如家电、汽车链），通常需扣除按行业收入比例估算的最低营运现金（如营业收入的 2%–5%）或结合附注受限资产字段过滤。
2. **中国市场研发无形资本的行业折旧率标定：** Peters & Taylor [24] 基于美国 BEA 研发折旧率（15%–20%）和 30% SG&A 比例验证了无形资本调整，但在 A 股制造业与硬科技企业中，“研发费用”与生产性试制成本的会计重分类弹性较大，尚缺针对中国准则（CAS）大样本验证的行业级无形资本摊销年限表。
3. **低利率周期下的中国股权风险溢价（ERP）动态锚定：** 当中国 10 年期国债收益率下探至 1.8% 附近时，沿用静态的 5.5% ERP 会使低 $\beta$ 公司的名义股权成本普遍落在 4.5%–6.0% 区间，与 2.5%–3.0% 的永续增长率过于接近，极易触发 Francis et al. [18] 所警示的终值分母爆炸；引入 Gebhardt et al. [31] 式的全市场隐含股权风险溢价（Implied ERP）动态锚定替代静态预设，是提升跨周期估值稳定性的重要方向。

## 10. Conclusion

回到引言提出的三个研究问题，经核验的学术证据给出如下明确结论：

- **针对 RQ1（跨模型恒等与现金流定义）：** Modigliani & Miller [1, 2]、Fernández [6]、Feltham & Ohlson [16] 与 Lundholm & O'Keefe [19] 证明，FCFF、FCFE 与剩余收益模型仅在预计资产负债表、损益表与现金流量表严格遵守清洁盈余守恒（$\text{FCFE}_t = \text{NI}_t - \Delta B_t$）且折现率随内生市场杠杆同步调整时等价。当前引擎采用的“收入 × 净利率 × 固定历史 $(\text{OCF}-\text{GrossCapEx})/\text{NI}$”捷径切断了增长率与净资产扩张之间的跨期纽带，混淆了毛资本开支与净再投资，并使高成长期现金流与终值期现金流发生严重断层。
- **针对 RQ2（增长、再投资与终值收敛）：** Gordon & Shapiro [10]、Miller & Modigliani [11] 与 Damodaran [7] 从理论上锁定了增长率与再投资率、边际资本回报率的耦合关系；Fama & French [21]、Nissim & Penman [22] 与 Chan et al. [23] 从大样本实证上证实企业高增长极难持续、盈利能力以每年约 38% 的速度非线性均值回归、净经营资产增速在 5 年内几乎完全收敛。在多情景设计中同时取单年极值增速、极值利润率并突破折现率下限缩窄 $(r - g)$ 分母，会产生严重的复合高估偏差。
- **针对 RQ3（报表测量误差与折现率不确定性）：** Hribar & Collins [25] 证明资产负债表差分 $\Delta\text{NWC}$ 在并购剥离年存在严重非勾稽误差，同时单期营运资本现金流噪声极大；Feltham & Ohlson [16] 与 Damodaran [8, 27] 揭示了漏算超额净现金、将零负债企业的借款空值误判为缺失、以及对银行套用 100% 现金转换率的系统性失真；Fama & French [26] 与 Levi & Welch [30] 则证明个股股权成本标准误逾 3%/年，应采用日频多步贝叶斯收缩 $\beta$ 并借助剩余收益账面锚降低对终值分母噪声的敏感度。

本综述的核心贡献在于打通了经典估值恒等式与量化代码实现之间的审计链路：指明当前 `quant-lab` 估值模块的问题不在于数据接口缺列，而在于采用外生固定现金转换率的 FCFE 简化公式违背了清洁盈余与竞争均衡衰减原理，并为下一阶段向“企业端内生再投资 FCFF + 剩余收益（RIM）交叉验证”引擎演进提供了完备的学术基准。

## References

[1] F. Modigliani and M. H. Miller, "The Cost of Capital, Corporation Finance and the Theory of Investment," *The American Economic Review*, vol. 48, no. 3, pp. 261–297, 1958.
[2] F. Modigliani and M. H. Miller, "Corporate Income Taxes and the Cost of Capital: A Correction," *The American Economic Review*, vol. 53, no. 3, pp. 433–443, 1963.
[3] S. C. Myers, "Interactions of Corporate Financing and Investment Decisions—Implications for Capital Budgeting," *The Journal of Finance*, vol. 29, no. 1, pp. 1–25, 1974.
[4] J. A. Miles and J. R. Ezzell, "The Weighted Average Cost of Capital, Perfect Capital Markets, and Project Life: A Clarification," *Journal of Financial and Quantitative Analysis*, vol. 15, no. 3, pp. 719–730, 1980.
[5] I. Inselbag and H. Kaufold, "Two DCF Approaches for Valuing Companies under Alternative Financing Strategies (and How to Choose Between Them)," *Journal of Applied Corporate Finance*, vol. 10, no. 1, pp. 114–122, 1997.
[6] P. Fernández, "Valuing companies by cash flow discounting: ten methods and nine theories," *Managerial Finance*, vol. 33, no. 11, pp. 853–876, 2007.
[7] A. Damodaran, *Investment Valuation: Tools and Techniques for Determining the Value of Any Asset*, 3rd ed., John Wiley & Sons, 2012.
[8] A. Damodaran, "Dealing with Cash, Cross Holdings and Other Non-Operating Assets: Approaches and Implications," NYU Stern School of Business Working Paper, 2005.
[9] T. Koller, M. Goedhart, and D. Wessels, *Valuation: Measuring and Managing the Value of Companies*, 7th ed., John Wiley & Sons, 2020.
[10] M. J. Gordon and E. Shapiro, "Capital Equipment Analysis: The Required Rate of Profit," *Management Science*, vol. 3, no. 1, pp. 102–110, 1956.
[11] M. H. Miller and F. Modigliani, "Dividend Policy, Growth, and the Valuation of Shares," *The Journal of Business*, vol. 34, no. 4, pp. 411–433, 1961.
[12] L. P. Jennergren, "Continuing value in firm valuation by the discounted cash flow model," *European Journal of Operational Research*, vol. 185, no. 3, pp. 1548–1563, 2008.
[13] M. D. Bradley and G. A. Jarrell, "Expected Inflation and the Constant-Growth Valuation Model," *Journal of Applied Corporate Finance*, vol. 20, no. 2, pp. 66–78, 2008.
[14] D. Kiechle and N. Lampenius, "Inflation and the Constant Growth Model: Reconciling the Literature," *Abacus*, vol. 48, no. 4, pp. 518–538, 2012.
[15] J. A. Ohlson, "Earnings, Book Values, and Dividends in Equity Valuation," *Contemporary Accounting Research*, vol. 11, no. 2, pp. 661–687, 1995.
[16] G. A. Feltham and J. A. Ohlson, "Valuation and Clean Surplus Accounting for Operating and Financial Activities," *Contemporary Accounting Research*, vol. 11, no. 2, pp. 689–731, 1995.
[17] S. H. Penman and T. Sougiannis, "A Comparison of Dividend, Cash Flow, and Earnings Approaches to Equity Valuation," *Contemporary Accounting Research*, vol. 15, no. 3, pp. 343–383, 1998.
[18] J. Francis, P. Olsson, and D. R. Oswald, "Comparing the Accuracy and Explainability of Dividend, Free Cash Flow, and Abnormal Earnings Equity Value Estimates," *Journal of Accounting Research*, vol. 38, no. 1, pp. 45–70, 2000.
[19] R. Lundholm and T. O'Keefe, "Reconciling Value Estimates from the Discounted Cash Flow Model and the Residual Income Model," *Contemporary Accounting Research*, vol. 18, no. 2, pp. 311–335, 2001.
[20] S. H. Penman, "On Comparing Cash Flow and Accrual Accounting Models for Use in Equity Valuation: A Response to Lundholm and O'Keefe (CAR, Summer 2001)," *Contemporary Accounting Research*, vol. 18, no. 4, pp. 681–692, 2001.
[21] E. F. Fama and K. R. French, "Forecasting Profitability and Earnings," *The Journal of Business*, vol. 73, no. 2, pp. 161–175, 2000.
[22] D. Nissim and S. H. Penman, "Ratio Analysis and Equity Valuation: From Research to Practice," *Review of Accounting Studies*, vol. 6, no. 1, pp. 109–154, 2001.
[23] L. K. C. Chan, J. Karceski, and J. Lakonishok, "The Level and Persistence of Growth Rates," *The Journal of Finance*, vol. 58, no. 2, pp. 643–684, 2003.
[24] R. H. Peters and L. A. Taylor, "Intangible capital and the investment-q relation," *Journal of Financial Economics*, vol. 123, no. 2, pp. 251–272, 2017.
[25] P. Hribar and D. W. Collins, "Errors in Estimating Accruals: Implications for Empirical Research," *Journal of Accounting Research*, vol. 40, no. 1, pp. 105–134, 2002.
[26] E. F. Fama and K. R. French, "Industry costs of equity," *Journal of Financial Economics*, vol. 43, no. 2, pp. 153–193, 1997.
[27] A. Damodaran, "Valuing Financial Service Firms," *Journal of Financial Perspectives*, vol. 1, no. 1, pp. 59–74, 2013.
[28] M. E. Blume, "On the Assessment of Risk," *The Journal of Finance*, vol. 26, no. 1, pp. 1–10, 1971.
[29] O. A. Vasicek, "A Note on Using Cross-Sectional Information in Bayesian Estimation of Security Betas," *The Journal of Finance*, vol. 28, no. 5, pp. 1233–1239, 1973.
[30] Y. Levi and I. Welch, "Best Practice for Cost-of-Capital Estimates," *Journal of Financial and Quantitative Analysis*, vol. 52, no. 2, pp. 427–463, 2017.
[31] W. R. Gebhardt, C. M. C. Lee, and B. Swaminathan, "Toward an Implied Cost of Capital," *Journal of Accounting Research*, vol. 39, no. 1, pp. 135–176, 2001.
