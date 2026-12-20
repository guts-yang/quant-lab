import { mkdtemp, mkdir, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, expect, test, vi } from 'vitest';
// @ts-expect-error Maintainer script is plain JavaScript.
import { resolveNpmCli, runNpm } from '../../scripts/npm-runner.mjs';

const roots: string[] = [];

async function fixture() {
  const root = await mkdtemp(path.join(tmpdir(), 'finance-npm-runner-'));
  roots.push(root);
  return root;
}

afterEach(async () => {
  vi.unstubAllEnvs();
  await Promise.all(roots.splice(0).map((root) => rm(root, { recursive: true, force: true })));
});

test('uses the selected npm CLI with the current Node without interpreting shell arguments', async () => {
  const root = await fixture();
  const selected = path.join(root, 'standalone npm', 'bin', 'npm-cli.js');
  await mkdir(path.dirname(selected), { recursive: true });
  await writeFile(selected, 'console.log(JSON.stringify(process.argv.slice(2)));');
  vi.stubEnv('npm_execpath', selected);
  vi.stubEnv('PATH', root);
  const args = ['run', 'verify', 'spaces & shell | characters', '$(whoami)'];
  expect(JSON.parse(runNpm(args, { encoding: 'utf8' }))).toEqual(args);
});

test('direct Node entry finds npm from its installation and ignores an unrelated PATH', async () => {
  const root = await fixture();
  const binary = path.join(root, 'bin', path.basename(process.execPath));
  const npm = path.join(root, 'lib', 'node_modules', 'npm', 'bin', 'npm-cli.js');
  await mkdir(path.dirname(binary), { recursive: true });
  await mkdir(path.dirname(npm), { recursive: true });
  await writeFile(binary, 'node fixture');
  await writeFile(npm, 'npm fixture');
  vi.stubEnv('PATH', root);
  expect(resolveNpmCli(binary, undefined)).toBe(await realpath(npm));
});

test('packs with npm when a parent pnpm script sets npm_execpath to pnpm.cjs', async () => {
  const root = await fixture();
  const pnpm = path.join(root, 'pnpm.cjs');
  await writeFile(pnpm, 'throw new Error("pnpm received an npm command");');
  await writeFile(
    path.join(root, 'package.json'),
    JSON.stringify({ name: 'runner-fixture', version: '1.0.0' }),
  );
  vi.stubEnv('npm_execpath', pnpm);
  const output = runNpm(['pack', '--json', '--ignore-scripts', '--pack-destination', root], {
    cwd: root,
    encoding: 'utf8',
  });
  expect(JSON.parse(output)).toMatchObject([{ filename: 'runner-fixture-1.0.0.tgz' }]);
});

test('fails clearly when npm cannot be found beside Node and rejects a relative runner', async () => {
  const root = await fixture();
  const binary = path.join(root, path.basename(process.execPath));
  await writeFile(binary, 'node fixture');
  expect(() => resolveNpmCli(binary, undefined)).toThrow('npm');
  expect(() => resolveNpmCli(binary, 'relative/npm-cli.js')).toThrow('absolute');
});
