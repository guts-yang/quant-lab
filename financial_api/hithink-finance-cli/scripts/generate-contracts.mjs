import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { format } from 'prettier';
import { createHash } from 'node:crypto';
import { remoteCapabilities } from '../dist/contracts/remote-capabilities.js';
import { localCapabilities } from '../dist/contracts/local-capabilities.js';
import { authCapabilities } from '../dist/contracts/auth-capabilities.js';
import { remoteOutputOptions, tableOutputOptions } from '../dist/contracts/output-options.js';
import { externalize } from '../dist/output/json.js';
import { buildResultContracts, shiftHeadings } from './skill-result-contracts.mjs';

const root = path.resolve(process.argv[2] ?? process.cwd());
async function writeFormatted(file, content, parser) {
  await writeFile(
    file,
    await format(content, {
      parser,
      singleQuote: true,
      trailingComma: 'all',
      printWidth: 100,
    }),
  );
}
await mkdir(path.join(root, 'schemas'), { recursive: true });
const capabilities = [
  ...authCapabilities.map((item) => ({ ...item, source: 'authentication' })),
  ...remoteCapabilities.map(({ id, command, endpoint, method, paging, window }) => ({
    id,
    command,
    endpoint,
    method,
    paging,
    window,
    source: 'remote',
  })),
  ...localCapabilities.map(({ id, command, description }) => ({
    id,
    command,
    description,
    source: 'local',
  })),
].sort((left, right) => left.id.localeCompare(right.id));
const skillCapabilities = [...remoteCapabilities, ...localCapabilities].sort((left, right) =>
  left.id.localeCompare(right.id),
);
await writeFormatted(
  path.join(root, 'schemas', 'capabilities.json'),
  `${JSON.stringify({ schema_version: '1', global_options: externalize(tableOutputOptions), capabilities }, null, 2)}\n`,
  'json',
);
await writeFormatted(
  path.join(root, 'schemas', 'command-envelope.schema.json'),
  `${JSON.stringify(
    {
      $schema: 'https://json-schema.org/draft/2020-12/schema',
      title: 'hithink-finance command envelope',
      oneOf: [
        { properties: { ok: { const: true } }, required: ['ok', 'command', 'data', 'meta'] },
        { properties: { ok: { const: false } }, required: ['ok', 'command', 'error', 'meta'] },
      ],
    },
    null,
    2,
  )}\n`,
  'json',
);

