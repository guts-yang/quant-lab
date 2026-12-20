// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { acceptsFramePort, buildInteractiveDocument, buildPageDocument } from '../src/client/workbench-frame.js';
import { customDocument } from '../src/client/custom-view.js';
import { frameParentOrigin } from '../src/client/frame-origin.js';
import { acceptsOfficialBoardPort, connectOfficialBoard, officialBoardDocument } from '../src/client/official-workbench/frame.js';
import { startOfficialBoard } from '../src/client/official-workbench/runtime.js';
import { readOfficialBoard } from '../src/client/official-workbench/remote.js';

function installGlobals(t, values) {
  for (const [name, value] of Object.entries(values)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, name, previous);
      else delete globalThis[name];
    });
  }
}

function node(tag = 'div') {
  return {
    tag, dataset: {}, style: {}, children: [], attributes: {},
    append(...children) { this.children.push(...children); },
    remove() {},
    prepend(...children) { this.children.unshift(...children); },
    replaceChildren(...children) { this.children = children; },
    setAttribute(key, value) { this.attributes[key] = value; },
    addEventListener() {},
    createTHead() { const head = node('thead'); this.append(head); return head; },
    createTBody() { const body = node('tbody'); this.append(body); return body; },
    insertRow() { const row = node('tr'); this.append(row); return row; },
  };
}

function boundFrame(t, origin, slots, inputs = {}, browser = {}) {
  const events = {};
  const messages = [];
  const handshakes = [];
  const port = { postMessage: (value) => messages.push(value), start() {}, close() { this.closed = true; } };
  const transferred = {};
  const document = {
    createElement: (tag) => tag === 'template' ? { content: { querySelectorAll: () => [] } }
      : browser.createElement?.(tag) ?? node(tag),
    querySelectorAll: () => slots,
    querySelector(selector) {
      if (selector === '[') throw new SyntaxError('Invalid selector');
      return inputs[selector];
    },
    addEventListener: (type, listener) => { events[type] = listener; },
  };
  installGlobals(t, { document, location: { origin } });
  const { srcDoc } = buildPageDocument('', 'current');
  const script = srcDoc.match(/<script nonce="current">([\s\S]+)<\/script>/)[1];
  runInNewContext(script, {
    document, MessageChannel: function () { this.port1 = port; this.port2 = transferred; },
    ...browser,
    window: { addEventListener(type, listener) { events[`window:${type}`] = listener; } },
    parent: { postMessage: (...args) => handshakes.push(args) },
  });
  return { port, messages, handshakes, transferred, events };
}

for (const origin of ['https://harness.example:8443', 'http://localhost:3000', 'null', 'file://']) {
  test(`bound frame addresses its parent at ${origin}`, (t) => {
    const slot = node();
    slot.dataset.hfQuery = 'quote';
    const { handshakes, transferred } = boundFrame(t, origin, [slot]);
    assert.equal(handshakes.length, 1);
    assert.equal(handshakes[0][0].token, 'current');
    assert.equal(handshakes[0][1], ['null', 'file://'].includes(origin) ? '*' : origin);
    assert.equal(handshakes[0][2][0], transferred);
  });

  test(`custom view addresses its parent at ${origin}`, (t) => {
    installGlobals(t, { location: { origin } });
    const handshakes = [];
    const root = node('main');
    const document = { querySelector: () => root };
    runInNewContext(customDocument('current').match(/<script>([\s\S]+)<\/script>/)[1], {
      document, MessageChannel: function () { this.port1 = {}; this.port2 = {}; },
      window: { addEventListener() {} }, parent: { postMessage: (...args) => handshakes.push(args) },
    });
    assert.equal(handshakes.length, 1);
    assert.equal(handshakes[0][0].token, 'current');
    assert.equal(handshakes[0][1], ['null', 'file://'].includes(origin) ? '*' : origin);
  });
}

for (const [actual, urlOrigin, expected] of [
  ['null', 'https://harness.example', '*'],
  ['https://harness.example', 'null', 'https://harness.example'],
  ['file://', 'file://', '*'],
]) {
  test(`frame origin follows its host security origin ${actual} over URL origin ${urlOrigin}`, (t) => {
    installGlobals(t, { origin: actual, location: { origin: urlOrigin } });
    assert.equal(frameParentOrigin(), expected);
  });
}

