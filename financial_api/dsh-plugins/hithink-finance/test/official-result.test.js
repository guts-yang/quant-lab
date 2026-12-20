// @author panhaonan@myhexin.com
import assert from 'node:assert/strict';
import test from 'node:test';
import { readOfficialBoard } from '../src/client/official-workbench/remote.js';

async function nativeFirstResult(open, signal) {
  if (signal.aborted) return undefined;
  let handle;
  const dispose = () => { handle?.dispose(); handle = undefined; };
  signal.addEventListener('abort', dispose, { once: true });
  try {
    const stream = await open();
    if (typeof stream?.dispose !== 'function') throw new Error('Official board stream unavailable');
    handle = stream;
    if (signal.aborted) return undefined;
    for await (const result of stream) return result;
    if (!signal.aborted) throw new Error('Official board stream ended before returning data');
  } finally {
    signal.removeEventListener('abort', dispose);
    dispose();
  }
}

async function consume(read, scenario) {
  const calls = [];
  const abort = new AbortController();
  const promised = (label, value, fail = false) => ({ then(resolve, reject) {
    calls.push(label);
    if (fail) reject(new Error(label));
    else resolve(value);
  } });
  let value = scenario.value;
  if (scenario.promised) value = promised('resolve value', value, scenario.rejectValue);
  const iterator = {
    next() {
      calls.push('next');
      if (scenario.abortDuringRead) abort.abort();
      if (scenario.readError) throw new Error('read failed');
      if (scenario.invalidStep) return null;
      const step = { done: !!scenario.empty, value };
      return scenario.sync ? step : Promise.resolve(step);
    },
    return() {
      calls.push('close');
      if (scenario.close === 'throw') throw new Error('close failed');
      if (scenario.close === 'invalid') return null;
      return { done: true, value: promised('resolve close value', undefined, scenario.close === 'reject-value') };
    },
  };
  if (scenario.close === 'absent') delete iterator.return;
  if (scenario.close === 'null') iterator.return = null;
  const stream = {
    [scenario.sync ? Symbol.iterator : Symbol.asyncIterator]() { calls.push('iterator'); return iterator; },
    dispose() { calls.push('dispose'); },
  };
  if (scenario.sync) stream[Symbol.asyncIterator] = null;
  if (scenario.aborted) abort.abort();
  try {
    const result = await read(async () => { calls.push('open'); return stream; }, abort.signal);
    return { result, calls };
  } catch (error) {
    // Built-in iterator TypeError wording belongs to the JS engine; preserve its type.
    return { error: error.name, message: error instanceof TypeError ? undefined : error.message, calls };
  }
}

for (const sync of [false, true]) {
  for (const value of [undefined, null, 0, { ok: true }]) {
    test(`first ${sync ? 'sync' : 'async'} result preserves ${JSON.stringify(value)} and closes once`, async () => {
      const scenario = { sync, value };
      assert.deepEqual(await consume(readOfficialBoard, scenario), await consume(nativeFirstResult, scenario));
    });
  }
  for (const scenario of [
    { promised: true, value: { ok: true } }, { promised: true, rejectValue: true },
    { empty: true }, { empty: true, promised: true, rejectValue: true },
    { readError: true }, { readError: true, close: 'throw' }, { invalidStep: true }, { close: 'absent' }, { close: 'null' },
    { close: 'throw' }, { close: 'invalid' }, { close: 'reject-value' },
    { aborted: true }, { abortDuringRead: true, value: null },
  ]) {
    test(`first ${sync ? 'sync' : 'async'} result matches native close/error semantics ${JSON.stringify(scenario)}`, async () => {
      assert.deepEqual(await consume(readOfficialBoard, { sync, ...scenario }),
        await consume(nativeFirstResult, { sync, ...scenario }));
    });
  }
}
