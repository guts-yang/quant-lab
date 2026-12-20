// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import { startOfficialBoard } from '../src/client/official-workbench/runtime.js';

function element(tag = 'div') {
  const node = {
    tag, children: [], attributes: {}, events: {}, dataset: {}, textContent: '', innerHTML: '',
    append(...nodes) { this.children.push(...nodes); },
    prepend(...nodes) { this.children.unshift(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; this.innerHTML = ''; },
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(name, listener) { this.events[name] = listener; },
  };
  return node;
}

function fixture(t, page = 'fund-dca', params = {}) {
  const roots = Object.fromEntries(['content', 'mode', 'updated', 'refresh', 'nav', 'countdown', 'query']
    .map(id => [id, element()]));
  const sent = [], events = {};
  const port = { postMessage: message => sent.push(message), close() {} };
  let entries = [];
  const globals = {
    document: {
      body: { dataset: { page }, getBoundingClientRect: () => ({ height: 500 }) },
      querySelector: selector => roots[selector.slice(1)] ?? null,
      querySelectorAll: () => [], createElement: element, addEventListener() {},
    },
    window: { addEventListener: (name, listener) => { events[name] = listener; } },
    parent: { postMessage() {} },
    MessageChannel: function () { this.port1 = port; this.port2 = {}; },
    ResizeObserver: class { observe() {} disconnect() {} },
    FormData: class { [Symbol.iterator]() { return entries[Symbol.iterator](); } },
  };
  t.after(() => events.pagehide?.());
  for (const [name, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, name, previous);
      else delete globalThis[name];
    });
  }
  startOfficialBoard({ token: 'a'.repeat(32), params, withNavigation: false, parentOrigin: 'https://harness.example' });
  return { roots, sent, port,
    submit(values) {
      entries = values;
      roots.query.children[0].events.submit({ preventDefault() {} });
    },
    result(result) {
      port.onmessage({ data: { type: 'result', id: sent.findLast(message => message.type === 'load').id, result } });
    },
  };
}

test('official query form preserves selector options, number constraints and supplied zero values', t => {
  const f = fixture(t, 'fund-dca', { base: '0', day: '28', frequency: 'weekly' });
  const controls = Object.fromEntries(f.roots.query.children[0].children
    .filter(group => group.children.length === 2).map(group => [group.children[1].attributes.name, group.children[1]]));
  assert.deepEqual(Object.keys(controls), ['index', 'fund', 'base', 'frequency', 'day']);
  assert.equal(controls.index.value, '000300.SH');
  assert.equal(controls.base.type, 'number');
  assert.equal(controls.base.value, '0');
  assert.equal(controls.base.min, '1');
  assert.equal(controls.base.step, '0.01');
  assert.deepEqual([controls.day.min, controls.day.max, controls.day.value], ['1', '28', '28']);
  assert.equal(controls.frequency.tag, 'select');
  assert.deepEqual(controls.frequency.children.map(option => [option.attributes.value, option.textContent]),
    [['monthly', '每月'], ['weekly', '每周']]);
  assert.equal(controls.frequency.value, 'weekly');
});

test('official form submissions trim strings, keep zero and preserve native File conversion', t => {
  const f = fixture(t);
  f.submit([['fund', ' 510300.SH '], ['base', ' 0 '], ['empty', '  '], ['file', new File(['sample'], 'sample.txt')]]);
  assert.deepEqual(f.sent.at(-1).params, { fund: '510300.SH', base: '0', file: '[object File]' });
  assert.equal(f.sent.at(-1).id, 2);
  assert.equal(f.roots.refresh.disabled, true);
});

for (const [code, title, actionLabel, mode, account] of [
  ['AUTH_EXPIRED', '连接金融数据账号', '打开账号', '待连接', true],
  ['FINANCE_WORKBENCH_LOCAL_UNAVAILABLE', '准备本地数据', '打开设置', '查询失败', true],
  ['UPSTREAM_NETWORK_FAILURE', '暂时无法加载看板', '重试', '查询失败', false],
]) {
  test(`official error ${code} keeps the matching title, status and recovery action`, t => {
    const f = fixture(t);
    f.result({ ok: false, error: { code, message: '<原始错误>' } });
    const card = f.roots.content.children[0];
    assert.equal(card.children[0].textContent, title);
    assert.equal(card.children[1].textContent, '<原始错误>');
    assert.equal(card.children[2].textContent, actionLabel);
    assert.equal(card.attributes.role, 'alert');
    assert.equal(f.roots.mode.textContent, mode);
    assert.equal(f.roots.refresh.disabled, false);
    card.children[2].events.click();
    assert.equal(f.sent.at(-1).type, account ? 'account' : 'load');
  });
}

test('official refresh failures retain the previous result while auth failures clear it', t => {
  const f = fixture(t, 'local-market-panel');
  f.result({ ok: true, data: { selection: { start: '2026-01-01', end: '2026-01-02' }, coverage: [], rows: [],
    status: 'ok', generated_at: Date.parse('2026-01-01T01:20:30Z') } });
  const html = f.roots.content.innerHTML;
  assert.match(html, /本地数据/);
  assert.equal(f.roots.mode.textContent, '本地查询');
  assert.equal(f.roots.updated.textContent, '查询时间 09:20:30');
  f.roots.refresh.events.click();
  f.result({ ok: false, error: { code: 'UPSTREAM_NETWORK_FAILURE' } });
  assert.equal(f.roots.content.innerHTML, html);
  assert.equal(f.roots.content.children[0].children[0].textContent, '更新失败，显示上次查询结果');
  f.roots.refresh.events.click();
  f.result({ ok: false, error: { code: 'AUTH_LOGIN_REQUIRED' } });
  assert.equal(f.roots.content.innerHTML, '');
  assert.equal(f.roots.updated.textContent, '');
  assert.equal(f.roots.content.children[0].children[0].textContent, '连接金融数据账号');
});

test('source freshness favors the data timestamp and otherwise uses Shanghai query time', t => {
  const f = fixture(t, 'local-market-panel');
  f.result({ ok: true, data: { selection: {}, coverage: [], rows: [], status: 'partial',
    freshness: [
      { label: '行情', source: 'remote', status: 'ok', updated_at: Date.parse('2026-01-01T01:20:30Z'), fetched_at: Date.parse('2026-01-01T02:30:40Z') },
      { label: '覆盖', source: 'local', status: 'empty', fetched_at: Date.parse('2026-01-01T02:30:40Z') },
      { label: '未知', status: 'unknown' },
    ],
  } });
  const items = f.roots.content.children.at(-1).children[1].children;
  assert.match(items[0].textContent, /行情 · 远端数据 · 已返回 · 数据时间/);
  assert.ok(!items[0].textContent.includes('查询时间'));
  assert.equal(items[1].textContent, '覆盖 · 本地数据 · 暂无数据 · 查询时间 10:30:40');
  assert.equal(items[2].textContent, '未知 · 暂不可用');
});
