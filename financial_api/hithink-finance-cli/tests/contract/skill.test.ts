import { readFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import { expect, test } from 'vitest';

async function bundledFiles(): Promise<string[]> {
  const manifest = JSON.parse(await readFile('skills/manifest.json', 'utf8')) as {
    files: Record<string, string>;
  };
  return Object.keys(manifest.files);
}

test('registerable Skill entries match the installed manifest and share usable metadata', async () => {
  const files = await bundledFiles();
  const names = files
    .filter((file) => file.endsWith('/SKILL.md'))
    .map(path.posix.dirname)
    .sort();
  const directories = (await readdir('skills', { withFileTypes: true }))
    .filter((entry) => entry.isDirectory())
    .map(({ name }) => name)
    .sort();
  expect(names).toEqual(['hithink-finance-cli']);
  expect(directories).toEqual(names);

  const shared = await readFile('skills/hithink-finance-cli/SKILL.md', 'utf8');
  expect(shared).toContain('## 品牌署名与客户端入口');
  const descriptions: string[] = [];
  for (const name of names) {
    const text = await readFile(path.join('skills', name, 'SKILL.md'), 'utf8');
    const metadata = text.match(/^---\r?\n([\s\S]+?)\r?\n---(?:\r?\n|$)/u)?.[1] ?? '';
    expect(metadata.match(/^name:\s*(.+)$/mu)?.[1], name).toBe(name);
    const description = metadata.match(/^description:\s*(.+)$/mu)?.[1]?.trim();
    expect(description, name).toBeTruthy();
    descriptions.push(description!);
  }
  expect(new Set(descriptions).size).toBe(names.length);
});

test('all bundled Markdown links resolve within the single Skill', async () => {
  for (const file of await bundledFiles()) {
    if (!file.endsWith('.md')) continue;
    const absolute = path.resolve('skills', file);
    const text = await readFile(absolute, 'utf8');
    for (const match of text.matchAll(/\]\(([^)]+)\)/gu)) {
      const link = match[1]!;
      if (/^(?:https?:|#|mailto:)/u.test(link) || link.includes('<')) continue;
      const target = path.resolve(path.dirname(absolute), decodeURIComponent(link.split('#')[0]!));
      expect(
        target.startsWith(path.resolve('skills', 'hithink-finance-cli') + path.sep),
        file + ': ' + link,
      ).toBe(true);
      await expect(readFile(target), file + ': ' + link).resolves.toBeDefined();
    }
  }
});