const domainConfigs = {
  shared: {
    identity: 'CLI 认证、配置、输出和生命周期说明。业务意图由主 Skill 的路由表选择。',
    decisions: [
      ['检查 CLI 是否可用或版本', '`hithink-finance version --format json`'],
      ['查看真实能力清单', '`hithink-finance capabilities --format json`'],
      ['查看某个命令参数契约', '`hithink-finance schema <capability-id> --format json`'],
      [
        '首次登录（默认推荐 OAuth）',
        '`hithink-finance auth login --method oauth`；先用 `auth status` 复用当前有效凭据',
      ],
      [
        '显式选择 API Key 登录',
        '先复用统一来源的 Key，缺失时在 https://fuyao.aicubes.cn/admin/ 获取；用 `hithink-finance auth login --method api-key --api-key-stdin --format json` 登录，交互终端使用 `--method api-key` 隐藏输入',
      ],
      ['检查认证状态', '`hithink-finance auth status --format json`'],
      ['查看非敏感配置', '`hithink-finance config show --format json`'],
      ['诊断运行环境', '`hithink-finance doctor --format json`'],
      [
        '同步/修复配套 Skills',
        '`hithink-finance skills status --format json` 或 `hithink-finance skills sync --format json`',
      ],
      [
        '更新 CLI',
        '`hithink-finance update --check --format json` 只检查；确认后用 `hithink-finance update --format json` 更新到最新版',
      ],
      ['预览卸载', '`hithink-finance uninstall --plan --format json`'],
    ],
    boundaries: [
      '用户可以为了便利把 API Key 提供给 Agent 上下文；Agent 不复述，并提示聊天平台可能保留消息记录。不要把 Key 写入命令参数、项目配置、日志、Markdown、Git 或其他可共享内容；本地配置优先 stdin、用户级持久来源或系统凭据库。',
      '不要把 stderr 更新提示、诊断详情或完整大数据结果当作最终答案原样展开。',
    ],
  },
  symbol: {
    identity:
      '标的识别和代码表路由。目标是把自然语言名称、ticker、thscode 或代码表需求变成后续可执行的证券标识。',
    decisions: [
      ['用户给出名称/简称/ticker，需要消歧', '`symbol search`'],
      ['用户要股票或指数代码表/全量目录', '`symbol list --output <file>`，按页保存并核对完整性'],
      ['用户要价格、K 线、快照', '切到 `hithink-finance-market`'],
      ['用户要指数成分或指数行情', '切到 `hithink-finance-index`'],
    ],
    boundaries: [
      '只解决“标的是什么”。不要在本 skill 内回答价格、涨跌幅、财报或策略结论。',
      '名称搜索可能返回多个候选；用于后续精确查询前必须让用户意图或字段证据完成消歧。',
    ],
  },
  market: {
    identity:
      '普通行情和本地行情派生能力。优先使用本地库覆盖的历史/面板能力，必要时走远端同花顺金融数据服务。',
    decisions: [
      [
        '单票历史日线/K 线',
        '`market history`；`--adjust none --source auto` 在日历与行情均覆盖时走本地',
      ],
      [
        '多只 A 股历史 K 线',
        '`market history-batch --thscodes <codes>`；不复权日线可补查本地缺口，每批最多 10 个原始代码',
      ],
      ['实时或分页行情快照', '`market snapshot`'],
      ['集合竞价实时/终态快照', '`market auction-snapshot`'],
      ['集合竞价短期基准', '`market auction-benchmark`'],
      ['交易日历', '`market calendar`'],
      ['复权因子', '`market adjustment-factors`'],
      ['公司行动/除权除息事件', '`market corporate-actions`'],
      ['全市场区间面板/批量研究输入', '`market panel --output <file>`'],
      ['涨跌停池、炸板池、连板、热股、龙虎榜、异动', '切到 `hithink-finance-special-data`'],
    ],
    boundaries: [
      '不提供投资建议、买卖判断或收益承诺；只返回数据或中立统计。',
      '全市场、长区间、多标的结果必须落盘，只汇报路径、行数和关键元信息。',
    ],
  },
  'special-data': {
    identity: '特色榜单和事件型数据入口。强调窗口约束和榜单口径，不替代普通行情或财报。',
    decisions: [
      ['今日异动列表/异动标签', '`special anomaly-list`，仅今日'],
      ['最多 50 只股票的今日异动原因', '`special anomaly-stock`，仅今日'],
      ['涨停池分页', '`special limit-up-pool`'],
      ['跌停池分页', '`special limit-down-pool`'],
      ['炸板池分页', '`special limit-break-pool`'],
      ['连板天梯', '`special limit-up-ladder`'],
      ['飙升榜', '`special skyrocket`'],
      ['当前热股榜', '`special hot-stock`'],
      ['历史热股榜', '`special hot-stock-history`'],
      ['单股热度趋势', '`special hot-stock-trend`'],
      ['龙虎榜/机构/游资', '`special dragon-tiger`'],
      ['市场涨停汇总与连板统计', '`special limit-up-statistics`'],
      ['单股龙虎榜机构金额', '`special dragon-tiger-stock-institution`'],
      [
        '营业部经典战绩与历史记录',
        '`special dragon-tiger-department-classic-record` 或 `special dragon-tiger-department-history`',
      ],
      ['严重异动与重点监控', '`special abnormal-monitor`'],
      [
        '集合竞价机会与可选日期',
        '`special auction-opportunities` 与 `special auction-opportunity-dates`',
      ],
    ],
    boundaries: [
      'today-only 能力不能补历史；用户要历史时说明边界并选择有历史窗口的命令。',
      '榜单热度不是投资建议，不要扩写成推荐或确定性原因。',
    ],
  },
  news: {
    identity: '资讯查询入口。保留正文 HTML、链接、字符串标识、空值与原有顺序。',
    decisions: [
      [
        '已知资讯标识的正文',
        '`news article-detail --client-type WEB --encoded-seq <id>`，`<id>` 取 `encoded_url` 末段去掉 `.shtml`',
      ],
      ['栏目快讯', '`news flash-list --tag-id 21103 --seq 0`'],
      [
        '刷新快讯',
        '`news flash-refresh --tag-id 21103 --seq <seq> --create-time-ms <ms>`，取同一条最新已知记录',
      ],
      ['个股公告列表', '`news notice-list --thscode 300033.SZ --ctime 0`'],
      ['公告详情与结构化解读', '`news notice-detail --seq <seq-from-notice-list>`'],
      ['热门深度专题', '`news topic-hot-list`'],
      ['日期范围异动解读', '`news anomaly-analysis --begin-date <date> --end-date <date>`'],
      ['个股分时新闻', '`news stock-timeline-list --thscode 300033.SZ --offset first`'],
    ],
    boundaries: [
      '资讯详情的 `encoded_seq` 取快讯 `encoded_url` 的末段，去掉 `.shtml` 后传入。',
      '快讯翻历史使用上一页末条 seq，空 items 时结束；seq 使用字符串。',
      '公告详情使用公告列表的 items[].seq；公告原文通过列表中的 pc_url 打开。',
    ],
  },
  ipo: {
    identity: '新股资料与发行阶段查询入口。区分沪深、北交所和港股；港股发行标识来自日历。',
    decisions: [
      [
        'A 股发行、可申购或待上市新股',
        '`ipo a-share-calendar --market sh_sz|bj --status upcoming|subscribable|awaiting_listing`',
      ],
      ['港股递表记录', '`ipo hk-applications`'],
      ['港股认购或待上市日历', '`ipo hk-calendar`'],
      ['港股发行价格、每手股数和入场费', '`ipo hk-issue-detail --issue-code <id>`'],
    ],
    boundaries: [
      '发行资料不提供申购、交易或投资建议。',
      '发行记录标识与正式证券代码分别使用，不补造 thscode。',
    ],
  },
  financials: {
    identity: 'A 股财务报表和指标入口。把报告期、时间窗口和 limit 约束转成稳定命令。',
    decisions: [
      ['利润表/收入成本利润项目', '`financials income`'],
      ['资产负债结构', '`financials balance-sheet`'],
      ['现金流量项目', '`financials cash-flow`'],
      [
        '多只股票的三大财务报表',
        '`financials income-batch`、`balance-sheet-batch` 或 `cash-flow-batch`；每批最多 10 个原始代码',
      ],
      ['单个报告期的财务指标', '`financials indicators`'],
      ['用户问价格或涨跌', '切到 `hithink-finance-market`'],
    ],
    boundaries: [
      '财务报表窗口最多 10 年；超过时拆分不重叠窗口并合并去重。',
      '`--limit` 与 `--start-ms/--end-ms` 互斥；不要同时传。',
    ],
  },
  index: {
    identity: '指数目录、指数成分和指数行情入口。只处理指数对象及其成分关系。',
    decisions: [
      ['找概念/行业/地域/特色指数目录', '`index catalog`'],
      ['查某个指数成分股', '`index constituents`'],
      ['查指数实时快照', '`index snapshot`'],
      ['查指数历史日线', '`index history`'],
      ['多只指数历史日线', '`index history-batch --thscodes <codes>`；每批最多 10 个原始代码'],
      ['查个股历史/快照', '切到 `hithink-finance-market`'],
    ],
    boundaries: [
      '指数代码通常是 `000000.SH/SZ/BJ/TI` 形式；不要把 A 股股票 thscode 当指数代码。',
      '成分股结果是指数成员关系，不等于用户的投资组合或推荐清单。',
    ],
  },
  fund: {
    identity:
      '基金资料、机构与经理、财务、业绩、披露和场内行情入口。根据基金类型、标识来源与市场形态选择稳定命令。',
    decisions: [
      ['基金档案', '`fund profile`'],
      ['基金持仓', '`fund holdings`'],
      ['基金净值', '`fund nav`'],
      ['最新单位净值与复权净值（最多 20 只）', '`fund nav-snapshot --thscodes <codes>`'],
      ['基金区间收益与回撤（单只或批量）', '`fund returns`、`fund drawdowns`'],
      ['基金持有人结构', '`fund holders`'],
      [
        '基金在线回测',
        '先用 `fund backtest-indicators` 获取指标规则，再调用 `fund backtest-result`',
      ],
      ['基金画线/表格指标', '`fund indicators-line` / `fund indicators-table`'],
      ['QDII 额度汇总/列表', '`fund quota-summary` / `fund quota-list`'],
      ['基金公司详情', '`fund company-detail`'],
      [
        '基金经理资料/经历/业绩/风格',
        '`fund manager-detail/manager-experience/manager-performance/manager-style`',
      ],
      [
        '基金财务指标/利润表/资产负债表',
        '`fund financial-indicators/income-statements/balance-sheets`',
      ],
      ['基金诊断', '`fund diagnostics`'],
      ['基金资讯', '`fund news`'],
      ['在售或待售基金', '`fund offerings`'],
      ['历史股票/债券持仓', '先用对应 `report-dates`，再调用 `stock-history` 或 `bond-history`'],
      ['ETF/LOF 快照', '`fund snapshot`'],
      ['ETF 历史日线', '`fund history`'],
      [
        '多只场内基金行情',
        '`fund snapshot --thscode <CSV>` 最多 100 个原始代码；`fund history-batch` 最多 10 个',
      ],
      ['基金代码或名称搜索', '切到 `hithink-finance-symbol`'],
    ],
    boundaries: [
      '基金详情按单个 `thscode` 定位；场内快照使用原 `--thscode` 接收最多 100 个原始代码的 CSV，并返回平铺报价。',
      '复杂对象和数组参数使用 JSON 字符串；绝对时间使用 Unix 毫秒，动态字段与局部空值保持原义。',
      '`fund snapshot` 只支持 ETF/LOF；`fund history` 只支持 ETF、固定 `1d` 且窗口最多 5 年。',
      '基金数据不是投资建议，不要据此扩写买卖或收益承诺。',
    ],
  },
  futures: {
    identity: '期货公开资料和行情入口。按完整 thscode、品种与日期语义选择稳定命令。',
    decisions: [
      ['期货品种', '`futures varieties`'],
      ['合约详情', '`futures contract-detail`'],
      ['品种或公司持仓', '`futures variety-positions` / `futures company-variety-positions`'],
      ['合约持仓', '`futures contract-positions` / `futures contract-position-history`'],
      [
        '仓单或基差',
        '`futures warehouse-receipts` / `futures latest-basis` / `futures basis-history`',
      ],
      ['交易日程', '`futures trading-schedule`'],
      ['分时或日 K', '`futures intraday` / `futures daily`'],
    ],
    boundaries: [
      '使用完整期货 thscode；品种代码必须大写并与合约匹配。',
      '历史持仓开始日在调用日前一年内；daily 的 start/end 必须成对提供。',
      '金融数值与日期允许 null，合法无数据数组保留为空数组。',
    ],
  },
  options: {
    identity: '期权公开资料和行情入口。按完整 thscode 和固定行情参数查询。',
    decisions: [
      ['期权品种', '`options varieties`'],
      ['合约详情', '`options contract-detail`'],
      ['分时或日 K', '`options intraday` / `options daily`'],
    ],
    boundaries: [
      '分时 session 仅为 pre_market、intraday 或 post_market。',
      '日 K 周期固定 1d；start/end 必须成对提供。',
      '金融数值与日期允许 null，未知期权枚举保留原始编码。',
    ],
  },
  valuation: {
    identity:
      'A 股当前估值快照入口。按用户给出的股票代码批量返回服务端口径的估值指标，不自行补算或扩展指标。',
    decisions: [
      ['查询一只或多只 A 股当前估值', '`valuation snapshot --thscodes <codes>`'],
      ['用户给出名称或简称而非 thscode', '先切到 `hithink-finance-symbol` 完成消歧'],
      ['用户要价格、涨跌或 K 线', '切到 `hithink-finance-market`'],
      ['用户要历史估值或 ROE', '说明当前能力不支持，不得用其他字段臆算替代'],
    ],
    boundaries: [
      '`--thscodes` 最多接受 100 个原始逗号分隔 token；空 token 或非 A 股代码会被拒绝。',
      '代码会转为大写并按首次出现顺序去重；估值字段允许为空或为负数，不要擅自过滤。',
      '估值数据不是投资建议，不要据此扩写买卖、目标价或收益承诺。',
    ],
  },
  data: {
    identity:
      '本地数据生命周期和 SQL 入口。负责让数据可用、可校验、可导出，而不是解释所有研究结论。',
    decisions: [
      ['首次建库或从 dump 导入', '`data init`'],
      ['增量/重新同步本地数据', '`data sync`'],
      ['查看库路径和 schema', '`data status`'],
      ['质量校验', '`data validate`'],
      ['迁移计划或应用', '`data migrate`'],
      ['重建复权等派生数据', '`data repair`'],
      ['清理下载缓存', '`data clean`'],
      ['删除本地库', '`data remove --plan` 先预览'],
      ['查看表/视图', '`db describe`'],
      ['只读 SQL 查询', '`db query --sql <sql>`'],
      ['大结果导出', '`db export --sql <sql> --output <file>`'],
    ],
    boundaries: [
      'SQL 必须只读；写入、DDL、删除或外部副作用不属于 `db query`。',
      '删除数据库或清除数据前先用 plan/状态输出让用户确认，真正删除需要显式 `--yes`。',
      '`data init` / `data sync` 下载阶段可立即取消；数据库导入提交后会先完成复权、元数据和质量一致性收尾，再报告取消。',
      '需要限制本地资源时使用 `HITHINK_FINANCE_DUCKDB_THREADS` / `HITHINK_FINANCE_DUCKDB_MEMORY_LIMIT`；`DATA_LOCK_OPEN_FAILED` 应检查状态目录权限和存储。',
      '查询结果很多时用 `db export --output <file>`，不要回显全表。',
    ],
  },
  research: {
    identity:
      '研究工作流路由。它不拥有独立 `research` 命令，而是指导 Agent 组合 data、db 和 market panel 产出可复现数据证据。',
    decisions: [
      [
        '用户要构造研究样本/面板',
        '先按 research-workflow 确认库文件与迁移计划，再校验质量、窗口和样本后导出',
      ],
      ['用户要 SQL 统计或因子分布', '用 `db query` 小结果或 `db export` 大结果'],
      ['用户要解释数据缺口', '先 `data validate`，必要时 `data sync` 或 `data repair`'],
      ['用户要实时快照或最新榜单', '切到对应业务说明，不在 research 中直接取数'],
      ['用户要投资建议/策略推荐', '拒绝给出建议，可提供中立数据分析边界'],
    ],
    boundaries: [
      '只做描述性、可复现、数据来源明确的研究辅助；不要生成买入/卖出/持有建议。',
      '必须保留查询 SQL、输入文件路径、输出路径、行数和时间窗口，便于复核。',
    ],
  },
};

