import assert from 'node:assert/strict';
import test from 'node:test';
import { renderBoard } from '../src/client/official-workbench/app.js';

function mountContent(t) {
  const content = { innerHTML: '' };
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'document');
  Object.defineProperty(globalThis, 'document', { configurable: true, value: {
    querySelector: (selector) => selector === '#content' ? content : null,
    querySelectorAll: () => [],
  } });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'document', previous);
    else delete globalThis.document;
  });
  return content;
}

test('DCA ticket and highlighted rule use the same percentile boundaries', (t) => {
  const content = mountContent(t);
  for (const [pe, multiplier, hit] of [
    [null, '1.00', 0], [0, '1.50', 1], [20, '1.50', 1],
    [20.01, '1.25', 2], [40, '1.25', 2], [40.01, '1.00', 0],
    [70, '1.00', 0], [70.01, '0.75', 3],
  ]) {
    renderBoard('fund-dca', { signal: { pe_percentile: pe }, quotes: {},
      selection: { fund: 'ETF', base: 100 }, series: [], bars: [] }, {});
    const html = content.innerHTML;
    assert.ok(html.includes(`<strong>¥${Number(multiplier) * 100}</strong>`));
    assert.ok(html.includes(`<dd>× ${multiplier}</dd>`));
    const hits = Array.from(html.matchAll(/class="rule hit"><i>(\d)<\/i>/g), (match) => Number(match[1]));
    assert.deepEqual(hits, hit ? [hit] : [], String(pe));
    assert.equal(html.includes('估值待补，按基础金额测算'), pe === null);
  }
});

test('auction strip uses Shanghai time and keeps 09:30 in the last phase', (t) => {
  const content = mountContent(t);
  t.mock.timers.enable({ apis: ['Date'], now: 0 });
  const phases = ['09:15–09:20', '09:20–09:25', '09:25–09:30'];
  for (const [day, time, phase, expected] of [
    ['02', '09:14', 'live', -1], ['02', '09:15', 'live', 0],
    ['02', '09:20', 'live', 1], ['02', '09:25', 'live', 2],
    ['02', '09:30', 'live', 2], ['02', '09:31', 'live', -1],
    ['02', '09:20', 'closed', -1], ['05', '09:20', 'live', -1],
  ]) {
    t.mock.timers.setTime(Date.parse(`2026-12-${day}T${time}:00+08:00`));
    renderBoard('auction-radar', { phase }, {});
    const active = content.innerHTML.match(/class="active"><b>([^<]+)<\/b>/)?.[1];
    assert.equal(active, phases[expected]);
  }
});

test('stock-sector-index labels distinguish missing, ordered and mixed quotes', (t) => {
  const content = mountContent(t);
  for (const [changes, expected] of [
    [[null, 1, 0], '快照不足，等待方向确认'], [[2, 1, 0], '个股 > 板块 > 指数'],
    [[0, 1, 2], '个股 < 板块 < 指数'], [[1, 1, 1], '方向一致，强弱混合'], [[-1, 2, 0], '方向分化'],
  ]) {
    const quotes = Object.fromEntries(['stock', 'sector', 'index'].map((kind, i) =>
      [kind, { price_change_ratio_pct: changes[i] }]));
    renderBoard('stock-sector-index', {
      quotes, selection: {}, series: ['stock', 'sector', 'index'].map(name => ({ name, data: [] })),
    }, {});
    assert.ok(content.innerHTML.includes(`<strong>${expected}</strong>`));
  }
});

test('hot-stock board escapes names and formats the sign of rank changes', (t) => {
  const content = mountContent(t);
  const data = { day: [], hour: [], history: [], rise: [], coverage: { hour: 'empty' } };
  renderBoard('hot-rank', data, {});
  assert.ok(content.innerHTML.includes('当前暂无关注度变化数据'));
  data.hour.push({ name: '<name>', thscode: '600000.SH', rank: 3, rank_change: 2,
    fast: true, classification: 'rising' });
  renderBoard('hot-rank', data, {});
  assert.ok(content.innerHTML.includes('&lt;name&gt;'));
  assert.ok(content.innerHTML.includes('<b class="up">+2</b>'));
  assert.ok(content.innerHTML.includes('快速升温'));
});

test('anomaly evidence assigns amounts only for a single matching record', (t) => {
  const content = mountContent(t);
  const code = '600000.SH';
  const data = { anomaly: [{ thscode: code, stock_name: '<anomaly>' }],
    dragon: [], quotes: [], selection: { board: 'hot_money' } };
  const evidence = () => {
    renderBoard('dragon-anomaly', data, {});
    return content.innerHTML.split('龙虎榜明细')[0];
  };
  assert.ok(evidence().includes('<td>—</td><td>—</td><td>—</td>'));
  data.dragon.push({ thscode: code, hot_money_item_net_value: 10000, org_net_value: 100,
    hot_money_net_value: -1, net_value: 999 });
  assert.ok(evidence().includes('<span class="up num">1.0万</span>'));
  data.dragon.push({ thscode: code, hot_money_item_net_value: 20000 });
  const ambiguous = evidence();
  assert.ok(ambiguous.includes('同代码上榜'));
  assert.equal(ambiguous.includes('1.0万'), false);
  assert.ok(ambiguous.includes('&lt;anomaly&gt;'));
});
