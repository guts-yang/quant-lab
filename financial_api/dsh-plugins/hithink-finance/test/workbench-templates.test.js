import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { officialBoardPages } from '../src/client/official-workbench/pages.js';
import { galleryCases } from '../src/host/cases.mjs';
import { pageQueries, queryArguments } from '../src/host/workbench-data.js';
import { maxPageBytes, pageContent } from '../src/host/workbench-store.js';
import { bundledExamples, getTemplateHtml, getTemplateSample, workbenchTemplates } from '../src/host/workbench-templates.js';

test('workbench preserves the gallery cases and serves their original examples', async () => {
  assert.equal(workbenchTemplates.length, galleryCases.length);
  assert.equal(new Set(workbenchTemplates.map(({ id }) => id)).size, galleryCases.length);
  const bundled = bundledExamples();
  const assets = new Map(bundled.map((asset) => [asset.name, asset]));
  assert.ok(assets.size > 0);
  assert.equal(assets.size, bundled.length);

  for (const [i, template] of workbenchTemplates.entries()) {
    const item = galleryCases[i];
    assert.deepEqual([template.id, template.title, template.category, template.description],
      [item.id, item.title, item.category, item.summary]);
    assert.equal(template.prompt, item.prompt);
    assert.equal(template.previewUrl, item.exampleUrl);
    const html = await getTemplateHtml(template.id);
    const sample = await getTemplateSample(template.id);
    if (!template.applicable) {
      assert.equal(html, undefined);
      assert.equal(sample, undefined);
      assert.equal(template.dataMode, 'live');
      const slug = template.previewUrl ? new URL(template.previewUrl).searchParams.get('page') : template.id;
      assert.ok(officialBoardPages.some(([page, id]) => page === slug && id === template.id));
      continue;
    }

    const name = item.sample ?? new URL(template.previewUrl).pathname.split('/').at(-2);
    const asset = assets.get(name);
    assert.ok(asset, item.id);
    assets.delete(name);
    const source = new URL(`../${asset.path}`, import.meta.url);
    const original = await readFile(source, 'utf8');
    assert.equal(sample, original);
    assert.equal(template.dataMode, 'sample');
    assert.equal(html, sample);
    assert.doesNotMatch(html, /id="hithink-finance-data"/);
    if (item.sample) {
      assert.ok(Buffer.byteLength(html) <= maxPageBytes, item.id);
      assert.deepEqual(pageContent(template.title, html).queries, []);
      const preview = await readFile(new URL('preview.jpg', source));
      assert.deepEqual([...preview.subarray(0, 3)], [0xff, 0xd8, 0xff]);
    }
  }
  assert.equal(assets.size, 0);
  assert.equal(await getTemplateSample('../../not-a-template'), undefined);
});

test('the guide includes an executable, refreshable snapshot declaration', async () => {
  const guide = await readFile(new URL('../skills/hithink-finance-dsh/references/workbench.md', import.meta.url), 'utf8');
  const [binding] = pageQueries(guide);
  assert.ok(binding);
  const { argv } = queryArguments(binding);
  assert.deepEqual(argv.slice(0, -1), ['--source', 'remote', 'market', 'snapshot', '--thscodes']);
  assert.ok(argv.at(-1));
  assert.match(guide, /<button\b[^>]*\bdata-hf-refresh(?=[\s=>])/u);
  assert.match(guide, /<\w+\b(?=[^>]*data-hf-field="data\.timestamp")(?=[^>]*data-hf-view="value")[^>]*data-hf-format="datetime"/u);
});