test('bound requests merge declared controls and keep valid fields after an invalid selector', (t) => {
  const slot = (params, windowDays) => ({ dataset: { hfQuery: 'quote', hfParams: JSON.stringify(params), hfWindowDays: windowDays } });
  const input = (value, type = 'text', valid = true) => ({ value, type, matches: () => valid });
  const { port, messages } = boundFrame(t, 'https://harness.example', [
    slot({ broken: '[', ignored: 3, thscode: '#code', empty: '#empty', foreign: '#div' }),
    slot({ count: '#count', ratio: '#range' }, '7'),
  ], {
    '#code': input('600000.SH'), '#empty': input(''), '#div': input('secret', 'text', false),
    '#count': input('2', 'number'), '#range': input('0.5', 'range'),
  });
  port.onmessage({ data: { type: 'refresh' } });
  const { requests } = JSON.parse(JSON.stringify(messages[0]));
  assert.equal(requests.length, 1);
  assert.equal(requests[0].name, 'quote');
  const { 'start-ms': start, 'end-ms': end, ...params } = requests[0].params;
  assert.deepEqual(params, { thscode: '600000.SH', count: 2, ratio: 0.5 });
  assert.equal(end - start, 7 * 86_400_000);
});

test('bound views preserve failure, empty, mismatched, value, JSON and table results', (t) => {
  const fixtures = [
    ['failed', 'value', { ok: false, error: { message: '查询失败' } }, 'p', '查询失败'],
    ['empty', 'json', { ok: true, data: [] }, 'p', '本次查询无匹配数据。'],
    ['mismatch', 'table', { ok: true, data: [1, 'bad'] }, 'p', '返回的数据与此视图绑定不匹配。'],
    ['value', 'value', { ok: true, data: 12 }, 'span', '12'],
    ['json', 'json', { ok: true, data: { value: 2 } }, 'pre', '{\n  "value": 2\n}'],
    ['table', 'table', { ok: true, data: [{ close: 12 }, null, false] }, 'div'],
  ];
  const slots = fixtures.map(([name, view]) => {
    const slot = node();
    slot.dataset = { hfQuery: name, hfView: view };
    return slot;
  });
  const { port } = boundFrame(t, 'https://harness.example', slots);
  port.onmessage({ data: { type: 'results', results: Object.fromEntries(fixtures.map(([name, , result]) => [name, result])) } });
  for (const [index, [, , , tag, text]] of fixtures.entries()) {
    assert.equal(slots[index].children[0].tag, tag);
    if (text !== undefined) assert.equal(slots[index].children[0].textContent, text);
  }
  const grid = slots.at(-1).children[0].children[0];
  assert.equal(grid.tag, 'table');
  assert.equal(grid.children[0].children[0].children[0].textContent, 'close');
  assert.equal(grid.children[1].children.length, 1);
  assert.equal(grid.children[1].children[0].children[0].textContent, '12');
});

function htmlElement(tag, attributes = {}, namespaceURI = 'http://www.w3.org/1999/xhtml') {
  const attrs = new Map(Object.entries(attributes));
  return {
    localName: tag, namespaceURI,
    get id() { return attrs.get('id'); },
    get type() { return attrs.get('type') ?? ''; },
    set type(value) { attrs.set('type', value); },
    get attributes() { return [...attrs].map(([name, value]) => ({ name, value })); },
    hasAttribute: (name) => attrs.has(name),
    removeAttribute: (name) => attrs.delete(name),
    remove() { this.removed = true; },
  };
}

test('static HTML cleaning preserves local data and removes scripts, handlers and external resources', (t) => {
  const elements = [
    htmlElement('a', { href: '#quote', onclick: 'run()', 'data-hf-query': 'quote', 'aria-label': '行情' }),
    htmlElement('img', { src: 'data:image/png;base64,AAAA', onerror: 'run()' }),
    htmlElement('img', { src: 'https://elsewhere.example/image.png' }),
    htmlElement('a', { href: 'javascript:run()' }),
    htmlElement('script'), htmlElement('script', { id: 'hithink-finance-data' }),
    htmlElement('style', {}, 'http://www.w3.org/2000/svg'), htmlElement('iframe'),
    htmlElement('input', { type: 'password' }),
  ];
  installGlobals(t, { document: { createElement: () => ({ content: { querySelectorAll: () => elements } }) } });
  const { scriptsRemoved } = buildPageDocument('fixture');
  assert.equal(scriptsRemoved, 3);
  assert.deepEqual(elements[0].attributes.map(({ name }) => name), ['href', 'data-hf-query', 'aria-label']);
  assert.equal(elements[1].attributes[0].value, 'data:image/png;base64,AAAA');
  assert.deepEqual(elements[2].attributes, []);
  assert.deepEqual(elements[3].attributes, []);
  for (const element of elements.slice(4, 8)) assert.ok(element.removed);
  assert.equal(elements[8].type, 'text');
});

