import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { expect, test } from 'vitest';
import { execa } from 'execa';

const root = path.resolve('skills/hithink-finance-cli');
const catalog = JSON.parse(await readFile('schemas/capabilities.json', 'utf8')) as {
  capabilities: Array<{
    id: string;
    command: string[];
    source: string;
    endpoint?: string;
    method?: string;
  }>;
};
const remote = catalog.capabilities.filter(({ source }) => source === 'remote');
const manifest = JSON.parse(await readFile('skills/manifest.json', 'utf8')) as {
  files: Record<string, string>;
};
const documents = new Map<string, string>();
for (const name of Object.keys(manifest.files)) {
  if (name.endsWith('.md'))
    documents.set(
      path.resolve('skills', name),
      await readFile(path.resolve('skills', name), 'utf8'),
    );
}
function route(command: string[]) {
  const label = command.join(' ');
  for (const [file, text] of documents) {
    for (const match of text.matchAll(/\[([^\]]+)\]\(([^)]+)\)/gu)) {
      if (match[1] !== label || match[2]!.startsWith('http')) continue;
      const [target, anchor] = match[2]!.split('#');
      const destination = path.resolve(path.dirname(file), target!);
      const content = documents.get(destination);
      expect(content, label).toBeDefined();
      if (anchor) expect(content, label).toContain(`<a id="${anchor}"></a>`);
      return { file: destination, anchor, content: content! };
    }
  }
  throw new Error('No navigable command entry: ' + label);
}

test('all advertised remote commands embed their result fields and business data examples', async () => {
  const map = JSON.parse(await readFile('../docs/api/page-map.json', 'utf8')) as {
    entries: Array<{ id: string; output: string; section_anchor: string }>;
  };
  for (const capability of remote) {
    const target = route(capability.command);
    expect(target.content, capability.id).toContain(
      'hithink-finance ' + capability.command.join(' '),
    );
    const contract = map.entries.find(
      ({ id }) => id === `${capability.method} ${capability.endpoint}`,
    );
    if (contract) {
      const source = await readFile(path.resolve('..', contract.output), 'utf8');
      const start = contract.section_anchor
        ? source.indexOf(`<a id="${contract.section_anchor}">`)
        : 0;
      const next = map.entries
        .filter((entry) => entry.output === contract.output && entry.section_anchor)
        .map((entry) => source.indexOf(`<a id="${entry.section_anchor}">`))
        .filter((index) => index > start);
      const section = source.slice(start, Math.min(source.length, ...next));
      const result = section.slice(section.search(/^#{2,3} (?:返回字段|响应字段)/mu));
      for (const match of result.matchAll(/^\|\s*`([^`]+)`\s*\|/gmu)) {
        if (['code', 'message', 'request_id'].includes(match[1]!)) continue;
        expect(target.content, capability.id + ': ' + match[1]).toContain('`' + match[1] + '`');
      }
      const examples = [...target.content.matchAll(/```json\n([\s\S]*?)\n```/gu)].map((match) =>
        JSON.parse(match[1]!),
      );
      for (const match of section.matchAll(/```json\r?\n([\s\S]*?)\r?\n```/gu)) {
        const example = JSON.parse(match[1]!);
        expect(examples, capability.id).toContainEqual(example.data ?? example);
      }
    } else {
      expect(['fund.indicators-line', 'fund.indicators-table']).toContain(capability.id);
      expect(target.content).toContain('data.data[].values[].idx');
      expect(target.content).toContain('data.indexes[].value_type');
    }
  }
});

test('retains all domain routing pages and closes contract dependencies inside the package', () => {
  const main = documents.get(path.join(root, 'SKILL.md'))!;
  for (const domain of [
    'shared',
    'news',
    'symbol',
    'market',
    'special-data',
    'ipo',
    'financials',
    'index',
    'fund',
    'futures',
    'options',
    'valuation',
    'data',
    'research',
  ]) {
    expect(main).toContain(`](references/${domain}.md)`);
    expect(documents.has(path.join(root, 'references', domain + '.md'))).toBe(true);
  }
  for (const [file, text] of documents) {
    expect(text, file).not.toMatch(
      /github\.com\/.*(?:blob|raw)|fund-indicators-results\.md|参见.*API.*总览/u,
    );
    for (const match of text.matchAll(/\]\(([^)#]+)(?:#[^)]*)?\)/gu)) {
      if (/^https?:/u.test(match[1]!)) continue;
      const target = path.resolve(path.dirname(file), match[1]!);
      expect(documents.has(target), file + ': ' + match[1]).toBe(true);
    }
  }
});

test.each(remote.filter(({ id }) => id.endsWith('-batch')))(
  '$id shares one page with its single-target command and puts the batch example first',
  ({ id, command }) => {
    const single = remote.find((item) => item.id === id.slice(0, -6))!;
    const batchRoute = route(command);
    const singleRoute = route(single.command);
    expect(batchRoute.file).toBe(singleRoute.file);
    expect(batchRoute.anchor).not.toBe(singleRoute.anchor);
    const commands = batchRoute.content.match(/```bash\n([\s\S]*?)```/u)?.[1]?.trim();
    expect(commands?.startsWith('hithink-finance ' + command.join(' ')), id).toBe(true);
    expect(batchRoute.content, id).toContain('10');
    expect(batchRoute.content, id).toContain('data.item');
  },
);

test('native single-or-batch fund metrics recommend the multi-code request first', () => {
  for (const id of ['fund.returns', 'fund.drawdowns']) {
    const capability = remote.find((item) => item.id === id)!;
    const text = route(capability.command).content;
    const first = text.match(/```bash\n([^\n]+)/u)?.[1];
    expect(first).toContain('--thscodes ');
    expect(first).not.toContain('--thscode ');
  }
});

test('common tasks link directly from the primary Skill without a domain detour', () => {
  const main = documents.get(path.join(root, 'SKILL.md'))!;
  for (const command of [
    ['market', 'snapshot'],
    ['fund', 'drawdowns'],
    ['index', 'constituents'],
    ['market', 'history-batch'],
    ['db', 'export'],
  ]) {
    const target = route(command);
    const href =
      'references/' + path.basename(target.file) + (target.anchor ? '#' + target.anchor : '');
    expect(main, command.join(' ')).toContain('](' + href + ')');
  }
  const domainFiles = new Set([
    'shared.md',
    'symbol.md',
    'market.md',
    'fund.md',
    'index.md',
    'financials.md',
    'special-data.md',
    'news.md',
    'futures.md',
    'options.md',
    'ipo.md',
    'valuation.md',
    'data.md',
    'research.md',
  ]);
  for (const capability of remote) {
    const text = route(capability.command).content;
    for (const match of text.matchAll(/\]\(([^)#]+)(?:#[^)]*)?\)/gu)) {
      expect(domainFiles.has(match[1]!), capability.id + ': unnecessary domain backreference').toBe(
        false,
      );
    }
  }
});

test('the primary Skill schema example resolves through the actual CLI', async () => {
  const main = documents.get(path.join(root, 'SKILL.md'))!;
  const id = main.match(/hithink-finance schema ([a-z][a-z.-]+) --format json/u)?.[1];
  expect(id).toBeDefined();
  const result = await execa('node', ['dist/cli/main.js', 'schema', id!, '--format', 'json'], {
    env: { HITHINK_FINANCE_NO_UPDATE_CHECK: '1', HITHINK_FINANCE_NO_WORKER: '1' },
  });
  expect(JSON.parse(result.stdout).data.id).toBe(id);
});
