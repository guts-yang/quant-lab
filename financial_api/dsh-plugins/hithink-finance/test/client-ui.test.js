// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';
import { keyedRows } from '../src/client/row-keys.js';

const bundled = await build({
  stdin: { contents: "export { FinanceToolView } from './src/client/result.js'; export { RenderCard } from './src/client/render-card.js'; export { Account } from './src/client/account.js'; export { FinancialChart } from './src/client/charts.js'; export { DocsReference } from './src/client/docs-reference.js';",
    resolveDir: fileURLToPath(new URL('../', import.meta.url)) },
  bundle: true, write: false, format: 'cjs', platform: 'node',
  external: ['react', 'echarts/*', 'lightweight-charts'], loader: { '.png': 'dataurl' },
});

function mount(globals = {}) {
  let seeds = [];
  let position = 0;
  const updates = [];
  const effects = [];
  const react = {
    createElement(type, props, ...children) {
      if (typeof type === 'string' && props?.ref && globals.element) props.ref.current = globals.element;
      return { type, props: props ?? {}, children };
    },
    useId: () => 'view-id', useRef: (current) => ({ current }), useMemo: (read) => read(), useCallback: (read) => read,
    useEffect: (effect) => effects.push(effect), useLayoutEffect() {},
    useState(initial) {
      const value = Object.hasOwn(seeds, position) ? seeds[position] : typeof initial === 'function' ? initial() : initial;
      const index = position++;
      return [value, (next) => updates.push({ index, value: typeof next === 'function' ? next(value) : next })];
    },
  };
  const module = { exports: {} };
  runInNewContext(bundled.outputFiles[0].text, { module, exports: module.exports,
    require: (name) => name === 'react' ? react : globals.chartEngine ?? { use() {} },
    Intl, Date, URL, crypto: { randomUUID: () => 'requester' }, ...globals });
  const expand = (value) => {
    if (Array.isArray(value)) return value.flatMap((child) => [expand(child)]);
    if (!value || typeof value !== 'object') return value;
    if (typeof value.type === 'function') return expand(value.type({ ...value.props, children: value.children }));
    return { ...value, children: expand(value.children) };
  };
  return {
    updates,
    flushEffects: () => effects.splice(0).map((effect) => effect()),
    render(name, props, state = []) { seeds = state; position = 0; return expand(module.exports[name](props)); },
  };
}

function nodes(value, predicate) {
  if (Array.isArray(value)) return value.flatMap((child) => nodes(child, predicate));
  if (!value || typeof value !== 'object') return [];
  return [...(predicate(value) ? [value] : []), ...nodes(value.children, predicate)];
}
const text = (value) => {
  if (Array.isArray(value)) return value.map(text).join('');
  return value && typeof value === 'object' ? text(value.children) : value === false || value == null ? '' : String(value);
};

test('documentation keeps its embedded guest frame and displays a safe clickable fallback for blocked Web popups', () => {
  const listeners = new Map();
  const frameWindow = {};
  const browser = { open: () => null,
    addEventListener: (type, listener) => listeners.set(type, listener),
    removeEventListener: (type, listener) => { assert.equal(listeners.get(type), listener); listeners.delete(type); } };
  const ui = mount({ window: browser, element: { contentWindow: frameWindow },
    location: { protocol: 'http:', origin: 'http://127.0.0.1:31874' } });
  const output = ui.render('DocsReference', { isVisible: true });
  const frame = nodes(output, (node) => node.type === 'iframe')[0];
  assert.equal(frame.props.src, 'https://fuyao.aicubes.cn/docs/?embed=dsh');
  assert.equal(frame.props.name, 'hithink-finance-dsh-docs|http://127.0.0.1:31874');
  assert.equal(frame.props.sandbox, 'allow-scripts allow-same-origin allow-forms');
  assert.equal(frame.props.referrerPolicy, 'no-referrer');
  const [dispose] = ui.flushEffects();
  listeners.get('message')({ origin: 'https://fuyao.aicubes.cn', source: frameWindow,
    data: { type: 'hithink-finance:open-external', path: '/admin/' } });
  const fallback = ui.updates.at(-1).value;
  assert.equal(fallback, 'https://fuyao.aicubes.cn/admin/');
  const withFallback = ui.render('DocsReference', { isVisible: true }, [fallback]);
  const link = nodes(withFallback, (node) => node.type === 'a')[0];
  assert.equal(link.props.href, fallback);
  assert.equal(link.props.target, '_blank');
  assert.equal(link.props.rel, 'noopener noreferrer');
  dispose();
  assert.equal(listeners.size, 0);
});

test('hidden documentation installs no external navigation listener', () => {
  const ui = mount({ window: { addEventListener() { assert.fail('Hidden documentation must not listen.'); } } });
  ui.render('DocsReference', { isVisible: false });
  ui.flushEffects();
});