test('interactive HTML retains inline modules and handlers while removing external and foreign scripts', (t) => {
  const elements = [
    htmlElement('script', { type: ' Module ', nonce: 'old', id: 'inline' }),
    htmlElement('script', { src: '/remote.js' }),
    htmlElement('script', { type: 'application/json' }),
    htmlElement('script', {}, 'http://www.w3.org/2000/svg'),
    htmlElement('button', { onclick: 'run()', formaction: 'https://elsewhere.example' }),
  ];
  installGlobals(t, { document: { createElement: () => ({ content: { querySelectorAll: () => elements } }) } });
  buildInteractiveDocument('fixture');
  assert.equal(elements[0].removed, undefined);
  assert.deepEqual(elements[0].attributes, [{ name: 'type', value: 'module' }]);
  for (const element of elements.slice(1, 4)) assert.ok(element.removed);
  assert.deepEqual(elements[4].attributes, [{ name: 'onclick', value: 'run()' }]);
});

test('both frame channels reject wrong origins, windows, tokens and transferred port counts', () => {
  const frame = {};
  for (const [accepts, type] of [[acceptsFramePort, 'hithink-finance:workbench'], [acceptsOfficialBoardPort, 'hithink-finance:official-board']]) {
    const event = { origin: 'null', source: frame, data: { type, token: 'current' }, ports: [{}] };
    assert.ok(accepts(event, frame, 'current'));
    for (const update of [{ origin: 'https://harness.example' }, { source: {} },
      { data: { type, token: 'old' } }, { data: { type: 'foreign', token: 'current' } }, { ports: [] }, { ports: [{}, {}] }]) {
      assert.equal(accepts({ ...event, ...update }, frame, 'current'), false);
    }
  }
});

test('official connection rejects foreign handshakes and retires stale requests before publishing results', async (t) => {
  const listeners = new Map();
  installGlobals(t, { window: {
    addEventListener: (name, listener) => listeners.set(name, listener),
    removeEventListener: (name) => listeners.delete(name),
  } });
  const contentWindow = {};
  const requests = [];
  const messages = [];
  const heights = [];
  const navigation = [];
  let accountOpens = 0;
  const port = { postMessage: (value) => messages.push(value), close() { this.closed = true; } };
  const dispose = connectOfficialBoard({ frame: { contentWindow }, token: 'current',
    load(params, signal) {
      if (params.fail) throw new Error('Connection failed');
      const pending = Promise.withResolvers();
      requests.push({ params, signal, ...pending });
      return pending.promise;
    }, onParams() {}, onHeight: (height) => heights.push(height),
    onOpenAccount: () => accountOpens++, onOpenBoard: (page) => navigation.push(page) });
  const handshake = listeners.get('message');
  const event = { origin: 'null', source: contentWindow,
    data: { type: 'hithink-finance:official-board', token: 'current' }, ports: [port] };
  handshake({ ...event, origin: 'https://foreign.example' });
  handshake({ ...event, source: {} });
  assert.equal(port.onmessage, undefined);
  handshake(event);
  assert.equal(listeners.has('message'), false);
  for (const data of [{ type: 'height', height: 2 }, { type: 'height', height: 99_999 },
    { type: 'height', height: NaN }, { type: 'account' }, { type: 'navigate', page: 'hot-rank' },
    { type: 'load', id: 0, params: {} }, { type: 'load', id: 1, params: [] }]) await port.onmessage({ data });
  assert.deepEqual(heights, [360, 24_000]);
  assert.equal(accountOpens, 1);
  assert.deepEqual(navigation, ['hot-rank']);
  assert.equal(requests.length, 0);
  const first = port.onmessage({ data: { type: 'load', id: 1, params: { stock: '600000.SH' } } });
  const second = port.onmessage({ data: { type: 'load', id: 2, params: { stock: '000001.SZ' } } });
  assert.ok(requests[0].signal.aborted);
  requests[0].resolve({ ok: true, data: 'stale' });
  await first;
  assert.deepEqual(messages, []);
  requests[1].resolve({ ok: true, data: 'current' });
  await second;
  assert.deepEqual(messages, [{ type: 'result', id: 2, result: { ok: true, data: 'current' } }]);
  await port.onmessage({ data: { type: 'load', id: 2, params: {} } });
  assert.equal(requests.length, 2);
  await port.onmessage({ data: { type: 'load', id: 3, params: { fail: true } } });
  assert.equal(messages[1].result.error.message, '暂时无法连接金融数据服务。');
  const closing = port.onmessage({ data: { type: 'load', id: 4, params: {} } });
  dispose();
  assert.ok(requests[2].signal.aborted);
  assert.ok(port.closed);
  requests[2].resolve({ ok: true, data: 'closed' });
  await closing;
  assert.equal(messages.length, 2);
  assert.equal(listeners.size, 0);
});