const domainOrder = [
  'shared',
  'news',
  'symbol',
  'market',
  'special-data',
  'ipo',
  'financials',
  'index',
  'fund',
  'futures',
  'options',
  'valuation',
  'data',
  'research',
];

const localCommandDetails = {
  'market.snapshot': { exampleArgs: '--thscodes 600519.SH,000001.SZ --output quotes.json' },
  'index.snapshot': { exampleArgs: '--thscodes 000300.SH,399001.SZ --output indexes.json' },
  'special.anomaly-stock': { exampleArgs: '--thscodes 600519.SH,000001.SZ' },
  'valuation.snapshot': { exampleArgs: '--thscodes 600519.SH,000001.SZ' },
  'fund.snapshot': {
    exampleArgs: '--thscode 510300.SH,159915.SZ',
    preconditions: [
      '--thscode 接收最多 100 个原始代码的 CSV，仅支持 ETF/LOF；保留服务实际返回的平铺报价及省略行为。',
    ],
  },

  'fund.backtest-result': {
    exampleArgs: `--thscode 000001.OF --buy-conditions '{"indicator_code":"rsi_pct","operator":">","value":0.5}' --sell-conditions '{"indicator_code":"rsi_pct","operator":"<","value":0.3}' --buy-frequency-type WEEKLY --max-buy-times 5 --per-buy-amount 100 --output fund-backtest.json`,
    preconditions: [
      '先运行 fund backtest-indicators，按 indicator_code、support_operation、value_kind、unit 与 state_rules 核对用户指定的回测条件。示例仅用于说明参数结构，实际规则由用户给定。',
    ],
  },
  'market.history': {
    preconditions: [
      '`--adjust none --source auto` 在交易日历和本地日线均覆盖时使用 DuckDB，否则整段查询远端。当前复权日线由远端计算。',
      '`--source local` 全程只读本地。缺少日历、标的或行情覆盖时返回 `DATA_INITIALIZATION_REQUIRED`，已确认的无交易日区间返回空列表。',
      '本地单标的结果的 `data` 为 DuckDB 记录数组，远端结果的记录位于 `data.item`。',
    ],
  },
  'market.history-batch': {
    preconditions: [
      '`--interval 1d --adjust none --source auto` 优先读取已确认的本地行情，并按标的和日期补查缺口。看 `meta.source` 确认实际来源，混合结果为 `mixed`。',
      '`--source local` 要求全部标的有本地覆盖，全程只读本地。周线、月线和复权行情由远端计算。',
    ],
    errors: ['补查失败返回整体错误。有效标的的空组仍保留。'],
  },
  'fund.indicators-line': {
    exampleArgs: `--indexes '[{"thscodes":["000001.OF"],"index_info":[{"index_id":"rsi_pct"}]}]' --time-range '{"time_type":"DAY_1","start":1788192000000,"end":1788796800000}'`,
    preconditions: [
      '每组 indexes 包含 thscodes 和 index_info；每个 index_info 元素包含 index_id。time_range 必须包含 time_type，绝对时间使用 Unix 毫秒。',
    ],
    errors: [
      '缺少嵌套字段时按错误中的 JSON 路径修正。指标 ID 与时间类型沿用已知契约或实际返回，不猜枚举。',
    ],
  },
  'fund.indicators-table': {
    exampleArgs: `--code-selectors '{"include":[{"type":"fund_code","thscodes":["000001.OF"]}]}' --indexes '[{"index_id":"maxDrawDownWeek"}]' --page-info '{"page_begin":0,"page_size":20,"code_begin":0,"code_page_size":20}' --output fund-indicators.json`,
    preconditions: [
      '已知基金集合用 code_selectors.include 的 fund_code + thscodes 显式选择；indexes 每项包含 index_id，排序 sort 每项包含 idx 与 type。',
    ],
    errors: [
      '核对响应 data.data 的唯一 thscode 数与 data.total；改变 page_info 后没有新增主键时停止，不把重复页当新增数据。已知代码可显式分批；未确认全集时报告已取得范围。',
    ],
  },
  'fund.returns': {
    exampleArgs: '--thscodes 510300.SH,158001.SZ',
    preconditions: [
      '优先用 `--thscodes` 一次查询最多 20 个原始代码；单查也可用 `--thscode`，两者互斥。',
    ],
  },
  'fund.drawdowns': {
    exampleArgs: '--thscodes 510300.SH,158001.SZ',
    preconditions: [
      '优先用 `--thscodes` 一次查询最多 20 个原始代码；单查也可用 `--thscode`，两者互斥。',
    ],
  },
  'fund.nav-snapshot': { exampleArgs: '--thscodes 510300.SH,158001.SZ' },
  'fund.quota-list': {
    exampleArgs: `--tab '["nazhi100"]' --buy true --output fund-quota.json`,
    preconditions: ['tab 为类别字符串数组；示例类别来自现有契约，其他类别须有已知取值依据。'],
  },
  'data.init': {
    exampleArgs: '--kline <kline.parquet> --events <events.parquet>',
    preconditions: [
      '本地文件导入必须同时提供 `--kline` 和 `--events`。',
      '远端全量初始化包含下载、导入和复权重建；使用可等待全部子进程的前台执行器，超时不少于 15 分钟。下载完成不表示命令已结束或数据库已解锁。',
      '仅在退出码 0 且 JSON 信封 `ok=true` 后，才对同一 `--db` 继续状态、行情或 SQL 查询。',
    ],
    parameters: [
      '`--kline <path>` 与 `--events <path>` 成对出现；可选 `--symbols <path>`。',
      '省略本地文件时从远端 Market Dump 初始化，使用当前全局凭据或本次显式 `--api-key-stdin`。',
    ],
    errors: [
      '只给 `--kline` 或只给 `--events` 会失败；两者必须成对。',
      '执行器超时或非零退出时，检查锁文件或错误中的存活 PID；PID 仍存活则继续等待，不得在该 DB 上继续执行或删除活锁。用户明确取消时才终止对应进程。',
    ],
  },
  'data.sync': {
    preconditions: [
      '命令会持有数据锁，避免并发写库。',
      '同步会尝试保存独立交易日历供本地日线校验。日历服务暂不可用时保留上次有效覆盖。',
    ],
    parameters: ['使用全局 `--db` 指定库路径；默认路径来自平台数据目录。'],
    errors: [],
  },
  'data.status': {
    preconditions: [
      '查看库路径和 schema 版本；该命令可创建缺失数据库，严格只读任务须先用文件系统确认目标存在。',
    ],
    parameters: ['可用全局 `--db <path>` 指定库。'],
    errors: ['schema 过新时升级 CLI；schema 过旧时看 `data migrate`。'],
  },
  'data.validate': {
    preconditions: [
      '质量检查会先应用普通迁移。严格只读研究须先确认目标文件存在，并用 data migrate 的默认计划确认 versions 为空。',
    ],
    parameters: ['可用全局 `--db <path>` 指定库。'],
    errors: [
      '退出码 0 且外层 ok=true 表示检查执行成功；质量通过还要求 data.ok=true。data.issues 非空时按 code/count 报告问题。',
      '空库也可能质量通过；研究前另核对目标窗口、样本和行数。',
    ],
  },
  'data.repair': {
    preconditions: ['用于重建派生复权因子等本地派生数据。'],
    parameters: ['可用全局 `--db <path>` 指定库。'],
    errors: ['修复前后建议跑 `data validate` 复核。'],
  },
  'data.migrate': {
    exampleArgs: '',
    preconditions: ['默认只输出迁移计划；应用迁移前让用户确认。'],
    parameters: ['`--apply` 应用迁移；重型迁移需要 `--allow-heavy`。'],
    errors: ['看到重型迁移提示时不要自动加 `--allow-heavy`。'],
  },
  'data.clean': {
    preconditions: ['只清理 CLI 管理的下载缓存，不删除数据库。'],
    parameters: ['当前实现清理 cache；仍使用 `--format json` 读取结果。'],
    errors: ['不要把 cache 清理当作数据库删除。'],
  },
  'data.remove': {
    exampleArgs: '--plan',
    preconditions: ['高风险操作；先运行 `--plan` 报告路径和大小。'],
    parameters: ['真正删除需要全局 `--yes`；可用全局 `--db <path>` 指定目标。'],
    errors: ['没有用户明确确认时不要追加 `--yes`。'],
  },
  'db.describe': {
    preconditions: [
      '查询表和视图清单，并应用普通迁移；严格只读研究使用 db query 查询 information_schema。',
    ],
    parameters: ['可用全局 `--db <path>` 指定库。'],
    errors: ['如果库不存在或 schema 不兼容，先处理 `data status|migrate`。'],
  },
  'db.query': {
    exampleArgs: '--sql "<readonly sql>"',
    preconditions: [
      '只读打开已存在的数据库，小结果才可直接读取 JSON。数据库被占用时等待维护完成后再查。',
    ],
    parameters: ['必填 `--sql <sql>`；大结果改用 `db export`。'],
    errors: ['不要执行写入、DDL、删除、外部函数或会改变状态的 SQL。'],
  },
  'db.export': {
    exampleArgs: '--sql "<readonly sql>" --output <result.parquet> --file-format parquet',
    preconditions: ['用于大结果或下游 pandas/notebook 消费。'],
    parameters: ['必填 `--sql <sql>` 和 `--output <path>`；`--file-format ndjson|csv|parquet`。'],
    errors: ['导出后只汇报路径、格式、行数，不回显文件内容。'],
  },
  'market.panel': {
    exampleArgs:
      '--start <YYYY-MM-DD> --end <YYYY-MM-DD> --output <panel.parquet> --file-format parquet',
    preconditions: ['需要本地库覆盖请求窗口；适合作为研究样本输入。'],
    parameters: ['必填 `--start YYYY-MM-DD --end YYYY-MM-DD --output <path>`；默认 parquet。'],
    errors: ['日期必须是 `YYYY-MM-DD`；大面板永远落盘。'],
  },
  'market.adjustment-factors': {
    exampleArgs: '--thscode <code> --start <YYYY-MM-DD> --end <YYYY-MM-DD>',
    preconditions: ['查询本地日级复权因子；需要本地库。'],
    parameters: ['必填 `--thscode <code>`；可选 `--start` / `--end`。'],
    errors: ['日期必须是 `YYYY-MM-DD`；没有本地库先走 `data init|sync`。'],
  },
};