test('documentation recognizes both Desktop bridges and dsh-app pages when opening the system browser', () => {
  for (const environment of [
    { dshDesktop: {}, location: { origin: 'dsh-app://app' } },
    { location: { protocol: 'dsh-app:', origin: 'null' } },
  ]) {
    let receive;
    const calls = [];
    const frameWindow = {};
    const ui = mount({ ...environment, element: { contentWindow: frameWindow }, window: {
      open: (...args) => { calls.push(args); return null; },
      addEventListener: (_type, listener) => { receive = listener; }, removeEventListener() {},
    } });
    const output = ui.render('DocsReference', { isVisible: true });
    assert.equal(nodes(output, (node) => node.type === 'iframe')[0].props.name,
      'hithink-finance-dsh-docs|dsh-app://app');
    const [dispose] = ui.flushEffects();
    receive({ origin: 'https://fuyao.aicubes.cn', source: frameWindow,
      data: { type: 'hithink-finance:open-external', path: '/admin/' } });
    assert.equal(ui.updates.at(-1).value, null);
    assert.deepEqual(calls, [['https://fuyao.aicubes.cn/admin/', '_blank', 'noopener,noreferrer']]);
    dispose();
  }
});

test('row identities survive reordering and preserve missing and duplicated identities', () => {
  const rows = [{ thscode: '600000.SH', price: 10 }, { thscode: null, price: 20 }, { thscode: null, price: 30 }, { thscode: null, price: 20 }];
  const identify = (row) => row.thscode ?? JSON.stringify(row);
  const initial = keyedRows(rows, identify);
  const moved = keyedRows([rows[2], rows[0], rows[1], rows[3]], identify);
  assert.equal(initial.length, rows.length);
  assert.equal(new Set(initial.map(({ key }) => key)).size, rows.length);
  assert.deepEqual(moved.map(({ key }) => key), [initial[2].key, initial[0].key, initial[1].key, initial[3].key]);
  assert.equal(keyedRows([{ thscode: '600000.SH', price: 12 }], identify)[0].key, initial[0].key);
});

test('snapshot views preserve every null-code row and use stable security keys', () => {
  const ui = mount();
  const rows = [{ thscode: '600000.SH', lastPrice: 10, changePct: 1 },
    { thscode: null, lastPrice: 20, changePct: -1 }, { thscode: null, lastPrice: 30, changePct: null }];
  const render = (items) => ui.render('FinanceToolView', { phase: 'result', block: { meta: {
    v: 1, kind: 'snapshot', capability: 'market.snapshot', rows: items, currency: 'CNY', pagination: {}, returned: 3,
  } } });
  const before = nodes(render(rows), (node) => node.type === 'li');
  const after = nodes(render([rows[2], rows[0], rows[1]]), (node) => node.type === 'li');
  assert.equal(before.length, 3);
  assert.equal(before[0].props.key, after[1].props.key);
  assert.equal(before[1].props.key, after[2].props.key);
  assert.match(text(before[0]), /\+1\.00%/);
  assert.match(text(before[1]), /-1\.00%/);
  assert.equal(new Set(before.map((row) => row.props.key)).size, 3);
});

test('record tables preserve duplicate rows and currency and percent formatting', () => {
  const ui = mount();
  const row = { thscode: null, value: 10, pct: 0.15, currency: 'CNY' };
  const rendered = ui.render('RenderCard', { view: { version: 1, template: 'table', rows: [row, row],
    fields: [{ key: 'thscode' }, { key: 'value', format: 'currency' }, { key: 'pct', format: 'ratio' }] } });
  const bodyRows = nodes(rendered, (node) => node.type === 'tbody')[0].children[0];
  assert.equal(bodyRows.length, 2);
  assert.notEqual(bodyRows[0].props.key, bodyRows[1].props.key);
  assert.match(text(rendered), /10 CNY/);
  assert.match(text(rendered), /15\.00%/);
});

test('tool views retain errors, receipt fallback and pagination descriptions', () => {
  const ui = mount();
  assert.match(text(ui.render('FinanceToolView', { phase: 'call', block: { call: { name: 'hithink_finance_render' } } })), /正在生成金融数据卡片/);
  assert.match(text(ui.render('FinanceToolView', { phase: 'result', block: { isError: true, error: { message: '查询失败', requestId: 'request' } } })), /查询失败请求标识 request/);
  assert.match(text(ui.render('FinanceToolView', { phase: 'result', block: { content: [{ type: 'text', text: 'unstructured receipt' }] } })), /查看查询回执unstructured receipt/);
  const output = ui.render('FinanceToolView', { phase: 'result', block: { meta: { v: 1, kind: 'table', capability: 'symbol.search',
    rows: [], columns: [], returned: 0, resultPath: 'result.json', pagination: { page: 2, totalPages: 3, hasMore: true } } } });
  assert.match(text(output), /完整查询结果已保存/);
  assert.match(text(output), /第 2 页，共 3 页/);
  assert.match(text(output), /还有下一页/);
});

