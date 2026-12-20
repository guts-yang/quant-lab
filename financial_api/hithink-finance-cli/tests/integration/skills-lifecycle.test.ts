import {
  lstat,
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  rm,
  symlink,
  unlink,
  writeFile,
} from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { buildSkillManifest } from '../../src/infrastructure/skills/manifest.js';
import {
  readSkillsLifecycleStatus,
  removeLifecycleSkills,
  syncLifecycleSkills,
} from '../../src/infrastructure/skills/lifecycle.js';
const roots: string[] = [];
vi.mock('node:fs/promises', async (load) => {
  const actual = await load<typeof import('node:fs/promises')>();
  return { ...actual, symlink: vi.fn(actual.symlink), unlink: vi.fn(actual.unlink) };
});
async function fixture() {
  const root = await mkdtemp(path.join(tmpdir(), 'skills-security-'));
  roots.push(root);
  const home = path.join(root, 'home');
  const packageRoot = path.join(root, 'package');
  const paths = {
    configDir: path.join(root, 'config'),
    dataDir: path.join(root, 'data'),
    stateDir: path.join(root, 'state'),
  };
  const source = path.join(packageRoot, 'skills');
  await mkdir(path.join(source, 'hithink-finance-cli'), { recursive: true });
  await writeFile(path.join(source, 'hithink-finance-cli', 'SKILL.md'), 'official');
  await writeFile(
    path.join(source, 'manifest.json'),
    JSON.stringify(await buildSkillManifest(source, '0.2.8')),
  );
  return { root, home, packageRoot, paths, source, options: { homeDir: home } };
}
beforeEach(() => vi.stubEnv('DSH_HOME', undefined));
afterEach(async () => {
  vi.unstubAllEnvs();
  vi.resetAllMocks();
  await Promise.all(roots.splice(0).map((root) => rm(root, { recursive: true, force: true })));
});
test('repairs a missing owned link and status actually verifies its content', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  const link = path.join(f.home, '.agents', 'skills', 'hithink-finance-cli');
  await unlink(link);
  expect((await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).targets[0]?.status).toBe(
    'missing',
  );
  expect((await syncLifecycleSkills(f.packageRoot, f.paths, f.options)).failures).toEqual([]);
  expect((await lstat(link)).isSymbolicLink()).toBe(true);
  expect((await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).targetsVerified).toBe(
    true,
  );
});
test('preserves unknown directories and reports only the failed target', async () => {
  const f = await fixture();
  const directory = path.join(f.home, '.agents', 'skills', 'hithink-finance-cli');
  await mkdir(directory, { recursive: true });
  await writeFile(path.join(directory, 'SKILL.md'), 'user');
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([
    expect.objectContaining({ name: 'universal', status: 'conflict' }),
  ]);
  expect(result.targets.find(({ name }) => name === 'workbuddy')?.status).toBe('ready');
  expect(await readFile(path.join(directory, 'SKILL.md'), 'utf8')).toBe('user');
});
test('does not follow a foreign Skill link during repair or removal', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  const link = path.join(f.home, '.agents', 'skills', 'hithink-finance-cli');
  const outside = path.join(f.root, 'outside');
  await mkdir(outside);
  await writeFile(path.join(outside, 'SKILL.md'), 'user');
  await unlink(link);
  await symlink(outside, link, process.platform === 'win32' ? 'junction' : 'dir');
  expect((await syncLifecycleSkills(f.packageRoot, f.paths, f.options)).failures).toEqual([
    expect.objectContaining({ name: 'universal', status: 'conflict' }),
  ]);
  expect(
    (await removeLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['universal'] }))
      .failures,
  ).toHaveLength(1);
  expect(await readFile(path.join(outside, 'SKILL.md'), 'utf8')).toBe('user');
});
test('rejects a parent junction in an explicitly configured target', async () => {
  const f = await fixture();
  const outside = path.join(f.root, 'outside');
  await mkdir(outside);
  const linked = path.join(f.root, 'alias');
  await symlink(outside, linked, process.platform === 'win32' ? 'junction' : 'dir');
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, {
    ...f.options,
    agents: ['dsh'],
    directory: path.join(linked, 'skills'),
  });
  expect(result.failures).toEqual([expect.objectContaining({ name: 'dsh' })]);
  expect(await readdir(outside)).toEqual([]);
});
test('keeps an explicit DSH directory stable when DSH_HOME later changes', async () => {
  const f = await fixture();
  const first = path.join(f.root, 'dsh-one', 'skills');
  vi.stubEnv('DSH_HOME', path.dirname(first));
  await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'] });
  vi.stubEnv('DSH_HOME', path.join(f.root, 'dsh-two'));
  const updated = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(updated.targets.find(({ name }) => name === 'dsh')?.directory).toBe(first);
  await expect(lstat(path.join(f.root, 'dsh-two'))).rejects.toMatchObject({ code: 'ENOENT' });
});
test('updates every explicitly bound directory and removes each owned link', async () => {
  const f = await fixture();
  const first = path.join(f.root, 'dsh-one', 'skills');
  const second = path.join(f.root, 'dsh-two', 'skills');
  for (const directory of [first, second])
    await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'], directory });
  const status = await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home);
  expect(
    status.targets.filter(({ name }) => name === 'dsh').map(({ directory }) => directory),
  ).toEqual([first, second]);
  await removeLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'] });
  for (const directory of [first, second])
    await expect(lstat(path.join(directory, 'hithink-finance-cli'))).rejects.toMatchObject({
      code: 'ENOENT',
    });
});
test('removing one alias does not break another binding to the same directory', async () => {
  const f = await fixture();
  const directory = path.join(f.home, '.agents', 'skills');
  await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'], directory });
  await removeLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'] });
  expect(await readFile(path.join(directory, 'hithink-finance-cli', 'SKILL.md'), 'utf8')).toBe(
    'official',
  );
});
test('rejects corrupt new package content before changing previous links or state', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  const state = await readFile(path.join(f.paths.configDir, 'skills-targets.json'));
  await writeFile(path.join(f.source, 'hithink-finance-cli', 'SKILL.md'), 'corrupt');
  await expect(syncLifecycleSkills(f.packageRoot, f.paths, f.options)).rejects.toThrow('manifest');
  expect(await readFile(path.join(f.paths.configDir, 'skills-targets.json'))).toEqual(state);
  expect(
    await readFile(
      path.join(f.home, '.agents', 'skills', 'hithink-finance-cli', 'SKILL.md'),
      'utf8',
    ),
  ).toBe('official');
});
test('rolls back links made during a failed target update', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'] });
  await removeLifecycleSkills(f.packageRoot, f.paths, {
    ...f.options,
    agents: ['universal', 'workbuddy'],
  });
  for (const name of ['hithink-finance-two', 'hithink-finance-three']) {
    await mkdir(path.join(f.source, name));
    await writeFile(path.join(f.source, name, 'SKILL.md'), name);
  }
  await rm(path.join(f.source, 'manifest.json'));
  await writeFile(
    path.join(f.source, 'manifest.json'),
    JSON.stringify(await buildSkillManifest(f.source, '0.2.9')),
  );
  const fs = await vi.importActual<typeof import('node:fs/promises')>('node:fs/promises');
  vi.mocked(symlink)
    .mockImplementationOnce(fs.symlink)
    .mockRejectedValueOnce(new Error('injected link failure'));
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([expect.objectContaining({ name: 'dsh', status: 'failed' })]);
  const directory = path.join(f.home, '.dsh', 'skills');
  expect(await readdir(directory)).toEqual(['hithink-finance-cli']);
});
test('migrates an unchanged pre-state WorkBuddy copy and preserves unrelated files', async () => {
  const f = await fixture();
  const root = path.join(f.home, '.workbuddy');
  const directory = path.join(root, 'skills');
  const old = path.join(directory, 'hithink-finance-market');
  await mkdir(old, { recursive: true });
  await writeFile(path.join(old, 'SKILL.md'), 'old');
  const manifest = await buildSkillManifest(directory, '0.1.0');
  await writeFile(
    path.join(root, '.hithink-finance-cli-skills-manifest.json'),
    JSON.stringify(manifest),
  );
  await writeFile(path.join(old, 'notes.md'), 'user');
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([]);
  expect(await readdir(old)).toEqual(['notes.md']);
  expect((await lstat(path.join(directory, 'hithink-finance-cli'))).isSymbolicLink()).toBe(true);
});
test('invalid ownership paths cannot remove files outside a managed Skill', async () => {
  const f = await fixture();
  await mkdir(f.paths.configDir, { recursive: true });
  const protectedFile = path.join(f.root, 'protected.txt');
  await writeFile(protectedFile, 'keep');
  await writeFile(
    path.join(f.paths.configDir, 'skills-targets.json'),
    JSON.stringify({
      version: 1,
      mode: 'auto',
      explicit: [],
      excluded: [],
      targets: {
        codex: {
          delivery: 'copy',
          manifest: {
            protocolVersion: '1',
            cliVersion: '0.1',
            files: { '../../protected.txt': '0'.repeat(64) },
          },
        },
      },
    }),
  );
  await expect(syncLifecycleSkills(f.packageRoot, f.paths, f.options)).rejects.toThrow('state');
  expect(await readFile(protectedFile, 'utf8')).toBe('keep');
});
test('status is read-only even when a legacy policy needs migration', async () => {
  const f = await fixture();
  await mkdir(f.paths.configDir, { recursive: true });
  const file = path.join(f.paths.configDir, 'skills-targets.json');
  const content = JSON.stringify({
    version: 1,
    mode: 'auto',
    explicit: [],
    excluded: [],
    targets: {},
  });
  await writeFile(file, content);
  expect(
    (await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).migration?.completed,
  ).toBe(false);
  expect(await readFile(file, 'utf8')).toBe(content);
  await expect(lstat(f.home)).rejects.toMatchObject({ code: 'ENOENT' });
});