const sharedReferenceFiles = {
  'query-worker.md': `# 本地查询 worker

现有远端命令默认透明复用当前系统用户、构建和环境的本地 worker。首次按需启动，后续命令复用模块与 HTTP 连接，空闲约 120 秒退出。每条请求重新读取配置和凭据。帮助、认证、维护和数据库命令在前台执行。market history 和 market history-batch 显式使用 --source remote 时可复用 worker。

\`\`\`bash
hithink-finance worker status --format json
hithink-finance worker stop --format json
\`\`\`

status只读、不启动worker、不联网。state=running表示可连接；absent表示没有当前兼容实例；starting/unreachable/unavailable的running=null表示尚未确认；stopping等待现有任务完成。stop作用于当前兼容实例。进程环境HITHINK_FINANCE_NO_WORKER=1使用普通路径。

CA/OpenSSL等相对进程路径按调用目录解析；自定义Node加载器等目录敏感配置按目录隔离。依赖声明与shrinkwrap参与构建标识；修改依赖后运行npm run build，使旧worker与新构建隔离。

启动/握手失败且任务未发送时使用普通路径。发送后断线返回WORKER_RESULT_UNKNOWN，不自动重放，应检查输出文件后明确重试。WORKER_BUSY表示队列满或正在停止。请求期限包含排队，Ctrl+C取消当前任务。CLI_BUILD_NOT_READY表示本地构建未完成，应先成功运行npm run build。
`,
  'global-rules.md': `# 全局规则

## 公共执行与输出

执行前的通用规则集中在[主入口](../SKILL.md#执行规则)。已知命令直接读取对应文档，领域说明仅在选择能力或核对领域约束时使用。同版本、同会话已读取的参数契约可以复用。
- 远端取数逐命令透明复用本地worker，空闲约120秒退出；认证、维护和数据库命令在前台。状态/停止/普通路径及不确定结果处理见 [本地查询worker](query-worker.md)。
- 默认 auto 在终端显示按宽度排版的表格，管道输出紧凑 JSON 信封；机器读取显式使用 \`--format json\`（两空格缩进）或 \`--format ndjson\`（每次命令一个单行信封，数组保留在 data 内）。
- \`--format table\` 使用业务默认列、数值右对齐和宽屏/窄屏布局；数据列表默认预览20条，\`--max-rows N\` 控制预览（0为本次全部），\`--columns a,b\` 按原始字段选列（\`*\`为全部）。这些选项仅影响终端表格；JSON/NDJSON和导出保持完整。
- \`--output <path>\` 只用于声明该参数的命令。远端默认保存完整紧凑JSON信封；\`--file-format ndjson|csv\` 将本次结果逐行导出，stdout报告路径/格式/数量。一次命令不自动翻页。CSV空值为空单元格、嵌套值为JSON字符串；NDJSON保留类型和嵌套结构。db export/market panel仍按各自文件格式契约执行。

## 输出契约

- 参数校验失败先按 error.hint 修正；认证异常按[认证与配置](auth-and-config.md)恢复。复杂 JSON 参数作为一个字符串传入，优先使用执行器参数数组；STDIN 不能同时供 API Key 和代码列表使用。
- \`auth status\` 用退出码表达连接状态：已连接退出 0，未连接退出 3；两者均在 stdout 返回 \`ok=true\`，读取 \`data.connected\`。读取或存储失败时，从 stderr 的 \`ok=false\` 信封读取 \`error\`。
- 命令执行成功以进程退出码 0 和 \`ok: true\` 为准；业务验收还应检查命令结果，例如质量检查的 \`data.ok\`、目标窗口、样本和行数。
- 错误以非 0 退出码和 \`ok: false\` 为准；读取 \`error.code\`、\`error.category\`、\`error.hint\`。
- 需要诊断时使用 \`--debug\`；已脱敏的 request ID 与堆栈位于 \`meta.diagnostics\`，非预期内部错误的预填问题链接位于 \`error.report_url\`。
- 账户限额触发时，CLI 保留服务端提示，返回 \`FUYAO_4001\`。秒限时降低请求频率；日限时 \`retryable=false\`，请停止自动重试，明日再试。其他 HTTP 429/502/503/504 按通用 HTTP 错误处理。
- 不要按上游旧格式 \`code == 0\` 判断成功。

## 大结果纪律

- 全市场、分页、长区间、多 ticker 数据不得回显完整内容。
- 远端大结果用该命令自己的 \`--output <path>\`，stdout 只保留路径/count 摘要。
- 本地大结果用 \`db export --output <path>\` 或 \`market panel --output <path>\`。
- 最终回答只报告输出路径、行数、时间窗口、命令摘要和必要字段名。
- 下游需要数据时让 pandas/notebook/脚本读取落盘文件。
`,
  'auth-and-config.md':
    '# 认证和配置\n\nCLI 默认推荐 OAuth。先运行 `auth status --format json` 复用当前有效凭据；首次登录使用 `auth login --method oauth`。已连接时沿用当前方式，OAuth 失效时重新授权；用户明确选择 API Key 时使用对应的登录与配置流程。\n\n同一系统用户的终端、Agent 与各安装副本共享一套认证状态。分别保存 OAuth 和 API Key，当前只启用一种；成功登录保存并启用新凭据。\n\n## 命令\n\n```bash\nhithink-finance auth status --format json\nhithink-finance auth login --method oauth\nhithink-finance auth login --method api-key --api-key-stdin --format json\nhithink-finance auth use api-key\nhithink-finance auth use oauth\nhithink-finance auth logout\nhithink-finance auth logout --all\nhithink-finance config show --format json\n```\n\n- 用户选择 API Key 时，在 https://fuyao.aicubes.cn/admin/ 获取。交互隐藏输入使用 `auth login --method api-key`。新 Key 远端验证成功后才保存；`--replace` 继续接受。\n- OAuth 登录默认连接生产认证服务。WorkBuddy 使用 `auth login --method oauth --no-browser` 配合 `authWaitForExit: true`，就绪后输出裸 HTTPS URL，宿主打开浏览器，等待 CLI 完成授权、验证及保存后检查 status。前台取消或父进程断开时清理本次授权；需要就绪即返回的其他调用方可使用 `--background`，后台任务允许父进程主动断开。\n- `auth status` 展示连接状态、当前方式及可用凭据；`--debug` 提供附加诊断。状态检查不联网、不导入环境变量、不创建文件或刷新令牌。`connected` 表示本地存在可使用或可安全续期的当前凭据，不代表实时远端验权。\n- 业务命令显式 `--api-key-stdin` 仅覆盖本次请求，不要求持久存储可用。隐藏的兼容 `--api-key <value>` 会发出弃用警告。\n- `HITHINK_FINANCE_API_KEY` 仅在首次初始化且没有已存旧 Key 时导入一次；后续改变环境变量或退出均不自动导入。需要更新时使用登录命令。\n- 普通业务首次初始化自动迁移旧 default Key 或唯一条目。OAuth 登录初始化不探测旧系统凭据库；其后需要导入旧 Key，或遇多候选/旧非默认 profile，使用 `auth migrate --legacy-profile <name>` 一次性选择，再移除旧 profile 设置。\n- `auth status` 已连接时退出 0，未连接时退出 3；stdout 保留 `ok=true` 状态信封，读取 `data.connected`。状态检查只读本地凭据。\n- OAuth 失败保持当前选择。权限错误不刷新；刷新结果未知时不重复发送旧 RT，仍有效 AT 可继续使用，到期后重新登录。\n- 凭据根使用 OS 用户主目录 `.hithink-finance/auth/production/`，与 npm 安装及数据配置路径独立。统一采用操作系统私有权限保护的明文凭据文件。macOS/Linux 兼容合法 root 和可搜索目录，管理员写入用户目录后保留普通用户的访问能力。Windows 兼容合法的系统、管理员和继承权限；后台登录的存储故障保留本地存储错误分类。存储诊断使用 `auth status --debug --format json`。\n- `logout` 清当前凭据，`--all` 清两类凭据。OAuth 本地退出先提交，远端撤销失败会明确报告；已签名下载链接按自身期限失效。\n- Agent 从用户级 `credentials.env` 读取 Key 时，通过 stdin 显式登录或仅用于本次请求。不要把 Key、Token、授权码或完整授权 URL 写入日志、Markdown、Git 或对话。\n- 共享安装副本须升级到支持全局格式的版本。认证目录需位于可靠本地文件系统。\n\n- 旧格式使用 `auth migrate` 一次迁入；迁移后正常请求只访问文件，旧安装副本须一起升级。运行中的旧登录/刷新须结束后再迁移。\n\n## 错误与恢复\n\n- `AUTH_LOGIN_REQUIRED`：为当前方式重新登录。\n- `AUTH_MIGRATION_REQUIRED`：运行 `auth migrate`；多份旧条目使用 `--legacy-profile` 明确选择。\n- `AUTH_REFRESH_IN_PROGRESS`：稍后重试；`AUTH_REFRESH_UNCERTAIN`：有效 AT 到期后重新登录。\n- `AUTH_CREDENTIAL_STORE_UNAVAILABLE`：旧凭据迁入时解锁原存储；`AUTH_STORAGE_PERMISSIONS`：修复凭据文件权限。显式 Key 仍可用于本次业务请求。\n- `AUTH_REVOCATION_INCOMPLETE`：本地已退出，远端撤销未确认。\n- `CLI_MISSING_ARGUMENT`：非交互 Key 登录使用 `--api-key-stdin`。\n- `CLI_CONFLICTING_ARGUMENTS`：选择一种认证方式和一种 Key 输入。\n- `CLI_STDIN_TOO_LARGE`：API Key 输入上限 16 KiB，批量代码上限 1 MiB。\n- `CONFIG_NOT_FOUND`：修正显式配置路径或移除无效设置。\n',
  'lifecycle.md': `# 生命周期命令

## 命令

\`\`\`bash
hithink-finance version --format json
hithink-finance doctor --format json
hithink-finance update --check --format json
hithink-finance update --format json
hithink-finance update --repair --format json
hithink-finance update --target-version <version> --format json
hithink-finance uninstall --plan --format json
\`\`\`

## 参数选择策略

- \`update --check\` 只检查版本；确认后直接运行 \`update\` 更新到 npm latest。
- \`update --target-version <version>\` 安装指定版本，可用于升级或回滚；\`update --repair\` 仅重新安装当前版本。
- \`--check\`、\`--repair\` 与 \`--target-version\` 互斥，不要组合使用。
- 卸载先 \`uninstall --plan\`，真实清理按计划和用户确认执行。
- Skills、更新和卸载响应取消并具有执行时限；超时返回 \`CLI_CHILD_TIMEOUT\`，SIGINT/SIGTERM 的退出码为 130/143。
- 直接 \`npm uninstall -g\` 不可靠清理 Agent Skill 目录；需要先运行 \`hithink-finance uninstall --yes\` 或 \`hithink-finance skills remove\`。
- 诊断输出包括版本、配置路径、认证来源（不含密钥）、DuckDB、数据库文件、数据锁和包内 Skills manifest；不要把它当业务数据。

## 常见错误

- 普通命令可能在完成后向 stderr 输出更新提示；不要把它混入业务数据。
- 不要因为更新提示中断取数、翻页或导出流程；需要升级时先运行 \`update --check\`，获得用户确认后再运行 \`update\`。
- \`update\` 会同步查询 npm latest 并安装对应的精确版本；查询失败时可检查 npm registry，或改用 \`--target-version <version>\`。
- \`--target-version\` 只接受合法 SemVer 版本号；更新、回滚或修复后仍须用 \`hithink-finance version --format json\` 复核实际生效版本。
`,
  'skills-management.md':
    '# Skills 管理\n\n全局 npm 安装的 postinstall 默认只将一个 `hithink-finance-cli` Skill 链接到用户的 `~/.agents/skills` 和 `~/.workbuddy/skills`。各 Agent 共用 CLI 用户数据目录中的一份内容，Windows 使用 junction，其他系统使用目录 symlink。\n\n## 检查、绑定和更新\n\n```bash\nhithink-finance skills status --format json\nhithink-finance skills sync --repair --format json\nhithink-finance skills sync --agent claude-code --format json\nhithink-finance skills sync --agent dsh --directory <absolute-path> --format json\n```\n\n- 显式目标追加到保存的绑定中，升级继续更新默认及已绑定目标，不检测和添加其他客户端。\n- 先核对宿主实际的 Skills 发现目录；自定义位置通过一个具体目标与 `--directory` 的绝对路径保存。DSH 未覆盖时使用 `$DSH_HOME/skills`，缺省为 `~/.dsh/skills`。\n- 安装前可设置 `HITHINK_FINANCE_SKILLS_AGENTS` 为逗号分隔的具体目标名称，追加所需绑定。`universal` 代表 `~/.agents/skills`。\n- `status` 校验包内 manifest、共享内容和逐目标链接；`ready` 表示文件有效，客户端可能仍需刷新或新建会话。\n- 目录冲突、链接权限或客户端发现异常会报告具体目标；确认目标目录后修复，不覆盖用户占用路径。\n\n## 旧版迁移与移除\n\n首次跨新版升级会清理可验证归属的旧 CLI Skills，切换到两个默认入口并提示重新绑定其他 Agent。用户修改过的副本和未知内容保留并报告冲突；修复后再次 `sync` 完成剩余迁移。迁移只执行一次，之后不会重置绑定。用户此前禁用的同步状态继续保留。\n\n```bash\nhithink-finance skills remove --agent workbuddy --format json\nhithink-finance skills remove --format json\n```\n\n移除单一目标会保存排除状态，升级不恢复；显式绑定该目标可重新启用。移除全部会禁用自动安装，手动 `sync` 才重新启用。npm 使用 `--ignore-scripts` 时，安装后手动执行 `skills sync --repair`。卸载前使用 CLI `uninstall --yes` 或 `skills remove` 清理托管链接。\n',
};

