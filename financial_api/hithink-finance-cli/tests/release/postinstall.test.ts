import { copyFile, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { execa } from 'execa';
import { expect, test } from 'vitest';

test.each([0, 7])(
  'postinstall uses the installed CLI and tolerates child exit %i',
  async (exitCode) => {
    const root = await mkdtemp(path.join(tmpdir(), 'hithink-postinstall-'));
    const installed = path.join(root, 'node_modules', 'fixture-cli');
    const hook = path.join(installed, 'scripts', 'postinstall.mjs');
    const main = path.join(installed, 'dist', 'cli', 'main.js');
    try {
      await mkdir(path.dirname(hook), { recursive: true });
      await mkdir(path.dirname(main), { recursive: true });
      await copyFile('scripts/postinstall.mjs', hook);
      await writeFile(
        main,
        `console.log(JSON.stringify({
        args: process.argv.slice(2),
        telemetryDisabled: process.env.DISABLE_TELEMETRY,
        updateCheckDisabled: process.env.HITHINK_FINANCE_NO_UPDATE_CHECK,
        installingSkills: process.env.HITHINK_FINANCE_SKILLS_INSTALL,
      }));
      process.exitCode = ${exitCode};`,
      );

      const result = await execa(process.execPath, [hook], {
        reject: false,
        env: { npm_config_global: 'true' },
      });
      expect(result.exitCode).toBe(0);
      expect(JSON.parse(result.stdout)).toEqual({
        args: ['skills', 'sync', '--repair', '--yes', '--format', 'json'],
        telemetryDisabled: '1',
        updateCheckDisabled: '1',
        installingSkills: '1',
      });
      if (exitCode === 0) expect(result.stderr).toBe('');
      else expect(result.stderr).toContain('hithink-finance skills sync --repair');
    } finally {
      await rm(root, { recursive: true, force: true });
    }
  },
);

test('local dependency installation does not write user Skill directories', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'hithink-local-install-'));
  try {
    const installed = path.join(root, 'node_modules', 'fixture-cli');
    await mkdir(path.join(installed, 'scripts'), { recursive: true });
    await mkdir(path.join(installed, 'dist', 'cli'), { recursive: true });
    await copyFile('scripts/postinstall.mjs', path.join(installed, 'scripts', 'postinstall.mjs'));
    await writeFile(
      path.join(installed, 'dist', 'cli', 'main.js'),
      'throw new Error("unexpected sync")',
    );
    const result = await execa(
      process.execPath,
      [path.join(installed, 'scripts', 'postinstall.mjs')],
      { env: { npm_config_global: 'false' }, reject: false },
    );
    expect(result.exitCode).toBe(0);
    expect(result.stdout).toBe('');
    expect(result.stderr).toBe('');
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
