import { Command } from 'commander';
import os from 'node:os';
import path from 'node:path';
import { PassThrough } from 'node:stream';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { afterEach, expect, test, vi } from 'vitest';
import { createCliContext } from '../../src/cli/context.js';
import { registerSkillsCommands } from '../../src/commands/skills/index.js';
import { buildSkillManifest } from '../../src/infrastructure/skills/manifest.js';
import {
  environmentSkillSelection,
  removeSkills,
  syncSkills,
} from '../../src/infrastructure/skills/installer.js';
import { localCapabilities } from '../../src/contracts/local-capabilities.js';

const roots: string[] = [];
async function fixture() {
  const root = await mkdtemp(path.join(os.tmpdir(), 'skills-command-'));
  roots.push(root);
  const home = path.join(root, 'home');
  vi.spyOn(os, 'homedir').mockReturnValue(home);
  for (const name of [
    'APPDATA',
    'LOCALAPPDATA',
    'XDG_CONFIG_HOME',
    'XDG_DATA_HOME',
    'XDG_STATE_HOME',
  ])
    vi.stubEnv(name, path.join(root, name));
  vi.stubEnv('DSH_HOME', undefined);
  vi.stubEnv('HITHINK_FINANCE_SKILLS_AGENTS', undefined);
  vi.stubEnv('HITHINK_FINANCE_SKILLS_INSTALL', undefined);
  vi.spyOn(process.stderr, 'write').mockImplementation(() => true);
  const packageRoot = path.join(root, 'package');
  const source = path.join(packageRoot, 'skills');
  await mkdir(path.join(source, 'hithink-finance-cli'), { recursive: true });
  await writeFile(path.join(source, 'hithink-finance-cli', 'SKILL.md'), '# CLI');
  await writeFile(
    path.join(source, 'manifest.json'),
    JSON.stringify(await buildSkillManifest(source, '0.2.9')),
  );
  async function run(...args: string[]) {
    const stdout = new PassThrough();
    const chunks: Buffer[] = [];
    stdout.on('data', (chunk: Buffer) => chunks.push(chunk));
    const context = createCliContext(['--format', 'json'], {
      stdout: stdout as NodeJS.WriteStream,
    });
    const command = new Command().exitOverride();
    command.configureOutput({ writeErr: () => undefined });
    registerSkillsCommands(command, context, packageRoot);
    await command.parseAsync(['skills', ...args], { from: 'user' });
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  }
  return { root, home, packageRoot, run };
}
afterEach(async () => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  await Promise.all(roots.splice(0).map((root) => rm(root, { recursive: true, force: true })));
});

test('sync, status and removal describe actual bound files', async () => {
  const f = await fixture();
  const directory = path.join(f.root, 'custom', 'skills');
  const synced = await f.run('sync', '--agent', 'dsh', '--directory', directory, '--repair');
  expect(synced.data.targets).toEqual(['universal', 'workbuddy', 'dsh']);
  expect(synced.data.mode).toBe('repair');
  expect(await readFile(path.join(directory, 'hithink-finance-cli', 'SKILL.md'), 'utf8')).toBe(
    '# CLI',
  );
  const status = await f.run('status');
  expect(status.data.skill_count).toBe(1);
  expect(status.data.targets_verified).toBe(true);
  expect((await f.run('remove', '--agent', 'dsh')).data.targets).toEqual(['dsh']);
  await f.run('remove');
  vi.stubEnv('HITHINK_FINANCE_SKILLS_INSTALL', '1');
  expect((await f.run('sync')).data.targets).toEqual([]);
  expect((await f.run('status')).data.strategy.mode).toBe('disabled');
  vi.stubEnv('HITHINK_FINANCE_SKILLS_INSTALL', undefined);
  expect((await f.run('sync')).data.targets).toEqual(['universal', 'workbuddy']);
});

test.each([
  ['sync', '--agent', 'unknown'],
  ['sync', '--agent', 'auto'],
  ['sync', '--directory', 'relative'],
  ['sync', '--agent', 'dsh', '--directory', 'relative'],
  ['sync', '--copy'],
])('rejects unsupported or incomplete target selection: %s %s', async (...args) => {
  const f = await fixture();
  await expect(f.run(...args)).rejects.toBeDefined();
});

test('sync and remove report a user-owned target conflict', async () => {
  const f = await fixture();
  await f.run('sync');
  const target = path.join(f.home, '.agents', 'skills', 'hithink-finance-cli');
  await rm(target, { recursive: true });
  await mkdir(target);
  await writeFile(path.join(target, 'SKILL.md'), 'user');
  await expect(f.run('sync')).rejects.toMatchObject({ code: 'SKILLS_SYNC_PARTIAL' });
  await expect(f.run('remove', '--agent', 'universal')).rejects.toMatchObject({
    code: 'SKILLS_REMOVE_PARTIAL',
  });
  expect(await readFile(path.join(target, 'SKILL.md'), 'utf8')).toBe('user');
});

test('installation environment appends named bindings and validates all values', async () => {
  const f = await fixture();
  vi.stubEnv('HITHINK_FINANCE_SKILLS_AGENTS', 'claude-code,dsh');
  expect((await f.run('sync')).data.targets).toEqual([
    'universal',
    'workbuddy',
    'claude-code',
    'dsh',
  ]);
  expect(environmentSkillSelection({})).toEqual({});
  expect(environmentSkillSelection({ HITHINK_FINANCE_SKILLS_AGENTS: ' codex,codex ' })).toEqual({
    agents: ['codex'],
  });
  for (const value of ['', 'auto', 'codex,', 'unknown'])
    expect(() => environmentSkillSelection({ HITHINK_FINANCE_SKILLS_AGENTS: value })).toThrow(
      'named Agent',
    );
  const aborted = AbortSignal.abort();
  expect((await syncSkills(f.packageRoot, aborted)).code).toBe(1);
  expect((await removeSkills(f.packageRoot, aborted)).code).toBe(1);
  expect(
    localCapabilities.find(({ id }) => id === 'skills.sync')?.options.map(({ flags }) => flags),
  ).toEqual(['--agent <name>', '--directory <absolute-path>', '--repair']);
});
