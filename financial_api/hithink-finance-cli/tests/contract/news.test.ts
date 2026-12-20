import { createServer } from 'node:http';
import { execa } from 'execa';
import { expect, test } from 'vitest';
import { remoteCapabilities } from '../../src/contracts/remote-capabilities.js';

test('news safe integers retain the error details returned by the CLI', () => {
  const schema = remoteCapabilities.find(({ id }) => id === 'news.flash-list')!.inputSchema;
  for (const tagId of [Number.MIN_SAFE_INTEGER, Number.MAX_SAFE_INTEGER]) {
    expect(schema.safeParse({ tagId, seq: '0' }).success).toBe(true);
  }
  for (const tagId of [Number.MIN_SAFE_INTEGER - 1, Number.MAX_SAFE_INTEGER + 1]) {
    const parsed = schema.safeParse({ tagId, seq: '0' });
    expect(parsed.success).toBe(false);
    if (parsed.success) throw new Error('Expected integer validation diagnostics');
    const issues = parsed.error.issues;
    expect(issues).toHaveLength(2);
    expect(issues[0]?.path).toEqual(['tagId']);
    expect(issues[1]).toEqual(issues[0]);
  }
});

const routes = [
  [
    'article-detail',
    '/api/news/article/detail',
    ['--client-type', 'web', '--encoded-seq', 'opaque?x=1'],
    { client_type: 'web', encoded_seq: 'opaque?x=1' },
  ],
  [
    'flash-list',
    '/api/news/flash/list',
    ['--tag-id', '1', '--seq', '9007199254740993'],
    { tag_id: '1', seq: '9007199254740993' },
  ],
  [
    'flash-refresh',
    '/api/news/flash/refresh',
    ['--tag-id', '1', '--seq', '9223372036854775807', '--create-time-ms', '1792022400000'],
    { tag_id: '1', seq: '9223372036854775807', create_time_ms: '1792022400000' },
  ],
  [
    'notice-list',
    '/api/news/notice/list',
    ['--thscode', '300033.SZ'],
    { thscode: '300033.SZ', ctime: '0', limit: '20', classify: 'all' },
  ],
  [
    'notice-list',
    '/api/news/notice/list',
    ['--thscode', '300033.SZ', '--ctime', '1699999999', '--limit', '50', '--classify', 'report'],
    { thscode: '300033.SZ', ctime: '1699999999', limit: '50', classify: 'report' },
  ],
  [
    'notice-detail',
    '/api/news/notice/detail',
    ['--seq', 'notice-opaque'],
    { seq: 'notice-opaque' },
  ],
  [
    'topic-hot-list',
    '/api/news/topic/hot-list',
    ['--cursor', 'next+/=', '--important-only', 'true'],
    { cursor: 'next+/=', limit: '10', important_only: 'true' },
  ],
  [
    'anomaly-analysis',
    '/api/news/anomaly/analysis',
    ['--begin-date', '2020-01-01', '--end-date', '2026-10-16', '--thscode', 'upstream-code'],
    { begin_date: '2020-01-01', end_date: '2026-10-16', thscode: 'upstream-code' },
  ],
  [
    'stock-timeline-list',
    '/api/news/stock/timeline-list',
    ['--thscode', '300033.SZ', '--offset', 'first'],
    { thscode: '300033.SZ', offset: 'first' },
  ],
] as const;

const flash = {
  id: '9007199254740993',
  seq: '9223372036854775807',
  title: '快讯',
  encoded_url: 'https://example.com/a',
  summary: null,
  tags: [{ id: 1, name: '栏目' }],
  type: 1,
  create_time_ms: 1000,
  update_time_ms: 2000,
};
const responses: Record<string, unknown> = {
  'article-detail': {
    encoded_seq: 'opaque?x=1',
    title: '资讯',
    author: null,
    summary: null,
    content: '<p>正文</p>',
    source: null,
    publish_time_ms: 1000,
    is_kuaixun: false,
  },
  'flash-list': { items: [flash, { ...flash, id: '2', seq: '2' }] },
  'flash-refresh': { items: [flash, { ...flash, id: '2', seq: '2' }] },
  'notice-list': {
    items: [
      {
        seq: 'notice-opaque',
        guid: 'notice-guid',
        title: '公告',
        time: '1699999999',
        date: '2026-01-05',
        pc_url: 'https://example.com/notice',
        type: null,
        note_type: null,
      },
    ],
    total: 1,
    is_classify: false,
    types: [{ name: '全部', value: 'all', stat: 'all' }],
    next_ctime: '1699999999',
  },
  'notice-detail': {
    seq: 'notice-opaque',
    title: '公告',
    guid: null,
    report_period: null,
    summary: { notice_type: 'report', items: [{ title: '解读', content: '<p>内容</p>' }] },
    monthly_report_interpretation: {
      notice_type: 'monthly',
      has_findings: false,
      findings: [],
      summary_html: '<p>摘要</p>',
    },
  },
  'topic-hot-list': {
    items: [
      { id: '9007199254740993', title: '专题', url: 'https://example.com/topic', cover: null },
    ],
    next_cursor: 'next+/=',
    has_more: true,
  },
  'anomaly-analysis': {
    items: [
      {
        analysis_id: 'analysis',
        link_url: 'https://example.com/a',
        create_time: 123,
        last_anomaly_time: null,
      },
    ],
    was_truncated: true,
  },
  'stock-timeline-list': {
    items: [
      {
        id: '9007199254740993',
        title: '新闻',
        jump_url: 'https://example.com/a',
        author: null,
        summary: null,
      },
    ],
    has_more: true,
    offset: 'next+/=',
  },
};