test('account state descriptions and credential controls preserve their visible state', () => {
  const ui = mount();
  const cases = [
    [null, null, null, false, false, '正在检查连接'],
    [{ phase: 'pending' }, {}, null, false, false, '请在同花顺官方窗口'],
    [{ phase: 'pending' }, null, null, false, false, '请回到发起授权的页面'],
    [{ connected: true, method: 'api-key', credentials: { apiKey: 'available' } }, null, null, false, false, '当前连接方式为 API Key'],
    [{ phase: 'cancelled' }, null, null, false, false, '已取消授权'],
    [null, null, 'network', false, false, '连接检查失败'],
    [null, null, null, 'loginApiKey', false, '正在验证 API Key'],
    [null, null, null, false, true, '正在发起授权'],
  ];
  for (const [status, attempt, error, busy, starting, expected] of cases) {
    const output = ui.render('Account', { account: {} }, ['requester', status, attempt, error, busy, starting]);
    assert.ok(text(output).includes(expected), expected);
  }
});

test('OAuth stream updates the pending view, closes the popup and announces its terminal connection', async () => {
  let disposed = false;
  let navigated;
  let closed = false;
  const events = [];
  const popup = { document: { body: {} }, location: { replace: (url) => { navigated = url; } },
    close() { closed = true; } };
  const ui = mount({
    window: { screen: { availWidth: 1440, availHeight: 900 }, open: () => popup,
      dispatchEvent: (event) => events.push(event) },
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
  });
  const authorizationUrl = 'https://upass.10jqka.com.cn/oidc/fuyao/authorize';
  const output = ui.render('Account', { account: {
    async start(requester) {
      assert.equal(requester, 'requester');
      return {
        async *[Symbol.asyncIterator]() {
          yield { phase: 'pending', attemptId: 'attempt', authorizationUrl };
          yield { ok: true, phase: 'connected', method: 'oauth' };
        }, dispose() { disposed = true; },
      };
    },
  } }, ['requester', { phase: 'disconnected' }]);
  const connect = nodes(output, (node) => node.type === 'button' && text(node) === '连接账号')[0];
  await connect.props.onClick();
  assert.equal(navigated, authorizationUrl);
  assert.ok(closed);
  assert.ok(disposed);
  assert.deepEqual(ui.updates.filter(({ index }) => index === 1).map(({ value }) => value.phase), ['pending', 'connected']);
  assert.equal(ui.updates.find(({ index }) => index === 1).value.authorizationUrl, undefined);
  assert.equal(events[0].type, 'hithink-finance:account-changed');
  assert.equal(events[0].detail, 'requester');
});

test('financial chart options preserve ranked, zoomed and multi-axis layouts in both host themes', () => {
  for (const [template, count, dark, right, zoomType] of [
    ['ranking', 14, true, 47, 'slider'], ['line', 14, false, 67, 'inside'], ['financial', 5, false, 67, undefined],
  ]) {
    const options = [];
    let disposed = false;
    const ui = mount({
      element: { clientWidth: 640, clientHeight: 300 },
      document: { body: { dataset: dark ? { dsDarkTheme: '' } : {} } },
      getComputedStyle: () => ({ color: '#111', fontFamily: 'sans-serif' }),
      chartEngine: { use() {}, init: () => ({ on() {}, setOption: (option) => options.push(option),
        dispose() { disposed = true; } }) },
      ResizeObserver: class { constructor(callback) { this.callback = callback; } observe() { this.callback(); } disconnect() {} },
      MutationObserver: class { observe() {} disconnect() {} },
    });
    ui.render('FinancialChart', { title: '比较', template, data: {
      labels: Array.from({ length: count }, (_, index) => String(index)),
      plots: [{ name: '价格', field: { format: 'currency', unit: 'CNY' }, values: Array(count).fill(10) },
        { name: '比例', field: { format: 'percent' }, values: Array(count).fill(2) }],
    } });
    const cleanup = ui.flushEffects()[0];
    assert.equal(options[0].grid.right, right);
    assert.equal(options[0].dataZoom?.[0].type, zoomType);
    const axes = template === 'ranking' ? options[0].xAxis : options[0].yAxis;
    assert.equal(axes.length, 2);
    assert.equal(axes[0].axisLabel.color, dark ? '#aeb9c9' : '#526076');
    cleanup();
    assert.ok(disposed);
  }
});
