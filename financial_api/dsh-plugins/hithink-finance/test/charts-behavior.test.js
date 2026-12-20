// Author: panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  barChart, donutChart, klineChart, lineChart, money, number, pct, rankFlowChart, scatterChart,
} from '../src/client/official-workbench/charts.js';

function mountCanvas(t, { heading = '热度排名', dpr = 1 } = {}) {
  const canvases = [], observers = [];
  const bounds = { width: 600, height: 300 };
  const classes = new Set(['empty-chart']);
  const el = {
    classList: { remove: name => classes.delete(name), add: name => classes.add(name) },
    closest: () => heading === null ? null : { querySelector: () => ({ textContent: heading }) },
    replaceChildren: child => { el.child = child; },
    getBoundingClientRect: () => bounds,
  };
  const globals = {
    devicePixelRatio: dpr,
    getComputedStyle: () => ({ getPropertyValue: name => ` ${name}-color ` }),
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; observers.push(this); }
      observe(target) { this.target = target; }
      disconnect() { this.disconnected = true; }
    },
    document: {
      createElement(tag) {
        assert.equal(tag, 'canvas');
        let path = [];
        const ctx = {
          calls: [], strokes: [], globalAlpha: 1, lineWidth: 1,
          beginPath() { path = []; },
          moveTo(x, y) { path.push({ move: true, x, y }); },
          lineTo(x, y) { path.push({ move: false, x, y }); },
          stroke() { this.strokes.push({ path: [...path], color: this.strokeStyle,
            width: this.lineWidth, alpha: this.globalAlpha }); },
          measureText: text => ({ width: String(text).length * 6 }),
        };
        for (const method of ['setTransform', 'clearRect', 'fillText', 'fillRect', 'arc', 'closePath', 'fill']) {
          ctx[method] = (...args) => ctx.calls.push({ method, args, color: ctx.fillStyle, alpha: ctx.globalAlpha });
        }
        const c = { style: {}, attributes: {}, ctx,
          setAttribute(name, value) { this.attributes[name] = value; },
          getContext: kind => { assert.equal(kind, '2d'); return ctx; },
        };
        canvases.push(c);
        return c;
      },
    },
  };
  for (const [name, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, name, previous);
      else delete globalThis[name];
    });
  }
  return { el, canvases, observers, bounds, classes };
}

function near(actual, expected) {
  assert.ok(Math.abs(actual - expected) < 1e-8, `expected ${expected}, received ${actual}`);
}

function bars(count) {
  return Array.from({ length: count }, (_, index) => ({
    timestamp: Date.parse('2026-01-01T00:00:00+08:00') + index * 86_400_000,
    open: index + 0.5, high: index + 2, low: index, close: index + 1, volume: 100,
  }));
}

const movingAverage = ctx => ctx.strokes.find(stroke => stroke.color === '#d6a94a').path;

test('money preserves zero, signed values and inclusive 万/亿 unit boundaries', () => {
  for (const [input, expected] of [
    [0, '0'], ['1234.5', '1,234.5'], [9999, '9,999'], [10000, '1.0万'],
    [-10000, '-1.0万'], [100000000, '1.00亿'], [-250000000, '-2.50亿'],
  ]) assert.equal(money(input), expected);
});

test('number and percent formatting distinguish unavailable values from zero', () => {
  for (const value of [undefined, null, '', 'invalid', NaN, Infinity, -Infinity]) {
    assert.equal(money(value), '—');
    assert.equal(number(value), '—');
    assert.equal(pct(value), '—');
  }
  assert.equal(number(0), '0.00');
  assert.equal(number('12.345', 1), '12.3');
  assert.equal(number(-12.345, 0), '-12');
  assert.equal(pct(0), '0.00%');
  assert.equal(pct('1.25'), '+1.25%');
  assert.equal(pct(-1.25), '-1.25%');
});

test('chart entry points leave absent mounts and empty datasets alone', t => {
  const f = mountCanvas(t);
  for (const chart of [lineChart, barChart, donutChart, scatterChart, rankFlowChart, klineChart]) {
    chart(null, []);
    chart(f.el, []);
  }
  assert.equal(f.canvases.length, 0);
  assert.equal(f.observers.length, 0);
  assert.ok(f.classes.has('empty-chart'));
});

