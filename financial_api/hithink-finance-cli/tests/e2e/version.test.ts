import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { execa } from 'execa';
import { expect, test } from 'vitest';
import { packageVersion } from '../fixtures/package-version.js';
import { createPlatformPaths } from '../../src/infrastructure/filesystem/platform-paths.js';

test('prints package and executable version', async () => {
  const result = await execa('node', ['dist/cli/main.js', 'version', '--format', 'json']);

  expect(JSON.parse(result.stdout)).toMatchObject({
    ok: true,
    command: 'version',
    data: {
      package: '@hithink-tech/hithink-finance-cli',
      version: packageVersion,
    },
  });
});

test('supports conventional --version and caller request IDs', async () => {
  const version = await execa('node', ['dist/cli/main.js', '--version']);
  expect(version.stdout).toBe(packageVersion);
  const result = await execa('node', [
    'dist/cli/main.js',
    'version',
    '--request-id',
    'caller-123',
    '--format',
    'json',
  ]);
  expect(JSON.parse(result.stdout).meta.request_id).toBe('caller-123');
});

test('prints cached update notice to stderr after normal JSON command', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'hithink-version-notice-'));
  const platformEnv =
    process.platform === 'win32'
      ? { LOCALAPPDATA: root }
      : process.platform === 'darwin'
        ? { HOME: root }
        : { XDG_STATE_HOME: root };
  const stateDir = createPlatformPaths({
    platform: process.platform,
    homeDir: root,
    env: platformEnv,
  }).stateDir;
  await mkdir(stateDir, { recursive: true });
  const cacheFile = path.join(stateDir, 'update-cache.json');
  await writeFile(
    cacheFile,
    JSON.stringify({
      checkedAt: Date.now(),
      status: 'success',
      latestVersion: '0.3.0',
    }) + '\n',
  );

  const result = await execa('node', ['dist/cli/main.js', 'version', '--format', 'json'], {
    env: {
      ...platformEnv,
      HITHINK_FINANCE_NO_UPDATE_CHECK: undefined,
    },
  });

  expect(JSON.parse(result.stdout)).toMatchObject({
    ok: true,
    command: 'version',
  });
  expect(result.stderr).toContain('0.3.0');
  expect(result.stderr).toContain('hithink-finance update --check');
  expect(result.stderr).toContain('hithink-finance update`');
  expect(JSON.parse(await readFile(cacheFile, 'utf8'))).toMatchObject({
    promptedAt: expect.any(Number),
    promptedCurrentVersion: packageVersion,
    promptedLatestVersion: '0.3.0',
  });
});