test.each(routes)(
  'news %s sends one exact query and preserves data',
  async (command, endpoint, args, query) => {
    const calls: URL[] = [];
    const data = responses[command];
    const server = createServer((request, response) => {
      calls.push(new URL(request.url!, 'http://localhost'));
      response.setHeader('content-type', 'application/json');
      response.end(JSON.stringify({ code: 0, message: 'success', request_id: 'test', data }));
    });
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
    try {
      const address = server.address() as { port: number };
      const result = await execa(
        process.execPath,
        ['dist/cli/main.js', 'news', command, ...args, '--format', 'json'],
        {
          env: {
            HITHINK_FINANCE_API_KEY: 'test-key',
            HITHINK_FINANCE_FUYAO_BASE_URL: `http://127.0.0.1:${address.port}`,
            HITHINK_FINANCE_NO_UPDATE_CHECK: '1',
          },
        },
      );
      expect(JSON.parse(result.stdout).data).toEqual(data);
      expect(calls).toHaveLength(1);
      expect(calls[0]!.pathname).toBe(endpoint);
      expect(Object.fromEntries(calls[0]!.searchParams)).toEqual(query);
    } finally {
      server.closeAllConnections();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  },
);

test.each([
  ['news.article-detail', { clientType: 'mobile', encodedSeq: 'id' }],
  ['news.article-detail', { clientType: 'WEB', encodedSeq: '../id' }],
  ['news.flash-list', { tagId: 1, seq: '9223372036854775808' }],
  ['news.flash-list', { tagId: 1, seq: '1.0' }],
  ['news.flash-refresh', { tagId: 1, seq: '0', createTimeMs: 1001 }],
  ['news.topic-hot-list', { limit: 11 }],
  ['news.topic-hot-list', { tabId: 1 }],
  ['news.notice-list', { thscode: '300033', ctime: '0', limit: 20, classify: 'all' }],
  ['news.notice-list', { thscode: '300033.SZ', ctime: '0', limit: 101, classify: 'all' }],
  ['news.notice-list', { thscode: '300033.SZ', ctime: '0', limit: 20, classify: ' ' }],
  [
    'news.notice-list',
    { thscode: '300033.SZ', ctime: '0', limit: 20, classify: 'all', type: 'stock' },
  ],
  ['news.anomaly-analysis', { beginDate: '2026-02-30', endDate: '2026-10-16' }],
  ['news.anomaly-analysis', { beginDate: '2026-10-16', endDate: '2026-10-15' }],
  ['news.stock-timeline-list', { thscode: ' ', offset: 'first' }],
  ['news.stock-timeline-list', { thscode: '300033', offset: 'first' }],
  ['news.stock-timeline-list', { thscode: '300033.SZ,600519.SH', offset: 'first' }],
  ['news.stock-timeline-list', { thscode: '300033.SZ', offset: 'first', size: 101 }],
  [
    'news.stock-timeline-list',
    { thscode: '300033.SZ', marketId: '33', code: '300033', offset: 'first' },
  ],
])('%s rejects invalid input', (id, input) => {
  const capability = remoteCapabilities.find((candidate) => candidate.id === id)!;
  expect(capability.inputSchema.safeParse(input).success).toBe(false);
});

test('news discovery contains exactly the eight public routes', () => {
  expect(
    remoteCapabilities
      .filter((capability) => capability.command[0] === 'news')
      .map((capability) => [capability.id, capability.command.join(' '), capability.endpoint]),
  ).toEqual([
    ['news.article-detail', 'news article-detail', '/api/news/article/detail'],
    ['news.flash-list', 'news flash-list', '/api/news/flash/list'],
    ['news.flash-refresh', 'news flash-refresh', '/api/news/flash/refresh'],
    ['news.notice-list', 'news notice-list', '/api/news/notice/list'],
    ['news.notice-detail', 'news notice-detail', '/api/news/notice/detail'],
    ['news.topic-hot-list', 'news topic-hot-list', '/api/news/topic/hot-list'],
    ['news.anomaly-analysis', 'news anomaly-analysis', '/api/news/anomaly/analysis'],
    ['news.stock-timeline-list', 'news stock-timeline-list', '/api/news/stock/timeline-list'],
  ]);
  expect(
    remoteCapabilities.some((capability) => capability.endpoint === '/api/news/events/search'),
  ).toBe(false);
});

test('announcement list pages by next_ctime without has-more metadata', () => {
  const capability = remoteCapabilities.find((candidate) => candidate.id === 'news.notice-list')!;
  expect(capability.pagingEnd).toBeUndefined();
  expect(capability.paging).toBe('offset');
});