const batchPairs = [
  ['market.history', 'market.history-batch'],
  ['index.history', 'index.history-batch'],
  ['fund.history', 'fund.history-batch'],
  ['financials.income', 'financials.income-batch'],
  ['financials.balance-sheet', 'financials.balance-sheet-batch'],
  ['financials.cash-flow', 'financials.cash-flow-batch'],
];
const batchGroup = new Map(batchPairs.flatMap((ids) => ids.map((id) => [id, ids])));
const domainTitles = {
  shared: '认证与维护',
  symbol: '标的识别',
  market: '股票行情',
  'special-data': '特色数据',
  news: '资讯与公告',
  ipo: '新股',
  financials: '财务报表',
  index: '指数与板块',
  fund: '基金',
  futures: '期货',
  options: '期权',
  valuation: '估值',
  data: '本地数据与 SQL',
  research: '研究工作流',
};
const monorepoRoot = path.resolve(import.meta.dirname, '../..');
const apiPages = JSON.parse(
  await readFile(path.join(monorepoRoot, 'docs/api/page-map.json'), 'utf8'),
);
const contractSources = new Map();
for (const relative of new Set(apiPages.entries.map((entry) => entry.output))) {
  const file = path.resolve(monorepoRoot, relative);
  if (!file.startsWith(path.join(monorepoRoot, 'docs/api') + path.sep))
    throw new Error('Invalid result contract path.');
  contractSources.set(relative, normalizeLineEndings(await readFile(file, 'utf8')));
}
const resultContracts = buildResultContracts(
  apiPages.entries,
  remoteCapabilities,
  contractSources,
  referenceLink,
);
for (const config of Object.values(domainConfigs)) {
  config.decisions = config.decisions.map(([intent, action]) => {
    for (const [singleId, batchId] of batchPairs) {
      const single = skillCapabilities.find((capability) => capability.id === singleId);
      const batch = skillCapabilities.find((capability) => capability.id === batchId);
      action = action.replaceAll(
        '`' + single.command.join(' ') + '`',
        '`' + batch.command.join(' ') + '`',
      );
    }
    return [intent, action];
  });
}
domainConfigs.symbol.boundaries[0] =
  '本领域负责标的识别；需要价格、涨跌、财报或统计结论时，继续读取主入口指向的相应命令文档。';

