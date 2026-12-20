import { execa } from 'execa';
import { expect, test } from 'vitest';
import { remoteCapabilities } from '../../src/contracts/remote-capabilities.js';
import { localCapabilities } from '../../src/contracts/local-capabilities.js';
import { createCliContext } from '../../src/cli/context.js';
import { createProgram } from '../../src/cli/program.js';
import { createGlobalAuthProvider } from '../../src/infrastructure/credentials/auth-factory.js';
import { createPlatformPaths } from '../../src/infrastructure/filesystem/platform-paths.js';

test('registers every runtime command advertised by the remote and local catalogs', () => {
  const env = {};
  const platformPaths = createPlatformPaths({ homeDir: process.cwd(), env });
  const baseUrl = 'https://example.test';
  const program = createProgram({ name: 'test-cli', version: '0.0.0' }, createCliContext([]), {
    authProvider: createGlobalAuthProvider(baseUrl, env),
    fuyaoBaseUrl: baseUrl,
    packageRoot: process.cwd(),
    platformPaths,
    resolvedConfig: {
      dbPath: platformPaths.defaultDbPath,
      profile: 'default',
      format: 'json',
      updateCheck: false,
    },
  });

  for (const { id, command } of [...remoteCapabilities, ...localCapabilities]) {
    let registered: typeof program | undefined = program;
    for (const segment of command) {
      registered = registered?.commands.find((child) => child.name() === segment);
    }
    expect(registered?.name(), id).toBe(command.at(-1));
  }
});

test('local command schemas expose required CLI options', async () => {
  const expected = new Map([
    ['data.init', ['--kline <path>', '--events <path>', '--symbols <path>']],
    ['data.migrate', ['--apply', '--allow-heavy']],
    ['data.clean', ['--cache']],
    ['data.remove', ['--plan']],
    ['db.query', ['--sql <sql>']],
    ['market.panel', ['--start <date>', '--end <date>', '--output <path>']],
    ['market.adjustment-factors', ['--thscode <code>']],
    ['skills.sync', ['--agent <name>', '--directory <absolute-path>', '--repair']],
    ['skills.remove', ['--agent <name>']],
  ]);

  for (const [id, flags] of expected) {
    const result = await execa('node', ['dist/cli/main.js', 'schema', id, '--format', 'json']);
    const schema = JSON.parse(result.stdout) as {
      data: { options?: Array<{ flags: string; required?: boolean }> };
    };
    expect(schema.data.options?.map((option) => option.flags)).toEqual(
      expect.arrayContaining(flags),
    );
    for (const flag of flags) {
      const option = schema.data.options?.find((candidate) => candidate.flags === flag);
      expect(option).toBeDefined();
      if (
        flag === '--sql <sql>' ||
        flag === '--start <date>' ||
        flag === '--end <date>' ||
        flag === '--output <path>' ||
        flag === '--thscode <code>'
      )
        expect(option?.required).toBe(true);
    }
  }
});