test('redrawing replaces the canvas, disposes the old observer and caps HiDPI scaling', t => {
  const f = mountCanvas(t, { dpr: 3 });
  let initialDisposals = 0;
  f.el._dispose = () => { initialDisposals++; };
  const rows = [{ label: '净流入', value: 12000 }];
  barChart(f.el, rows);
  const first = f.el.child;
  assert.equal(initialDisposals, 1);
  assert.equal(f.classes.has('empty-chart'), false);
  assert.deepEqual(first.attributes, { role: 'img', 'aria-label': '热度排名' });
  assert.deepEqual([first.width, first.height], [1200, 600]);
  assert.deepEqual(first.style, { width: '600px', height: '300px' });
  assert.deepEqual(first.ctx.calls.find(call => call.method === 'setTransform').args, [2, 0, 0, 2, 0, 0]);
  assert.equal(f.observers[0].target, f.el);
  f.bounds.width = 320;
  f.bounds.height = 160;
  f.observers[0].callback();
  assert.deepEqual([first.width, first.height], [640, 320]);
  assert.equal(first.ctx.calls.filter(call => call.method === 'clearRect').length, 2);
  barChart(f.el, rows);
  assert.equal(f.observers[0].disconnected, true);
  assert.notEqual(f.el.child, first);
  assert.equal(f.observers[1].disconnected, undefined);
  f.el._dispose();
  assert.equal(f.observers[1].disconnected, true);
});

test('a chart without a panel heading still has an accessible image label', t => {
  const f = mountCanvas(t, { heading: null, dpr: 0 });
  barChart(f.el, [{ label: '收益', value: 0 }]);
  assert.equal(f.el.child.attributes['aria-label'], '数据图表');
  assert.deepEqual([f.el.child.width, f.el.child.height], [600, 300]);
});

test('bars omit nonnumeric rows while preserving signed percentage labels and colors', t => {
  const f = mountCanvas(t);
  barChart(f.el, [
    { label: '无效', value: 'invalid' }, { label: '上涨', value: 2.5 }, { label: '下跌', value: -1.5 },
  ], { percent: true });
  const ctx = f.el.child.ctx;
  assert.deepEqual(ctx.calls.filter(call => call.method === 'fillText').map(call => call.args[0]),
    ['上涨', '+2.50%', '下跌', '-1.50%']);
  const fills = ctx.calls.filter(call => call.method === 'fillRect');
  assert.deepEqual(fills.map(call => call.color), ['#d9343e', '#079267']);
  assert.ok(fills[0].args[2] > fills[1].args[2]);
});

test('donut allocations normalize positive weights and give negative weights no arc', t => {
  const f = mountCanvas(t);
  donutChart(f.el, [{ label: '空', value: 0 }, { label: '负值', value: -1 }]);
  assert.equal(f.canvases.length, 0);
  donutChart(f.el, [
    { label: '股票', value: 75, color: 'red' }, { label: '现金', value: '25', color: 'blue' },
    { label: '负值', value: -50, color: 'gray' },
  ]);
  const outerArcs = f.el.child.ctx.calls.filter(call => call.method === 'arc').filter((_, index) => index % 2 === 0);
  near(outerArcs[0].args[4] - outerArcs[0].args[3], 1.5 * Math.PI);
  near(outerArcs[1].args[4] - outerArcs[1].args[3], 0.5 * Math.PI);
  near(outerArcs[2].args[4] - outerArcs[2].args[3], 0);
});

test('malformed quote data never schedules chart drawing', t => {
  const f = mountCanvas(t);
  barChart(f.el, [{ label: '坏数据', value: NaN }]);
  scatterChart(f.el, [{ label: '坏数据', x: NaN, y: 1 }]);
  scatterChart(f.el, [{ label: '坏数据', x: 1, y: NaN }]);
  klineChart(f.el, [{ timestamp: NaN, open: 1, high: 2, low: 0, close: 1 }]);
  assert.equal(f.observers.length, 0);
  assert.ok(f.canvases.every(canvas => canvas.ctx.calls.length === 0));
});

test('rebased lines keep missing trading sessions as gaps rather than connecting across them', t => {
  const f = mountCanvas(t);
  const start = Date.parse('2026-01-01T00:00:00+08:00');
  const point = (day, value) => ({ timestamp: start + day * 86_400_000, value });
  lineChart(f.el, [
    { color: 'sparse', data: [point(0, 10), point(2, 11)] },
    { color: 'complete', data: [point(0, 20), point(1, 21), point(2, 22)] },
  ]);
  const lines = f.el.child.ctx.strokes.filter(stroke => ['sparse', 'complete'].includes(stroke.color));
  assert.deepEqual(lines[0].path.map(point => point.move), [true, true]);
  assert.deepEqual(lines[1].path.map(point => point.move), [true, false, false]);
  near(lines[0].path[0].y, lines[1].path[0].y);
  near(lines[0].path[1].y, lines[1].path[2].y);
});

test('rank flow connects adjacent observations and breaks the line across missing ranks', t => {
  const f = mountCanvas(t);
  rankFlowChart(f.el, [
    { label: '连续', ranks: [1, 2, 3] },
    { label: '中间缺失', ranks: [1, null, 3] },
    { label: '首项缺失', ranks: [undefined, 2, 3] },
    { label: '末项缺失', ranks: [1, 2, NaN] },
    { label: '全缺失', ranks: [NaN, Infinity, undefined] },
  ]);
  const ctx = f.el.child.ctx;
  assert.deepEqual(ctx.strokes.map(stroke => stroke.path.map(point => point.move)),
    [[true, false, false], [true, true], [true, false], [true, false], []]);
  assert.deepEqual(ctx.strokes[1].path.map(point => point.x), [74, 510]);
  const labels = ctx.calls.filter(call => call.method === 'fillText').map(call => call.args[0]);
  assert.deepEqual(labels, ['历史', '24H', '小时', '连续', '中间缺失', '首项缺失']);
});

