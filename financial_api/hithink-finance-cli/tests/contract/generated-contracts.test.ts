import { createHash } from 'node:crypto';
import { access, mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { execa } from 'execa';
import { expect, test } from 'vitest';

function normalizeLineEndings(value: string): string {
  return value.replaceAll('\r\n', '\n');
}

test('publishes generated capability and envelope schemas', async () => {
  await expect(access('schemas/capabilities.json')).resolves.toBeUndefined();
  const capabilities = JSON.parse(await readFile('schemas/capabilities.json', 'utf8')) as {
    capabilities: Array<{ id: string }>;
  };
  const ids = capabilities.capabilities.map(({ id }) => id);
  expect(ids.length).toBeGreaterThan(0);
  expect(new Set(ids).size).toBe(ids.length);
  await expect(access('schemas/command-envelope.schema.json')).resolves.toBeUndefined();
  const envelope = JSON.parse(await readFile('schemas/command-envelope.schema.json', 'utf8'));
  expect(
    envelope.oneOf.map(
      (branch: { properties: { ok: { const: boolean } } }) => branch.properties.ok.const,
    ),
  ).toEqual([true, false]);
});

test('checked-in contracts are fresh after line-ending normalization', async () => {
  const output = await mkdtemp(path.join(tmpdir(), 'hithink-contracts-'));
  try {
    await execa('node', ['scripts/generate-contracts.mjs', output]);
    const manifest = JSON.parse(await readFile('skills/manifest.json', 'utf8')) as {
      files: Record<string, string>;
    };
    for (const relative of [
      'schemas/capabilities.json',
      'schemas/command-envelope.schema.json',
      'skills/manifest.json',
      ...Object.keys(manifest.files).map((file) => `skills/${file}`),
    ]) {
      expect(normalizeLineEndings(await readFile(path.join(output, relative), 'utf8'))).toBe(
        normalizeLineEndings(await readFile(relative, 'utf8')),
      );
    }
  } finally {
    await rm(output, { recursive: true, force: true });
  }
}, 30_000);

test('all installed Skill Markdown links resolve within the bundled skill set', async () => {
  const manifest = JSON.parse(await readFile('skills/manifest.json', 'utf8')) as {
    files: Record<string, string>;
  };
  const root = path.resolve('skills');
  for (const relative of Object.keys(manifest.files)) {
    const file = path.join(root, relative);
    const text = await readFile(file, 'utf8');
    for (const match of text.matchAll(/\[[^\]]+\]\(([^)]+)\)/gu)) {
      const target = match[1]!.split('#')[0]!;
      if (!target || /^https?:\/\//u.test(target)) continue;
      const resolved = path.resolve(path.dirname(file), target);
      const targetFile = path.relative(root, resolved).split(path.sep).join('/');
      expect(Object.hasOwn(manifest.files, targetFile), `${relative}: ${target}`).toBe(true);
      await expect(access(resolved)).resolves.toBeUndefined();
    }
  }
});

test('generated Skill manifest pins every owned file by sha256', async () => {
  const manifest = JSON.parse(await readFile('skills/manifest.json', 'utf8')) as {
    files: Record<string, string>;
  };
  expect(Object.keys(manifest.files).length).toBeGreaterThan(0);
  for (const [relative, digest] of Object.entries(manifest.files)) {
    const text = await readFile(path.join('skills', relative), 'utf8');
    expect(createHash('sha256').update(normalizeLineEndings(text)).digest('hex'), relative).toBe(
      digest,
    );
  }
});
