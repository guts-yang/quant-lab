// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import { docsExternalUrl, docsFrameName, docsMessageUrl, docsOrigin, openDocsExternal } from '../src/client/docs-external.js';

test('documentation frame identifies its exact Web or Desktop parent origin', () => {
  for (const origin of ['http://127.0.0.1:31874', 'https://harness.example:8443', 'dsh-app://app']) {
    assert.equal(docsFrameName({ origin }), `hithink-finance-dsh-docs|${origin}`);
  }
  for (const origin of [undefined, '', 'null']) {
    assert.equal(docsFrameName({ protocol: 'dsh-app:', origin }), 'hithink-finance-dsh-docs|dsh-app://app');
    assert.equal(docsFrameName({ protocol: 'file:', origin }), 'hithink-finance-dsh-docs');
  }
  assert.equal(docsFrameName(), 'hithink-finance-dsh-docs');
});

test('documentation opens only supported official paths and a single encoded login destination', () => {
  for (const path of ['/admin/', '/login/', '/docs/', '/docs/market/snapshot.html#response', '/playground/#example',
    '/docs/%E8%A1%8C%E6%83%85/#%E5%8F%82%E6%95%B0',
    `/login/?from=${encodeURIComponent('/admin/')}`, `/login/?from=${encodeURIComponent('/docs/market/#response')}`,
    `/login/?from=${encodeURIComponent('/playground/')}`]) {
    assert.equal(docsExternalUrl(path), new URL(path, docsOrigin).href, path);
  }
  for (const path of [null, {}, '', 'https://fuyao.aicubes.cn/admin/', '//elsewhere.test/admin/',
    'https://user:password@fuyao.aicubes.cn/admin/', '/admin/users/', '/playground/other/', '/docs-other/',
    '/admin/?api_key=secret', '/docs/?token=secret', '/login/?token=secret', '/login/?from=/admin/',
    '/login/?from=%2Fadmin%2F&from=%2Fplayground%2F', '/login/?from=%2Fadmin%2F&token=secret',
    '/login/?from=https%3A%2F%2Felsewhere.test%2F', '/login/?from=%2Flogin%2F',
    `/login/?from=${encodeURIComponent('/admin/?api_key=secret')}`, '/docs/../admin/', '/docs/%2e%2e/admin/',
    '/docs/%252e%252e/admin/', '/docs/\\elsewhere.test/', '/docs/%2f/elsewhere.test/', '/docs/%',
    '/docs/\n', '/docs/#token=secret', '/docs/#https://elsewhere.test']) {
    assert.equal(docsExternalUrl(path), null, String(path));
  }
});

test('documentation messages require the visible current frame, official origin and exact message shape', () => {
  const frame = {};
  const message = { origin: docsOrigin, source: frame, data: { type: 'hithink-finance:open-external', path: '/admin/' } };
  assert.equal(docsMessageUrl(message, frame, true), `${docsOrigin}/admin/`);
  assert.equal(docsMessageUrl(message, frame, false), null);
  assert.equal(docsMessageUrl(message, {}, true), null);
  assert.equal(docsMessageUrl(message, null, true), null);
  for (const origin of ['null', 'https://elsewhere.test', `${docsOrigin}.elsewhere.test`]) {
    assert.equal(docsMessageUrl({ ...message, origin }, frame, true), null);
  }
  for (const data of [null, [], '/admin/', { type: 'other', path: '/admin/' },
    { type: message.data.type }, { ...message.data, apiKey: 'secret' }, { ...message.data, path: '//elsewhere.test' }]) {
    assert.equal(docsMessageUrl({ ...message, data }, frame, true), null);
  }
});

test('web navigation detaches the opener before visiting the official site and detects blocked windows', () => {
  const calls = [];
  const popup = { opener: {}, location: { replace(url) { assert.equal(popup.opener, null); calls.push(url); } } };
  const browser = { open(...args) { calls.push(args); return popup; } };
  const url = `${docsOrigin}/admin/`;
  assert.equal(openDocsExternal(browser, url, false), true);
  assert.deepEqual(calls, [['about:blank', '_blank'], url]);
  assert.equal(openDocsExternal({ open: () => null }, url, false), false);
  assert.equal(openDocsExternal({ open() { throw new Error('blocked'); } }, url, false), false);
  let closed = false;
  assert.equal(openDocsExternal({ open: () => ({ set opener(_value) { throw new Error('denied'); },
    close() { closed = true; } }) }, url, false), false);
  assert.equal(closed, true);
});

test('desktop delegates directly to the system browser even when Electron returns null', () => {
  const calls = [];
  const url = `${docsOrigin}/playground/`;
  assert.equal(openDocsExternal({ open(...args) { calls.push(args); return null; } }, url, true), true);
  assert.deepEqual(calls, [[url, '_blank', 'noopener,noreferrer']]);
  assert.equal(openDocsExternal({ open() { throw new Error('unavailable'); } }, url, true), false);
  for (const rejected of ['https://elsewhere.test/', `${docsOrigin}.elsewhere.test/admin/`, `${docsOrigin}/admin/?token=secret`]) {
    assert.equal(openDocsExternal({ open() { assert.fail('Invalid URL must not open.'); } }, rejected, true), false);
  }
});
