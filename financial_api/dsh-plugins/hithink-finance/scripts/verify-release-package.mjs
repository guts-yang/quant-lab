import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readFile, readdir, rm } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { promisify } from 'node:util';
import { writeReleaseReceipt } from '../../../hithink-finance-cli/scripts/validate-release.mjs';
import { bundledExamples } from '../src/host/workbench-templates.js';

const exec = promisify(execFile);
assert(process.env.npm_execpath, 'Run through npm run verify:release-package.');
assert(process.argv[2], 'Pass a new, empty release output directory.');
const destination = path.resolve(process.argv[2]);
await mkdir(destination, { recursive: true });
assert.equal((await readdir(destination)).length, 0, 'Choose an empty package output directory.');
const pkg = JSON.parse(await readFile('package.json', 'utf8'));
const required = [
  'LICENSE', 'README.md', 'package.json', 'assets/icon.png', 'cordis.patch.yml', 'dist/client.js',
  'locale/en.json', 'locale/zh.json', 'locale/detail.en.md', 'locale/detail.zh.md',
  'src/host/index.js', 'src/host/data-cli-process.js', 'src/host/data-management.js',
  'src/host/data-remote.js', 'src/presentation/index.js',
  'skills/hithink-finance-dsh/SKILL.md',
  'skills/hithink-finance-dsh/references/workbench.md',
  'skills/hithink-finance-dsh/references/custom-holdings.md',
  'dist/third-party/echarts/LICENSE', 'dist/third-party/echarts/NOTICE',
  'dist/third-party/zrender/LICENSE',
  'dist/third-party/tslib/LICENSE.txt', 'dist/third-party/tslib/CopyrightNotice.txt',
  'dist/third-party/lightweight-charts/LICENSE', 'dist/third-party/lightweight-charts/NOTICE',
  'dist/third-party/fancy-canvas/LICENSE',
  'dist/third-party/matter-js/LICENSE',
];
const publicTrees = [
  /^dist\/workbench-samples\/\d{2}-[a-z0-9-]+\.html$/u,
  /^locale\/(?:[a-z]+\.json|detail\.[a-z]+\.md)$/u,
  /^skills\/hithink-finance-dsh\/references\/[a-z-]+\.md$/u,
  /^src\/(?:host|presentation)\/[a-z-]+\.m?js$/u,
];

function npm(args) {
  return exec(process.execPath, [process.env.npm_execpath, ...args], {
    env: { ...process.env, NODE_OPTIONS: '', npm_config_update_notifier: 'false' },
    windowsHide: true, timeout: 180_000, maxBuffer: 4 * 1024 * 1024,
  });
}