test('rank flow clamps ranks below one and expands its scale beyond the top thirty', t => {
  const f = mountCanvas(t);
  rankFlowChart(f.el, [{ label: '三十名', ranks: [0, 1, 30] }]);
  assert.deepEqual(f.el.child.ctx.strokes[0].path.map(({ x, y }) => [x, y]),
    [[74, 32], [300, 32], [510, 280]]);
  rankFlowChart(f.el, [
    { label: '扩展排名', ranks: [1, 30, 60] }, { label: '异常低值', ranks: [-3, 0, 1] },
  ]);
  const [expanded, clamped] = f.el.child.ctx.strokes;
  near(expanded.path[1].y, 153.89830508474574);
  near(expanded.path[2].y, 280);
  assert.deepEqual(clamped.path.map(point => point.y), [32, 32, 32]);
});

test('rank flow highlights leading rows, cycles colors and restores opacity for labels', t => {
  const f = mountCanvas(t);
  rankFlowChart(f.el, Array.from({ length: 7 }, (_, index) => ({
    label: 'abcdefghij', ranks: [1, 2, 3], ...(index === 0 ? { color: 'custom' } : {}),
  })));
  const ctx = f.el.child.ctx;
  assert.deepEqual(ctx.strokes.map(stroke => stroke.width), [2, 2, 2, 1, 1, 1, 1]);
  assert.deepEqual(ctx.strokes.map(stroke => stroke.alpha), [0.85, 0.85, 0.85, 0.85, 0.85, 0.85, 0.3]);
  assert.equal(ctx.strokes[0].color, 'custom');
  assert.equal(ctx.strokes[1].color, ctx.strokes[6].color);
  const labels = ctx.calls.filter(call => call.method === 'fillText' && call.args[0] === 'abcdefg');
  assert.equal(labels.length, 7);
  assert.ok(labels.every(call => call.alpha === 1));
  assert.equal(ctx.globalAlpha, 1);
});

test('MA20 waits for twenty valid trading bars and starts without a connecting segment', t => {
  const f = mountCanvas(t);
  klineChart(f.el, bars(19));
  assert.deepEqual(movingAverage(f.el.child.ctx), []);
  klineChart(f.el, bars(20));
  const points = movingAverage(f.el.child.ctx);
  assert.equal(points.length, 1);
  assert.equal(points[0].move, true);
  near(points[0].x, 574.5);
  // With closes 1..20, MA20 is 10.5 on the price axis 0..21 (y=206..18).
  near(points[0].y, 112);
});

test('MA20 rolls over the latest twenty closes rather than the full price history', t => {
  const f = mountCanvas(t);
  klineChart(f.el, bars(21));
  const points = movingAverage(f.el.child.ctx);
  assert.deepEqual(points.map(point => point.move), [true, false]);
  // Closes 1..20 average 10.5; closes 2..21 average 11.5 on the 0..22 axis.
  near(points[0].y, 116.27272727272727);
  near(points[1].y, 107.72727272727273);
  assert.ok(points[1].x > points[0].x);
});

test('K-line filters malformed bars before retaining the latest ninety and computing MA20', t => {
  const f = mountCanvas(t);
  const input = bars(100);
  input.splice(15, 0, { ...input[15], timestamp: NaN }, { ...input[15], close: '16' });
  input.push({ ...input.at(-1), high: Infinity });
  const original = structuredClone(input);
  klineChart(f.el, input);
  const ctx = f.el.child.ctx;
  const points = movingAverage(ctx);
  assert.equal(points.length, 71);
  const candles = ctx.strokes.filter(stroke => ['#d9343e', '#079267'].includes(stroke.color));
  assert.equal(candles.length, 90);
  // The visible closes start at 11; the first MA20 is (11 + 30) / 2 = 20.5.
  near(points[0].y, 184.30769230769232);
  near(points.at(-1).y, 39.69230769230769);
  assert.deepEqual(input, original);
});

test('flat K-line prices and zero volume still produce finite coordinates and visible bodies', t => {
  const f = mountCanvas(t);
  klineChart(f.el, bars(20).map(bar => ({ ...bar, open: 10, high: 10, low: 10, close: 10, volume: 0 })));
  const ctx = f.el.child.ctx;
  assert.ok(ctx.strokes.flatMap(stroke => stroke.path).every(point => Number.isFinite(point.x) && Number.isFinite(point.y)));
  const bodies = ctx.calls.filter(call => call.method === 'fillRect' && call.alpha === 1);
  assert.equal(bodies.length, 20);
  assert.ok(bodies.every(call => call.args[3] === 1));
  assert.equal(movingAverage(ctx)[0].y, 18);
});