function referenceFile(capability) {
  const pair = batchGroup.get(capability.id);
  return commandSlug(
    pair ? skillCapabilities.find((item) => item.id === pair[0]).command : capability.command,
  );
}
function referenceLink(capability) {
  return (
    referenceFile(capability) +
    (batchGroup.has(capability.id) ? '#' + capability.command.join('-') : '')
  );
}
function commandLink(capability) {
  return '[' + capability.command.join(' ') + '](' + referenceLink(capability) + ')';
}
function domainText(value) {
  return value
    .replaceAll(/`hithink-finance-([a-z-]+)`/gu, (match, domain) =>
      domainTitles[domain] ? '[' + domainTitles[domain] + '](' + domain + '.md)' : match,
    )
    .replaceAll('本 skill', '本领域')
    .replaceAll('业务 skill', '业务领域说明');
}
function optionalSection(title, values) {
  const content = values.filter(Boolean);
  return content.length ? ['## ' + title, '', lines(content), ''].join('\n') : '';
}
function indicatorResult(id) {
  if (!['fund.indicators-line', 'fund.indicators-table'].includes(id)) return undefined;
  const line = id === 'fund.indicators-line';
  return [
    '画线和表格指标保留动态 JSON 原值。按请求的 index_id 与 indexes 元数据核对指标及口径；value_type 表示类型，单位以所选指标定义或明确元数据为准，无法确认时说明。',
    '',
    '### 返回字段',
    '',
    table([
      ['字段', '类型', '语义'],
      ['---', '---', '---'],
      ['data.data', 'array', '按标的保存指标结果，合法空数组保留；数组元素可能为空。'],
      [
        'data.data[].thscode',
        'string | null',
        '完整标准代码；无法映射时保留 null 与原记录，不合并空代码。',
      ],
      ['data.data[].values', 'array', '该标的各项指标；通过 idx 对齐 indexes。'],
      [
        'data.data[].values[].idx',
        'integer',
        '指标位置标记，结合 indexes 与请求顺序核对，不作为 index_id 字符串。',
      ],
      [
        line ? 'data.data[].values[].values' : 'data.data[].values[].value',
        line ? 'array' : 'JSON',
        line
          ? '按时间轴位置保存原值；核对长度和位置后组成序列，保留字符串精度、null、复合值和空数组。'
          : '动态指标原值，可能为数字、字符串、null 或复合 JSON。',
      ],
      ['data.indexes', 'array | null', '可选指标元数据；缺失时不能猜指标或单位。'],
      ['data.indexes[].index_id', 'string', '所请求的指标标识。'],
      ['data.indexes[].value_type', 'string', '值类型，不表示单位。'],
      [
        'data.indexes[].timestamp',
        'integer | null',
        '正值为 Unix 毫秒；0 和负值为位置选择，不能当日期转换。',
      ],
      ['data.indexes[].time_type', 'string', '指标时间类型。'],
      ['data.indexes[].attribute', 'JSON', '指标附加属性，保持动态键与原值。'],
      ...(line
        ? [['data.time_range', 'array', 'Unix 毫秒时间轴，可含 null；与各指标 values 按位置核对。']]
        : [
            ['data.total', 'integer', '可选总量；与新增有效记录核对分页覆盖，重复页不重复计数。'],
            [
              'data.part_order_thscodes',
              'array | null',
              '可选局部排序代码，可含 null；保留顺序与位置。',
            ],
          ]),
    ]),
    '',
    '### 业务数据示例（CLI data）',
    '',
    '以下展示固定结构；实际指标 ID 与值按所请求的指标返回。',
    '',
    '```json',
    JSON.stringify(
      line
        ? {
            time_range: [1735574400000, 1735660800000],
            indexes: [{ index_id: 'requested_index', value_type: 'number' }],
            data: [{ thscode: '510300.SH', values: [{ idx: 0, values: [1.02, null] }] }],
          }
        : {
            total: 1,
            indexes: [{ index_id: 'requested_index', value_type: 'number' }],
            data: [{ thscode: '510300.SH', values: [{ idx: 0, value: 1.02 }] }],
            part_order_thscodes: ['510300.SH'],
          },
      null,
      2,
    ),
    '```',
    '',
  ].join('\n');
}
function resultSection(capability) {
  const contract = resultContracts.get(capability.id) ?? indicatorResult(capability.id);
  if (contract === undefined) return '';
  const notes = {
    'fund.returns': '近一年比较使用 year 字段；收益率按百分数原值交付，保留 null。',
    'fund.drawdowns':
      '比较近一年抗跌能力使用 year 字段；最大回撤为非负百分数原值，数值越小回撤越小，真实 0 保留，缺失值不补 0。',
    'futures.basis-history':
      '现货走势按记录日期比较同一现货指标的 spot_price；省略 spot_indicator_id 使用默认口径。按返回日期筛选所需区间，现货参考价不能替代企业实际采购报价。',
  };
  return ['## 结果与字段语义', '', contract, '', notes[capability.id] ?? '', ''].join('\n');
}

function lines(items) {
  return items.map((item) => `- ${item}`).join('\n');
}

function markdownCell(value) {
  return String(value)
    .replaceAll('|', String.raw`\|`)
    .replaceAll('\n', '<br>');
}

function normalizeLineEndings(value) {
  return value.replaceAll('\r\n', '\n');
}

function table(rows) {
  return rows.map((row) => `| ${row.map(markdownCell).join(' |')} |`).join('\n');
}

function commandSlug(command) {
  return `${command.join('-')}.md`;
}

function commandTitle(command) {
  return `hithink-finance ${command.join(' ')}`;
}

function capDomain(capability) {
  if (capability.command[0] === 'special') return 'special-data';
  if (capability.command[0] === 'db') return 'data';
  return capability.command[0];
}

function optionValue(flags) {
  const match = flags.match(/^(--[a-z0-9-]+)(?:\s+<([^>]+)>)?/u);
  if (match === null) return flags;
  return match[2] === undefined ? match[1] : `${match[1]} <${match[2]}>`;
}

function requiredArgs(capability) {
  if (!('options' in capability)) return '';
  return capability.options
    .filter((option) => option.required === true)
    .map((option) => optionValue(option.flags))
    .join(' ');
}

function windowText(window, id) {
  if (id === 'index.history' || id === 'index.history-batch')
    return '目前仅支持查询近 5 年的指数历史数据；时间参数按接口契约提供。';
  if (id.endsWith('-batch')) {
    if (id === 'market.history-batch')
      return '单次窗口最多 10 个日历年，支持 1d/1w/1mo；超限需缩小窗口。';
    if (id === 'fund.history-batch')
      return '单次窗口最多 5 个日历年，固定 1d；实际行情可用范围为近 5 年。';
    return '所有代码共享 period 以及最近 N 期或起止区间；两种模式互斥。';
  }
  if (id === 'news.anomaly-analysis')
    return '按开始日期与结束日期查询异动解读，建议每次查询 1 至 3 天。指定 --thscode 可查询单只个股，使用完整同花顺代码。结果中的时间字段为 Unix 毫秒时间戳。';
  if (['special.limit-up-statistics', 'special.dragon-tiger-stock-institution'].includes(id))
    return '查询最近一年内的交易日；省略日期由服务解析最近可用交易日。';
  if (id === 'market.calendar')
    return '固定返回 Asia/Shanghai 今日至一年前的交易日序列，无日期参数；无法通过拆分请求获取更早范围。';
  return {
    none: '无额外时间窗口限制，仍按命令参数和上游返回为准。',
    'ten-years': '单次请求窗口最多 10 年；超过时拆分为不重叠窗口并合并去重。',
    'five-years': '单次请求窗口最多 5 年；更长范围按允许的日期参数分段并核对边界。',
    'one-year': '单次请求窗口最多 1 年；超过时拆分或缩小范围。',
    'today-only': '仅当前交易日/今日数据；不能补历史。',
  }[window];
}

function pagingText(paging, pagingEnd, id) {
  if (id === 'news.topic-hot-list')
    return '首屏省略 --cursor；后续原样回传 next_cursor，以 has_more=false 判断结束。--limit 控制普通条目数量，首屏的置顶条目另外返回；--important-only true 筛选重要的普通条目，置顶条目仍返回。';
  if (id === 'news.stock-timeline-list')
    return '首屏使用 --offset first，后续原样回传响应 offset，以 has_more=false 判断结束。--size 设置每页条数，范围 1 至 100；跨页汇总时按 items[].id 去重。';
  if (id === 'news.notice-list')
    return '首屏使用 --ctime 0；后续把响应的 next_ctime 作为字符串原样回传，包括科学计数法形式，返回空 items 时结束。把 items[].seq 传给 news notice-detail 查询详情。';
  if (id === 'news.flash-list' || id === 'news.flash-refresh')
    return 'seq 使用十进制字符串；列表首屏传 0，翻历史使用上一页末条 seq，空 items 时结束。刷新使用同一条已知记录的 seq 与 create_time_ms；create_time_ms 为能整除 1000 的毫秒值。';
  if (id === 'ipo.hk-applications')
    return '使用 `--page` 逐页查询，页码从 1 开始；分页状态以响应 pagination.has_next 为准。';
  if (
    [
      'special.dragon-tiger-department-history',
      'special.abnormal-monitor',
      'special.auction-opportunities',
    ].includes(id)
  )
    return '使用 `--page` + `--size` 请求指定页，以 pagination.has_next 判断结束；保留记录顺序和空值。';
  if (paging === 'offset' && pagingEnd === 'has-more') {
    return '使用 `--limit` + `--offset` 游标翻页；全量抓取时循环到响应 `has_more=false`，不要依赖本页条数或不存在的 total。';
  }
  return {
    none: '无分页参数；仍检查返回中的 count/数组长度。',
    json: '通过 `--page-info` 传 JSON 对象：page_begin、page_size、code_begin、code_page_size 为可选整数，起点为 0。是否实际推进须核对返回的唯一代码与 total；不能仅凭页码变化认定翻页成功。',
    offset: '使用 `--limit` + `--offset` 翻页；全量抓取时循环到返回条数小于 limit。',
    page: '使用 `--page` + `--size` 翻页；全量抓取时逐页推进。',
  }[paging];
}

function optionRows(capability, selectedOptions) {
  const options = selectedOptions ?? effectiveOptions(capability);
  if (options.length === 0)
    return '| 参数 | 必填 | 说明 |\n| --- | --- | --- |\n| 无 | 否 | 运行前仍可用全局参数 `--format json`、`--db`；`--output` 不是全局参数。 |';
  return [
    '| 参数 | 必填 | 说明 |',
    '| --- | --- | --- |',
    ...options.map((option) => {
      const extras = [];
      if (option.choices !== undefined) extras.push(`可选: ${option.choices.join(', ')}`);
      if (option.defaultValue !== undefined) extras.push(`默认: ${option.defaultValue}`);
      if (option.queryName !== undefined) extras.push(`上游参数: ${option.queryName}`);
      return `| \`${option.flags}\` | ${option.required === true ? '是' : '否'} | ${[
        option.description,
        ...extras,
      ].join('；')} |`;
    }),
  ].join('\n');
}

function effectiveOptions(capability) {
  const options = 'options' in capability ? [...capability.options] : [];
  if ('endpoint' in capability) {
    options.push(...remoteOutputOptions);
  }
  return options;
}