async function checkHost(prefix) {
  const resolve = createRequire(path.join(prefix, 'verify.cjs')).resolve;
  const manifestPath = resolve(`${pkg.name}/package.json`);
  const installed = JSON.parse(await readFile(manifestPath, 'utf8'));
  assert.equal(installed.name, pkg.name);
  assert.equal(installed.version, pkg.version);
  assert.equal(installed.license, 'MIT');
  const directory = path.dirname(manifestPath);
  await Promise.all(required.map((name) => access(path.join(directory, name))));
  assert.match(await readFile(path.join(directory, 'LICENSE'), 'utf8'), /MIT License/u);
  await exec(process.execPath, ['--check', resolve(`${pkg.name}/client`)], { windowsHide: true });

  const main = resolve(pkg.name);
  const { apply } = await import(pathToFileURL(main));
  const { workbenchTemplates, getTemplateSample } = await import(
    pathToFileURL(path.join(path.dirname(main), 'workbench-templates.js'))
  );
  const samples = workbenchTemplates.filter(({ dataMode }) => dataMode === 'sample');
  const expectedSamples = bundledExamples().map(({ name }) => `${name}.html`).sort((left, right) => left.localeCompare(right));
  assert.ok(expectedSamples.length > 0);
  const installedSamples = await readdir(path.join(directory, 'dist', 'workbench-samples'));
  assert.deepEqual(installedSamples.sort((left, right) => left.localeCompare(right)), expectedSamples);
  assert.equal(samples.length, expectedSamples.length);
  for (const { id } of samples) assert.match(await getTemplateSample(id), /<html\b/iu, id);

  const tools = new Set();
  const skills = new Map();
  const cliManifest = resolve('@hithink-tech/hithink-finance-cli/package.json');
  const cliDirectory = path.dirname(cliManifest);
  const cliSkillRoot = path.join(cliDirectory, 'skills');
  const cliSkillEntries = await readdir(cliSkillRoot, { withFileTypes: true });
  const cliSkills = cliSkillEntries.filter((entry) => entry.isDirectory() && /^hithink-finance-[a-z-]+$/u.test(entry.name))
    .map(({ name }) => name);
  assert(cliSkills.includes('hithink-finance-cli'), 'The installed CLI must provide its main finance skill.');
  const cliSkillManifest = JSON.parse(await readFile(path.join(cliSkillRoot, 'manifest.json'), 'utf8'));
  assert.equal(cliSkillManifest.protocolVersion, '1');
  assert.equal(cliSkillManifest.cliVersion, JSON.parse(await readFile(cliManifest, 'utf8')).version);
  for (const file of ['SKILL.md', 'references/auth-and-config.md', 'references/global-rules.md', 'references/market-snapshot.md']) {
    assert(Object.hasOwn(cliSkillManifest.files, `hithink-finance-cli/${file}`), `Missing CLI skill index entry: ${file}`);
  }
  for (const [name, expected] of Object.entries(cliSkillManifest.files)) {
    assert.match(name, /^hithink-finance-cli\/(?:SKILL\.md|references\/[a-z-]+\.md)$/u);
    const content = await readFile(path.join(cliSkillRoot, name));
    assert.equal(createHash('sha256').update(content).digest('hex'), expected, `Invalid CLI skill resource: ${name}`);
  }
  const services = [];
  const disposers = [];
  try {
    await apply({
      tools: { register: (tool) => tools.add(tool.name) },
      skills: { register: (skill) => skills.set(skill.name, skill) },
      get: () => undefined,
      effect: (callback) => disposers.push(callback()),
      inject: (_names, callback) => callback({
        shellEnv: { register() {} },
        typert: { register: ({ invocations }) => assert(invocations.length > 0) },
        plugin: (service) => services.push(service),
      }),
    });
    assert.deepEqual([...tools].sort((left, right) => left.localeCompare(right)), ['hithink_finance_render', 'hithink_finance_workbench_import']);
    assert.deepEqual(new Set(skills.keys()), new Set([...cliSkills, 'hithink-finance-dsh']));
    for (const skill of skills.values()) {
      assert(skill.content.trim(), `Missing registered skill content: ${skill.name}`);
      assert(skill.description.trim(), `Missing registered skill description: ${skill.name}`);
      const markdown = await readFile(skill.path, 'utf8');
      assert(markdown.includes(skill.content), `Registered content differs from skill file: ${skill.name}`);
      assert(markdown.includes(skill.description), `Registered description differs from skill file: ${skill.name}`);
      assert.equal(skill.resourceBase.path, path.dirname(skill.path));
    }
    assert.equal(services.length, 3);
  } finally {
    for (const dispose of disposers.toReversed()) await dispose();
  }
}

const [packed] = JSON.parse((await npm(['pack', '--json', '--pack-destination', destination])).stdout);
assert.equal(packed.name, pkg.name);
assert.equal(packed.version, pkg.version);
const files = new Set(packed.files.map((file) => file.path));
for (const file of files) {
  assert(
    required.includes(file) || publicTrees.some((pattern) => pattern.test(file)),
    `Unexpected file in plugin tarball: ${file}`,
  );
}
for (const name of required) assert(files.has(name), `Missing plugin file: ${name}`);
const smokeRoot = await mkdtemp(path.join(tmpdir(), 'dsh-finance-release-smoke-'));
try {
  await npm([
    'install', '--prefix', smokeRoot, '--prefer-offline', '--ignore-scripts', '--omit=dev',
    '--no-audit', '--no-fund', path.join(destination, packed.filename),
  ]);
  await checkHost(smokeRoot);
  console.log(JSON.stringify(writeReleaseReceipt(destination, packed)));
} finally {
  assert.equal(path.dirname(smokeRoot), path.resolve(tmpdir()));
  await rm(smokeRoot, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
}