test('records links left by an interrupted rollback so removal can clean them', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  await removeLifecycleSkills(f.packageRoot, f.paths, f.options);
  await mkdir(path.join(f.source, 'hithink-finance-second'));
  await writeFile(path.join(f.source, 'hithink-finance-second', 'SKILL.md'), 'second');
  await rm(path.join(f.source, 'manifest.json'));
  await writeFile(
    path.join(f.source, 'manifest.json'),
    JSON.stringify(await buildSkillManifest(f.source, '0.2.9')),
  );
  const fs = await vi.importActual<typeof import('node:fs/promises')>('node:fs/promises');
  vi.mocked(symlink)
    .mockImplementationOnce(fs.symlink)
    .mockRejectedValueOnce(new Error('link failure'));
  vi.mocked(unlink).mockRejectedValueOnce(new Error('rollback failure'));
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, {
    ...f.options,
    agents: ['dsh'],
  });
  expect(result.failures).toEqual([
    expect.objectContaining({
      name: 'dsh',
      detail: expect.stringContaining('Could not roll back'),
    }),
  ]);
  vi.mocked(unlink).mockImplementation(fs.unlink);
  expect(
    (await removeLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'] }))
      .failures,
  ).toEqual([]);
  expect(await readdir(path.join(f.home, '.dsh', 'skills'))).toEqual([]);
});

test('invalid explicit paths do not migrate or rewrite saved state', async () => {
  const f = await fixture();
  await mkdir(f.paths.configDir, { recursive: true });
  const file = path.join(f.paths.configDir, 'skills-targets.json');
  const content = JSON.stringify({
    version: 1,
    mode: 'auto',
    explicit: ['codex'],
    excluded: [],
    targets: {},
  });
  await writeFile(file, content);
  await expect(
    syncLifecycleSkills(f.packageRoot, f.paths, {
      ...f.options,
      agents: ['codex'],
      directory: 'relative',
    }),
  ).rejects.toThrow('absolute');
  expect(await readFile(file, 'utf8')).toBe(content);
});