test('bound line views draw valid points and release observers after replacement or pagehide', (t) => {
  const strokes = [];
  const observers = [];
  const slot = node();
  slot.dataset = { hfQuery: 'history', hfView: 'line', hfX: 'date', hfY: 'close', hfXType: 'date' };
  const { port, events } = boundFrame(t, 'https://harness.example', [slot], {}, {
    createElement(tag) {
      const element = node(tag);
      if (tag === 'canvas') Object.assign(element, { clientWidth: 320, clientHeight: 180, getContext: () => ({
        scale() {}, beginPath() {}, moveTo: (...point) => strokes.push(['move', ...point]),
        lineTo: (...point) => strokes.push(['line', ...point]), stroke() {},
      }) });
      return element;
    },
    getComputedStyle: () => ({ color: 'black', getPropertyValue: () => '' }),
    ResizeObserver: class {
      constructor(draw) { this.draw = draw; observers.push(this); }
      observe() { this.draw(); }
      disconnect() { this.disconnected = true; }
    },
  });
  const show = (data) => port.onmessage({ data: { type: 'results', results: { history: { ok: true, data } } } });
  show([{ date: '2026-11-24', close: 12 }, { date: 'invalid', close: 7 },
    { date: '2026-11-23', close: 10 }, { date: '2026-11-25', close: null }]);
  assert.equal(slot.children[0].tag, 'figure');
  const [canvas, caption] = slot.children[0].children;
  assert.equal(canvas.attributes['aria-label'], '数据走势');
  assert.ok(strokes.some(([method, x]) => method === 'line' && x === 304));
  assert.match(caption.textContent, /10–12$/);
  show([{ date: 'invalid', close: 12 }]);
  assert.ok(observers[0].disconnected);
  assert.equal(slot.children[0].textContent, '本次查询无可绘制的数据。');
  show([{ date: '2026-11-24', close: 12 }]);
  events['window:pagehide']();
  assert.ok(port.closed);
  assert.ok(observers.at(-1).disconnected);
});

for (const origin of ['http://localhost:3000', 'null', 'file://']) {
  test(`official runtime uses its serialized parent origin ${origin}`, (t) => {
    const targets = new Map();
    const document = {
      body: { dataset: { page: 'local-market-panel' } },
      querySelector: (selector) => {
        if (!targets.has(selector)) targets.set(selector, node());
        return targets.get(selector);
      },
      createElement: (tag) => node(tag), addEventListener() {},
    };
    const handshakes = [];
    const port = { postMessage() {} };
    installGlobals(t, {
      location: { origin }, document, window: { addEventListener() {} },
      MessageChannel: function () { this.port1 = port; this.port2 = {}; },
      ResizeObserver: class { observe() {} }, parent: { postMessage: (...args) => handshakes.push(args) },
    });
    const src = officialBoardDocument({ html: '<html><head></head><body><script type="module" src="/runtime.js"></script></body></html>',
      stylesheet: '', runtime: '', token: 'a'.repeat(32), params: {}, withNavigation: false });
    runInNewContext(src.match(/<script nonce="[^"]+">([\s\S]+)<\/script>/)[1], {
      HithinkFinanceBoard: { startOfficialBoard },
    });
    assert.equal(handshakes.length, 1);
    assert.equal(handshakes[0][1], ['null', 'file://'].includes(origin) ? '*' : origin);
    assert.equal(handshakes[0][0].token, 'a'.repeat(32));
  });
}