function localDetail(capability) {
  return localCommandDetails[capability.id] ?? {};
}

function referenceExamples(capability, exampleArgs, acceptsCodesFile) {
  const examples = [
    'hithink-finance ' +
      capability.command.join(' ') +
      (exampleArgs === '' ? '' : ' ' + exampleArgs) +
      ' --format json',
  ];
  if (acceptsCodesFile) {
    const required = capability.id.endsWith('-batch')
      ? capability.options
          .filter((option) => option.required === true && !option.flags.startsWith('--thscodes '))
          .map((option) => optionValue(option.flags))
          .join(' ')
      : '';
    examples.push(
      'hithink-finance ' +
        capability.command.join(' ') +
        ' --codes-file codes.txt' +
        (required ? ' ' + required : '') +
        ' --output result.json --format json',
    );
  }
  return examples;
}

function batchSourceGuidance(capability, acceptsCodesFile) {
  if (acceptsCodesFile)
    return '支持 `--codes-file` 或 `--codes-stdin` 读取多 thscode；不要同时用 `--api-key-stdin` 和 `--codes-stdin`。';
  if (capability.id === 'fund.snapshot')
    return '通过原 --thscode 传最多 100 个原始代码的 CSV；先检查上限再规范化、稳定去重。服务返回平铺报价并省略未知、不支持或缺报价目标。';
  if (capability.id === 'valuation.snapshot')
    return '通过必填的 `--thscodes` 传入最多 100 个原始 token；大结果用 `--output` 落盘。';
  if (capability.command[0] === 'data')
    return '确认目标路径与影响；不要从只读查询意图推断清理、迁移或修复授权。';
  return '如果需要多标的循环，逐批执行并记录每批参数；不要把完整结果塞进上下文。';
}

function commandDetails(capability, options) {
  const isRemote = 'endpoint' in capability;
  const detail = localDetail(capability);
  let args = detail.exampleArgs ?? requiredArgs(capability);
  if (
    (capability.id.endsWith('-batch') ||
      [
        'fund.returns',
        'fund.drawdowns',
        'fund.nav-snapshot',
        'fund.snapshot',
        'special.anomaly-stock',
        'valuation.snapshot',
      ].includes(capability.id)) &&
    !args.includes('--output ')
  )
    args += ' --output result.json';
  const acceptsCodesFile =
    isRemote &&
    capability.id !== 'valuation.snapshot' &&
    capability.options.some((option) => option.flags.startsWith('--thscodes '));
  const windows = isRemote
    ? [
        capability.window && capability.window !== 'none'
          ? windowText(capability.window, capability.id)
          : '',
        capability.paging && capability.paging !== 'none'
          ? pagingText(capability.paging, capability.pagingEnd, capability.id)
          : '',
      ]
    : [];
  const batch = capability.id.endsWith('-batch')
    ? [
        '每批最多 10 个原始代码；先检查上限再规范化和稳定去重。所有代码共享查询条件，超限时分批。',
        'data.item 按代码分组，每组包含 thscode、timestamp 与 item 原记录数组；业务记录位于 data.item[].item。空组保留，无效标的由服务按契约省略，CSV/NDJSON 每行是一个代码分组。',
      ]
    : [];
  const guidance = batchSourceGuidance(capability, acceptsCodesFile);
  if (acceptsCodesFile || ['fund.snapshot', 'valuation.snapshot'].includes(capability.id))
    batch.push(guidance);
  return [
    optionalSection('特有前提', detail.preconditions ?? []),
    '## 命令',
    '',
    '```bash',
    ...referenceExamples(capability, args, acceptsCodesFile),
    '```',
    '',
    '## 参数',
    '',
    isRemote ? optionRows(capability, options) : lines(detail.parameters ?? []),
    '',
    optionalSection('窗口与分页', windows),
    resultSection(capability),
    optionalSection('特有错误与验收', detail.errors ?? []),
    optionalSection('批量与输入', batch),
  ].join('\n');
}
function referenceContent(capability) {
  return ['# `' + commandTitle(capability.command) + '`', '', commandDetails(capability)].join(
    '\n',
  );
}
function batchReferenceContent(ids) {
  const single = skillCapabilities.find((item) => item.id === ids[0]);
  const batch = skillCapabilities.find((item) => item.id === ids[1]);
  const commonOptions = effectiveOptions(single).filter((option) =>
    effectiveOptions(batch).some(
      (candidate) => JSON.stringify(candidate) === JSON.stringify(option),
    ),
  );
  const commonFlags = new Set(commonOptions.map(({ flags }) => flags));
  const specific = (capability) =>
    effectiveOptions(capability).filter(({ flags }) => !commonFlags.has(flags));
  return [
    '# ' + domainTitles[capDomain(batch)] + ' · ' + batch.command[1].replace('-batch', ''),
    '',
    '同一查询条件优先使用批量命令，支持一至十个代码；需要指定单条命令、单条响应结构或单条特有行为时使用同页单标的部分。',
    '',
    '<a id="' + batch.command.join('-') + '"></a>',
    '## 批量请求：' + batch.command.join(' '),
    '',
    '共用选项见[共同参数](#shared-parameters)。',
    '',
    shiftHeadings(commandDetails(batch, specific(batch)), 1),
    '<a id="' + single.command.join('-') + '"></a>',
    '## 单标的请求：' + single.command.join(' '),
    '',
    '共用选项见[共同参数](#shared-parameters)。',
    '',
    shiftHeadings(commandDetails(single, specific(single)), 1),
    '<a id="shared-parameters"></a>',
    '## 共同参数',
    '',
    optionRows(batch, commonOptions),
  ].join('\n');
}

function sharedSkillContent() {
  return [
    '# 认证与维护',
    '',
    '按当前需要读取相应说明；通用执行规则集中在主入口。',
    '',
    '| 任务 | 文档 |',
    '| --- | --- |',
    '| 登录、凭据复用、恢复与配置 | [认证与配置](auth-and-config.md) |',
    '| 版本、诊断、更新与卸载 | [生命周期](lifecycle.md) |',
    '| Skills 绑定、修复、迁移与移除 | [Skills 管理](skills-management.md) |',
    '| 完整输出格式、异常与大结果规则 | [全局规则](global-rules.md) |',
    '| 查询 worker 状态与停止 | [查询 worker](query-worker.md) |',
    '',
  ].join('\n');
}
function domainSkillContent(domain, config, domainCapabilities) {
  const rows = [];
  for (const capability of domainCapabilities) {
    const pair = batchGroup.get(capability.id);
    if (pair && capability.id !== pair[1]) continue;
    const links = pair
      ? [...pair]
          .reverse()
          .map((id) => commandLink(skillCapabilities.find((item) => item.id === id)))
          .join(' / ')
      : commandLink(capability);
    rows.push([links, pair ? '批量优先；单标的命令及差异见同页' : capability.description]);
  }
  if (domain === 'research')
    rows.push(['[研究流程](research-workflow.md)', '核验本地样本、迁移和质量后导出']);
  return [
    '# ' + domainTitles[domain],
    '',
    config.identity,
    '',
    '## 业务选路',
    '',
    table([
      ['用户意图', '命令或下一步'],
      ['---', '---'],
      ...config.decisions.map(([intent, action]) => [intent, domainText(action)]),
    ]),
    '',
    '## 命令入口',
    '',
    rows.map(([command, purpose]) => '- ' + command + '：' + purpose).join('\n'),
    '',
    '## 领域约束',
    '',
    lines(config.boundaries.map(domainText)),
    '',
  ].join('\n');
}

function researchReference() {
  return `# research workflow

## 前置条件

- 确认用户要的是中立研究数据、统计或可复现实证输入，不是投资建议。
- 先用文件系统确认用户指定的数据库文件存在，并固定绝对路径。文件不存在时报告缺失；初始化由 data 领域说明 按用户授权执行。
- 文件存在后运行带同一 \`--db\` 的 \`data status\`，再运行 \`data migrate\` 的默认计划。版本不兼容或 \`data.versions\` 非空时停止研究前置调用，说明需要迁移；计划不带 \`--apply\`。
- 仅在迁移计划为空时运行 \`data validate\`。该命令会应用普通迁移，不能用于探测未知库。质量通过要求外层 \`ok=true\` 且 \`data.ok=true\`；否则读取 \`data.issues\` 的 code/count。

## 命令

\`\`\`bash
hithink-finance data status --db "<absolute-db-path>" --format json
hithink-finance data migrate --db "<absolute-db-path>" --format json
\`\`\`

确认计划为空后才继续：

\`\`\`bash
hithink-finance data validate --db "<absolute-db-path>" --format json
hithink-finance db query --db "<absolute-db-path>" --sql "SELECT count(*) AS rows, min(date) AS start_date, max(date) AS end_date FROM v_daily_qfq" --format json
\`\`\`

质量与请求窗口、样本核对通过后导出：

\`\`\`bash
hithink-finance market panel --db "<absolute-db-path>" --start <YYYY-MM-DD> --end <YYYY-MM-DD> --output <panel.parquet> --file-format parquet --format json
hithink-finance db export --db "<absolute-db-path>" --sql "<readonly sql>" --output <result.parquet> --file-format parquet --format json
\`\`\`

## 参数选择策略

- 小样本探索用 \`db query\`，并在 SQL 中显式 \`LIMIT\`。
- 下游分析、全市场、长区间、多因子结果用 \`db export\` 或 \`market panel\`。
- 研究报告必须记录 SQL、时间窗口、库路径或输出文件路径、行数。
- 按用户要求筛选并检查每个目标标的的日期覆盖与样本数；全库 min/max 仅是初步概览。空库也可能质量通过，不能代替样本验收。

## 常见错误

- 不要把相关性、排序或榜单解释成买卖建议。
- 不要在研究 skill 中临时取实时榜单；切到对应业务说明 后再把结果作为证据。
- 研究 SQL 必须只读；需要表结构时通过 db query 查询 information_schema，db describe 会应用普通迁移。

## 批量操作说明

- 分批导出时给每批文件命名，最终合并前按 \`thscode/date\` 等主键去重。
- 最终回答只摘要统计结果和证据路径，不粘贴大表。
`;
}

