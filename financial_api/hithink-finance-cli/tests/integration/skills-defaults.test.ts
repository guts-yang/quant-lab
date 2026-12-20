import { lstat, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, expect, test } from 'vitest';
import { buildSkillManifest } from '../../src/infrastructure/skills/manifest.js';
import {
  readSkillsLifecycleStatus,
  removeLifecycleSkills,
  syncLifecycleSkills,
  type SkillsLifecyclePaths,
} from '../../src/infrastructure/skills/lifecycle.js';

const roots: string[] = [];
async function fixture() {
  const root = await mkdtemp(path.join(tmpdir(), 'skills-defaults-'));
  roots.push(root);
  const packageRoot = path.join(root, 'package');
  const home = path.join(root, 'home');
  const paths: SkillsLifecyclePaths = {
    configDir: path.join(root, 'config'),
    dataDir: path.join(root, 'data'),
    stateDir: path.join(root, 'state'),
  };
  await mkdir(path.join(packageRoot, 'skills', 'hithink-finance-cli'), { recursive: true });
  await writeFile(path.join(packageRoot, 'skills', 'hithink-finance-cli', 'SKILL.md'), 'new-v1');
  await writeFile(
    path.join(packageRoot, 'skills', 'manifest.json'),
    JSON.stringify(await buildSkillManifest(path.join(packageRoot, 'skills'), '0.2.8')),
  );
  return { root, packageRoot, home, paths, options: { homeDir: home } };
}
afterEach(async () => {
  await Promise.all(roots.splice(0).map((root) => rm(root, { recursive: true, force: true })));
});

test('first sync links only the two defaults even when other Agents exist', async () => {
  const f = await fixture();
  await mkdir(path.join(f.home, '.claude', 'projects'), { recursive: true });
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([]);
  expect(result.targets.map(({ name }) => name)).toEqual(['universal', 'workbuddy']);
  for (const root of ['.agents', '.workbuddy']) {
    const target = path.join(f.home, root, 'skills', 'hithink-finance-cli');
    expect((await lstat(target)).isSymbolicLink()).toBe(true);
    expect(await readFile(path.join(target, 'SKILL.md'), 'utf8')).toBe('new-v1');
  }
  await expect(lstat(path.join(f.home, '.claude', 'skills'))).rejects.toMatchObject({
    code: 'ENOENT',
  });
});

test('explicit directory stays bound and upgrades do not discover other Agents', async () => {
  const f = await fixture();
  const directory = path.join(f.root, 'custom', 'skills');
  await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['dsh'], directory });
  await mkdir(path.join(f.home, '.cursor', 'extensions'), { recursive: true });
  const source = path.join(f.packageRoot, 'skills');
  await writeFile(path.join(source, 'hithink-finance-cli', 'SKILL.md'), 'new-v2');
  await rm(path.join(source, 'manifest.json'));
  await writeFile(
    path.join(source, 'manifest.json'),
    JSON.stringify(await buildSkillManifest(source, '0.2.9')),
  );
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([]);
  expect(result.targets.map(({ name }) => name)).toEqual(['universal', 'workbuddy', 'dsh']);
  expect(await readFile(path.join(directory, 'hithink-finance-cli', 'SKILL.md'), 'utf8')).toBe(
    'new-v2',
  );
  await expect(lstat(path.join(f.home, '.cursor', 'skills'))).rejects.toMatchObject({
    code: 'ENOENT',
  });
});

test('unbinding and disabling survive lifecycle updates until manual sync', async () => {
  const f = await fixture();
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  await removeLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['workbuddy'] });
  const updated = await syncLifecycleSkills(f.packageRoot, f.paths, {
    ...f.options,
    reactivate: false,
  });
  expect(updated.targets.map(({ name }) => name)).toEqual(['universal']);
  await removeLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(
    (await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, reactivate: false }))
      .targets,
  ).toEqual([]);
  expect(
    (await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, reactivate: true })).targets,
  ).toHaveLength(2);
});

async function legacy(
  f: Awaited<ReturnType<typeof fixture>>,
  delivery: 'link' | 'copy',
  changed = false,
) {
  const source = path.join(f.paths.dataDir, 'skills', 'current');
  const directory = path.join(f.home, '.claude', 'skills');
  const name = 'hithink-finance-market';
  await mkdir(path.join(source, name), { recursive: true });
  await writeFile(path.join(source, name, 'SKILL.md'), 'old');
  const manifest = await buildSkillManifest(source, '0.2.7');
  await writeFile(path.join(source, 'manifest.json'), JSON.stringify(manifest));
  await mkdir(directory, { recursive: true });
  if (delivery === 'link')
    await symlink(
      path.join(source, name),
      path.join(directory, name),
      process.platform === 'win32' ? 'junction' : 'dir',
    );
  else {
    await mkdir(path.join(directory, name));
    await writeFile(path.join(directory, name, 'SKILL.md'), changed ? 'user edit' : 'old');
  }
  await mkdir(f.paths.configDir, { recursive: true });
  await writeFile(
    path.join(f.paths.configDir, 'skills-targets.json'),
    JSON.stringify({
      version: 1,
      mode: 'auto',
      explicit: ['claude-code'],
      excluded: [],
      targets: { 'claude-code': { delivery, manifest } },
    }),
  );
  return { directory, name, source };
}