test('official result consumes one value, closes its iterator and disposes its stream', async () => {
  const calls = [];
  const result = await readOfficialBoard(async () => ({
    [Symbol.asyncIterator]() {
      return { async next() { calls.push('next'); return { value: undefined, done: false }; },
        async return() { calls.push('return'); return { done: true }; } };
    },
    dispose() { calls.push('dispose'); },
  }), new AbortController().signal);
  assert.equal(result, undefined);
  assert.deepEqual(calls, ['next', 'return', 'dispose']);
});

test('official result accepts synchronous streams and unwraps promised values', async () => {
  let closed = false;
  let disposed = false;
  const first = { ok: true };
  const result = await readOfficialBoard(async () => ({
    *[Symbol.iterator]() {
      try { yield Promise.resolve(first); assert.fail('Only the first result is consumed.'); }
      finally { closed = true; }
    },
    dispose() { disposed = true; },
  }), new AbortController().signal);
  assert.equal(result, first);
  assert.ok(closed);
  assert.ok(disposed);
});

test('official result reports an empty or failing stream and always disposes it', async () => {
  for (const failure of [null, new Error('read failed'), new Error('close failed')]) {
    let disposed = 0;
    const stream = {
      [Symbol.asyncIterator]() {
        return { async next() {
          if (failure?.message === 'read failed') throw failure;
          return { done: !failure, value: {} };
        }, async return() { throw failure; } };
      },
      dispose() { disposed++; },
    };
    await assert.rejects(readOfficialBoard(async () => stream, new AbortController().signal),
      failure ?? /ended before returning data/);
    assert.equal(disposed, 1);
  }
});

function customRuntime() {
  const root = node('main');
  const workers = [];
  const port = { close() {} };
  const document = {
    querySelector: () => root,
    createElement(tag) {
      const element = node(tag);
      element.listeners = {};
      element.addEventListener = (name, callback) => { element.listeners[name] = callback; };
      return element;
    },
    createTextNode: (textContent) => ({ textContent }), createDocumentFragment: () => node('fragment'),
  };
  runInNewContext(customDocument('current').match(/<script>([\s\S]+)<\/script>/)[1], {
    document, MessageChannel: function () { this.port1 = port; this.port2 = {}; },
    window: { addEventListener() {} }, parent: { postMessage() {} },
    Worker: class {
      constructor() { workers.push(this); }
      postMessage(value) { this.input = value; }
      terminate() { this.terminated = true; }
    },
    URL: { createObjectURL: () => 'blob:worker', revokeObjectURL() {} }, Blob: class {},
    clearTimeout() {}, setTimeout() {},
  });
  port.onmessage({ data: { rows: [{ close: 12 }], source: 'function render(){}' } });
  return { root, workers };
}

test('custom worker output keeps allowed styles, progress and action buttons', () => {
  const { root, workers } = customRuntime();
  workers[0].onmessage({ data: JSON.stringify({ tag: 'section', label: '行情',
    style: { color: 'red', position: 'fixed', width: 'url(secret)' }, children: [
      { tag: 'progress', max: 100, value: 25 },
      { tag: 'button', action: 'next', pressed: true, children: '下一页' },
    ] }) });
  assert.ok(workers[0].terminated);
  const section = root.children[0];
  assert.equal(section.attributes['aria-label'], '行情');
  assert.deepEqual(JSON.parse(JSON.stringify(section.style)), { color: 'red' });
  const [progress, button] = section.children[0].children;
  assert.equal(progress.max, 100);
  assert.equal(progress.value, 25);
  assert.equal(button.attributes['aria-pressed'], 'true');
  button.listeners.click();
  assert.equal(workers[1].input.action, 'next');
  assert.equal(workers[1].input.rows[0].close, 12);
});

test('custom worker output rejects unsupported tags, excessive trees and invalid messages', () => {
  let deep = { tag: 'div' };
  for (let index = 0; index < 20; index++) deep = { tag: 'div', children: deep };
  for (const data of [JSON.stringify({ tag: 'script', children: 'run()' }), JSON.stringify(deep),
    JSON.stringify({ tag: 'div', children: Array(801).fill('child') }), null, 'x'.repeat(65 * 1024)]) {
    const { root, workers } = customRuntime();
    workers[0].onmessage({ data });
    assert.equal(root.textContent, '自定义组件暂时无法显示，可查看数据表。');
    assert.ok(workers[0].terminated);
  }
});