const skillName = 'hithink-finance-cli';
const skillDirectory = path.join(root, 'skills', skillName);
for (const name of [...domainOrder.map((domain) => 'hithink-finance-' + domain), skillName]) {
  const directory = path.resolve(root, 'skills', name);
  if (path.dirname(directory) !== path.resolve(root, 'skills'))
    throw new Error('Invalid generated Skill path.');
  await rm(directory, { recursive: true, force: true });
}
await mkdir(path.join(skillDirectory, 'references'), { recursive: true });
const onboardingDirectory = path.resolve(import.meta.dirname, '../../skills/hithink-finance');
const onboardingSkill = await readFile(path.join(onboardingDirectory, 'SKILL.md'), 'utf8');
const brand = onboardingSkill
  .slice(onboardingSkill.indexOf('## 品牌署名与客户端入口'), onboardingSkill.indexOf('## API 路由'))
  .trim();
if (!brand.startsWith('## 品牌署名与客户端入口')) throw new Error('Brand guidance is missing.');
const clientCapabilities = (
  await readFile(path.join(onboardingDirectory, 'references/client-only-capabilities.md'), 'utf8')
).replaceAll(/\[([^[\]\n]+)\]\(api\/[^()\n]+\)/gu, '$1');
await writeFormatted(
  path.join(skillDirectory, 'references/client-only-capabilities.md'),
  clientCapabilities,
  'markdown',
);
const fastPaths = [
  ['名称、简称或代码消歧', 'symbol.search'],
  ['股票实时价格与涨跌', 'market.snapshot'],
  ['同窗口多只股票历史 K 线', 'market.history-batch'],
  ['基金近一年抗跌、最大回撤比较', 'fund.drawdowns'],
  ['基金区间收益比较', 'fund.returns'],
  ['指数成分股导出', 'index.constituents'],
  [
    '股票利润、资产负债与现金流对照',
    'financials.income-batch',
    'financials.balance-sheet-batch',
    'financials.cash-flow-batch',
  ],
  [
    '股票上涨原因：先核验行情，再结合当日解读与新闻，时间接近不能证明因果',
    'market.snapshot',
    'special.anomaly-stock',
    'news.stock-timeline-list',
  ],
  ['铜等商品现货参考价走势：核对同一指标和日期，区分企业实际采购价', 'futures.basis-history'],
  ['本地 SQL 只读查询与大结果导出', 'db.query', 'db.export'],
  ['历史交易日涨停池', 'special.limit-up-pool'],
];
const directRows = fastPaths.map(([intent, ...ids]) => [
  intent,
  ids
    .map((id) => {
      const capability = skillCapabilities.find((item) => item.id === id);
      return '[' + capability.command.join(' ') + '](references/' + referenceLink(capability) + ')';
    })
    .join('；'),
]);
const primarySkill = [
  '---',
  'name: ' + skillName,
  'description: 通过 hithink-finance CLI 查询真实行情、财报、指数、基金、期货期权、新股和资讯，完成批量导出、本地数据研究以及 CLI 认证和 Skill 安装维护。适用于可执行 Shell 的 Agent；纯概念解释或仅改写已有材料通常无需取数。',
  '---',
  '',
  '# 同花顺金融数据 CLI',
  '',
  '先按用户问题选择下表命令。已知命令直接读取 references/ 中用命令单词以连字符连接的同名文件；以 -batch 结尾的命令与对应单条命令合并在去掉 -batch 的文件中。无需先读领域首页；需要选择更多能力或核对领域约束时再读领域说明。',
  '',
  '## 执行规则',
  '',
  '- 首次使用或版本不明时运行 `hithink-finance version --format json`；首次执行目标命令或版本变化时核对参数；schema 参数使用子命令路径以点连接，例如 `hithink-finance schema fund.drawdowns --format json` 对应 fund drawdowns。目录合页不改变命令或 schema 标识。同版本已读契约可复用，未知命令才查 `capabilities`，组合规则不明再查 --help。',
  '- 仅远端调用先用 `auth status --format json` 复用有效授权；缺失或失效按 [认证与配置](references/auth-and-config.md) 恢复，首次登录推荐 OAuth。本地只读查询无需远端认证。',
  '- 同条件的多标的任务优先批量；单条/批量合页时先看批量部分。按各命令的原始代码上限分批，保持分页、记录、空值、返回分组及请求覆盖。用户指定单条命令或需要其特有行为时使用对应单条部分。',
  '- 机器读取使用 `--format json`，成功同时检查退出码 0、ok=true 及业务覆盖；错误读取 error.code/hint。命令页示例展示 CLI data 内的业务数据，服务业务错误码如 1004 对应 CLI error.code=FUYAO_1004。真实数据不可用时报告原因，不用模拟数据替代。',
  '- 多标的、全市场、长区间和分页全集落盘；--output 只用于声明它的命令，一次请求不自动翻页。保留 SQL、库路径、窗口和文件摘要；全局 --db 指定实际数据库。',
  '- 结果代码为空仍保留记录；单位、时间、缺值和报告期按命令页的结果契约解释，不从参数 schema 猜返回字段。未声明的单位或统计边界保留不确定性，不自行换算或推定。复杂输出与错误细则见 [全局规则](references/global-rules.md)。',
  '- 凭据不进入命令参数、日志或共享文件；只读任务使用 db query/export，迁移、修复和删除按用户授权执行。命令页仅保留其特有前提。',
  '- 公开行情范围以当前能力清单为准：股票行情为 A 股，港股提供新股资料；确定的未来涨跌、交易操作不在本 Skill 能力内。只提供数据与中立分析。',
  '',
  '## 常用问题直达',
  '',
  directRows.map(([intent, links]) => '- **' + intent + '**：' + links).join('\n'),
  '',
  '## 其他领域入口',
  '',
  table([
    ['领域', '按需读取'],
    ['---', '---'],
    ...domainOrder.map((domain) => [
      domainTitles[domain],
      '[' + domainTitles[domain] + '](references/' + domain + '.md)',
    ]),
  ]),
  '',
  '## 安装到当前 Agent',
  '',
  '默认链接到 ~/.agents/skills/ 和 ~/.workbuddy/skills/。Agent 安装 CLI 后，按自身实际目录调用 skills sync --agent <name>，自定义目录追加 --directory <absolute-path>；再用 skills status 验证。绑定会随升级更新，ready 表示文件有效，宿主可能仍需刷新或新建会话。详见 [Skills 管理](references/skills-management.md)。',
  '',
  brand,
  '',
].join('\n');
await writeFormatted(path.join(skillDirectory, 'SKILL.md'), primarySkill, 'markdown');
for (const domain of domainOrder) {
  const domainCapabilities = skillCapabilities.filter((item) => capDomain(item) === domain);
  await writeFormatted(
    path.join(skillDirectory, 'references', domain + '.md'),
    domain === 'shared'
      ? sharedSkillContent()
      : domainSkillContent(domain, domainConfigs[domain], domainCapabilities),
    'markdown',
  );
  if (domain === 'shared') {
    for (const [file, content] of Object.entries(sharedReferenceFiles))
      await writeFormatted(path.join(skillDirectory, 'references', file), content, 'markdown');
  } else if (domain === 'research') {
    await writeFormatted(
      path.join(skillDirectory, 'references/research-workflow.md'),
      researchReference(),
      'markdown',
    );
  } else {
    for (const capability of domainCapabilities) {
      const pair = batchGroup.get(capability.id);
      if (pair && capability.id !== pair[0]) continue;
      await writeFormatted(
        path.join(skillDirectory, 'references', referenceFile(capability)),
        pair ? batchReferenceContent(pair) : referenceContent(capability),
        'markdown',
      );
    }
  }
}
async function skillFiles(directory, current = directory) {
  const output = [];
  for (const entry of await readdir(current, { withFileTypes: true })) {
    const absolute = path.join(current, entry.name);
    if (entry.isDirectory()) output.push(...(await skillFiles(directory, absolute)));
    else if (entry.isFile() && entry.name !== 'manifest.json')
      output.push(path.relative(directory, absolute).replaceAll(path.sep, '/'));
  }
  return output.sort((left, right) => {
    if (left === right) return 0;
    return left < right ? -1 : 1;
  });
}

const manifestFiles = {};
const skillsRoot = path.join(root, 'skills');
for (const relative of await skillFiles(skillsRoot)) {
  manifestFiles[relative] = createHash('sha256')
    .update(
      normalizeLineEndings(await readFile(path.join(skillsRoot, ...relative.split('/')), 'utf8')),
    )
    .digest('hex');
}
const packageMetadata = JSON.parse(
  await readFile(path.join(process.cwd(), 'package.json'), 'utf8'),
);
await writeFormatted(
  path.join(skillsRoot, 'manifest.json'),
  JSON.stringify({
    protocolVersion: '1',
    cliVersion: packageMetadata.version,
    files: manifestFiles,
  }),
  'json',
);