test.each(['link', 'copy'] as const)(
  'migrates a legacy %s once and preserves a later explicit binding',
  async (delivery) => {
    const f = await fixture();
    const old = await legacy(f, delivery);
    await writeFile(path.join(old.directory, 'personal.md'), 'keep');
    const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
    expect(result.failures).toEqual([]);
    await expect(lstat(path.join(old.directory, old.name))).rejects.toMatchObject({
      code: 'ENOENT',
    });
    expect(await readFile(path.join(old.directory, 'personal.md'), 'utf8')).toBe('keep');
    expect(result.targets.map(({ name }) => name)).toEqual(['universal', 'workbuddy']);
    await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, agents: ['claude-code'] });
    const update = await syncLifecycleSkills(f.packageRoot, f.paths, {
      ...f.options,
      reactivate: false,
    });
    expect(update.targets.map(({ name }) => name)).toContain('claude-code');
    expect(
      (await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).strategy.explicit,
    ).toEqual(['claude-code']);
  },
);

test('preserves a changed legacy copy and retries only the outstanding cleanup', async () => {
  const f = await fixture();
  const old = await legacy(f, 'copy', true);
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures).toEqual([
    expect.objectContaining({ name: 'claude-code', status: 'conflict' }),
  ]);
  expect(await readFile(path.join(old.directory, old.name, 'SKILL.md'), 'utf8')).toBe('user edit');
  expect(await readFile(path.join(old.source, old.name, 'SKILL.md'), 'utf8')).toBe('old');
  await writeFile(path.join(old.directory, old.name, 'SKILL.md'), 'old');
  expect((await syncLifecycleSkills(f.packageRoot, f.paths, f.options)).failures).toEqual([]);
  await expect(lstat(path.join(old.directory, old.name))).rejects.toMatchObject({ code: 'ENOENT' });
});

test('does not remove old Skills when the new default target cannot be installed', async () => {
  const f = await fixture();
  const old = await legacy(f, 'link');
  const conflict = path.join(f.home, '.agents', 'skills', 'hithink-finance-cli');
  await mkdir(conflict, { recursive: true });
  await writeFile(path.join(conflict, 'SKILL.md'), 'user');
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  expect(result.failures.some(({ status }) => status === 'conflict')).toBe(true);
  expect(await readFile(path.join(old.directory, old.name, 'SKILL.md'), 'utf8')).toBe('old');
});

test('a disabled legacy policy stays disabled during migration', async () => {
  const f = await fixture();
  await mkdir(f.paths.configDir, { recursive: true });
  await writeFile(
    path.join(f.paths.configDir, 'skills-targets.json'),
    JSON.stringify({ version: 1, mode: 'disabled', explicit: [], excluded: [], targets: {} }),
  );
  expect(
    (await syncLifecycleSkills(f.packageRoot, f.paths, { ...f.options, reactivate: false }))
      .targets,
  ).toEqual([]);
  await expect(lstat(path.join(f.home, '.agents'))).rejects.toMatchObject({ code: 'ENOENT' });
});

test('migration advice remains discoverable when npm hides lifecycle output', async () => {
  const f = await fixture();
  await legacy(f, 'link');
  const result = await syncLifecycleSkills(f.packageRoot, f.paths, {
    ...f.options,
    acknowledgeMigration: false,
  });
  expect(result.rebind).toEqual(['claude-code']);
  const before = await readFile(path.join(f.paths.configDir, 'skills-targets.json'), 'utf8');
  expect(JSON.parse(before).migration.notified).toBe(false);
  expect(
    (await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).migration?.notice,
  ).toContain('Bind other Agents');
  expect(await readFile(path.join(f.paths.configDir, 'skills-targets.json'), 'utf8')).toBe(before);
  expect((await syncLifecycleSkills(f.packageRoot, f.paths, f.options)).rebind).toEqual([
    'claude-code',
  ]);
  expect((await syncLifecycleSkills(f.packageRoot, f.paths, f.options)).rebind).toBeUndefined();
});

test('targeted removal reports a pending legacy conflict and can finish its cleanup', async () => {
  const f = await fixture();
  const old = await legacy(f, 'copy', true);
  await syncLifecycleSkills(f.packageRoot, f.paths, f.options);
  const options = { ...f.options, agents: ['claude-code' as const] };
  expect((await removeLifecycleSkills(f.packageRoot, f.paths, options)).failures).toEqual([
    expect.objectContaining({ name: 'claude-code', status: 'conflict' }),
  ]);
  expect(await readFile(path.join(old.directory, old.name, 'SKILL.md'), 'utf8')).toBe('user edit');
  await writeFile(path.join(old.directory, old.name, 'SKILL.md'), 'old');
  expect((await removeLifecycleSkills(f.packageRoot, f.paths, options)).failures).toEqual([]);
  await expect(lstat(path.join(old.directory, old.name))).rejects.toMatchObject({ code: 'ENOENT' });
  expect(
    (await readSkillsLifecycleStatus(f.packageRoot, f.paths, f.home)).strategy.excluded,
  ).toContain('claude-code');
});
