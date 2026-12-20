// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { readSingleLinkText } from '../src/host/workspace-file.js';

async function fixture(t) {
  const directory = await fs.mkdtemp(path.join(tmpdir(), 'dsh-file-identity-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const file = path.join(directory, 'source.txt');
  await fs.writeFile(file, '\uFEFF金融数据');
  return { directory, file };
}

function syntheticWindowsIdentity(t, alter = () => ({})) {
  const nativeOpen = fs.open;
  const nativeLstat = fs.lstat;
  const opened = [];
  t.mock.method(fs, 'lstat', async (...args) => {
    const metadata = await nativeLstat(...args);
    return Object.assign(metadata, { dev: 0n });
  });
  t.mock.method(fs, 'open', async (...args) => {
    const handle = await nativeOpen(...args);
    const record = { ordinal: opened.length + 1, closed: false, stats: 0 };
    opened.push(record);
    return {
      async stat(...options) {
        const metadata = await handle.stat(...options);
        record.stats++;
        return Object.assign(metadata, alter(record, metadata));
      },
      read: handle.read.bind(handle),
      async close() { await handle.close(); record.closed = true; },
    };
  });
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
  return opened;
}

const read = (file, directory, options = {}) => readSingleLinkText(file, directory,
  new AbortController().signal, { maxBytes: 100, ...options });

test('stable single-link UTF-8 files read normally and preserve a requested BOM', async (t) => {
  const { directory, file } = await fixture(t);
  assert.equal(await read(file, directory), '金融数据');
  assert.equal(await read(file, directory, { preserveBom: true }), '\uFEFF金融数据');
  await assert.rejects(read(file, directory, { maxBytes: 1 }), /size limit/);
});

test('stable fixtures outside the root and hard-linked files remain unreadable', async (t) => {
  const { directory, file } = await fixture(t);
  const child = path.join(directory, 'workspace');
  await fs.mkdir(child);
  await assert.rejects(read(file, child), /outside the workspace/);
  const hard = path.join(directory, 'linked.txt');
  await fs.link(file, hard);
  await assert.rejects(read(hard, directory), /regular file with one link/);
});

test('Windows missing-device metadata is completed by closed read-only probes', { skip: process.platform !== 'win32' }, async (t) => {
  const { directory, file } = await fixture(t);
  const handles = syntheticWindowsIdentity(t);
  assert.equal(await read(file, directory), '金融数据');
  assert.equal(handles.length, 3);
  assert.ok(handles.every(({ closed }) => closed));
});

for (const ordinal of [2, 3]) {
  for (const field of ['dev', 'ino', 'nlink']) {
    test(`Windows complete identity rejects ${field} changes at handle ${ordinal}`, { skip: process.platform !== 'win32' }, async (t) => {
      const { directory, file } = await fixture(t);
      const handles = syntheticWindowsIdentity(t, (record, metadata) => record.ordinal === ordinal
        ? { [field]: metadata[field] + 1n } : {});
      await assert.rejects(read(file, directory), /File identity changed/);
      assert.ok(handles.every(({ closed }) => closed));
    });
  }
}

for (const field of ['size', 'mtimeNs']) {
  test(`Windows path probe rejects changed ${field}`, { skip: process.platform !== 'win32' }, async (t) => {
    const { directory, file } = await fixture(t);
    const handles = syntheticWindowsIdentity(t, (record, metadata) => record.ordinal === 1
      ? { [field]: metadata[field] + 1n } : {});
    await assert.rejects(read(file, directory), /File identity changed/);
    assert.ok(handles.every(({ closed }) => closed));
  });
}

test('Windows path probe rejects a changed canonical path and always closes', { skip: process.platform !== 'win32' }, async (t) => {
  const { directory, file } = await fixture(t);
  const nativeRealpath = fs.realpath;
  let reads = 0;
  const handles = syntheticWindowsIdentity(t);
  t.mock.method(fs, 'realpath', async (...args) => {
    const canonical = await nativeRealpath(...args);
    return ++reads === 2 ? path.join(directory, 'different.txt') : canonical;
  });
  syncBuiltinESMExports();
  await assert.rejects(read(file, directory), /File identity changed/);
  assert.ok(handles.every(({ closed }) => closed));
});

for (const field of ['size', 'mtimeNs', 'dev']) {
  test(`Windows reader rejects changed ${field} after reading`, { skip: process.platform !== 'win32' }, async (t) => {
    const { directory, file } = await fixture(t);
    const handles = syntheticWindowsIdentity(t, (record, metadata) => record.ordinal === 2 && record.stats === 2
      ? { [field]: metadata[field] + 1n } : {});
    await assert.rejects(read(file, directory), /File identity changed during reading/);
    assert.ok(handles.every(({ closed }) => closed));
  });
}

for (const code of ['EPERM', 'ENOENT']) {
  test(`Windows path probe closes on ${code} and preserves the error`, { skip: process.platform !== 'win32' }, async (t) => {
    const { directory, file } = await fixture(t);
    const failure = Object.assign(new Error('Unable to stat the probe'), { code });
    const handles = syntheticWindowsIdentity(t, () => { throw failure; });
    await assert.rejects(read(file, directory), error => error === failure);
    assert.ok(handles.length > 0 && handles.every(({ closed }) => closed));
  });
}
