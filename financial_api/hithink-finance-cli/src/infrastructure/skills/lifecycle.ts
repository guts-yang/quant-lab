/**
 * One bundled CLI Skill, delivered through a shared content tree and owned links.
 * Version-one bindings are migrated once; modified or foreign paths stay intact.
 */
import {
  cp,
  lstat,
  mkdir,
  readFile,
  readlink,
  rename,
  rm,
  rmdir,
  stat,
  symlink,
  unlink,
} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { withExclusiveDataLock } from '../filesystem/process-lock.js';
import { writeJsonAtomic } from '../filesystem/atomic-file.js';
import { removeManagedSkills, type ManagedSkillManifest } from './manifest.js';

export const supportedSkillAgents = [
  'universal',
  'codex',
  'claude-code',
  'cursor',
  'gemini-cli',
  'opencode',
  'github-copilot',
  'trae',
  'trae-cn',
  'workbuddy',
  'qclaw',
  'dsh',
] as const;
export type SkillAgent = (typeof supportedSkillAgents)[number];
export const defaultSkillAgents: readonly SkillAgent[] = ['universal', 'workbuddy'];
type Delivery = 'link' | 'copy';
export interface SkillsLifecyclePaths {
  configDir: string;
  dataDir: string;
  stateDir: string;
}
interface InstalledTarget {
  directory: string;
  delivery: Delivery;
  manifest: ManagedSkillManifest;
}
interface TargetRecord {
  directory?: string;
  delivery: Delivery;
  manifest?: ManagedSkillManifest;
  installations?: InstalledTarget[];
}
interface LegacyTarget extends InstalledTarget {
  name: SkillAgent;
  manifestFile?: string;
}
interface Migration {
  pending: LegacyTarget[];
  rebind: SkillAgent[];
  completed: boolean;
  notified: boolean;
}
interface LifecycleState {
  version: 2;
  mode: 'default' | 'disabled';
  explicit: SkillAgent[];
  excluded: SkillAgent[];
  targets: Partial<Record<SkillAgent, TargetRecord>>;
  migration?: Migration;
}
interface LegacyState {
  version: 1;
  mode: 'auto' | 'specified' | 'disabled';
  explicit: SkillAgent[];
  excluded: SkillAgent[];
  targets: LifecycleState['targets'];
}
export interface LifecycleTargetStatus {
  name: SkillAgent;
  directory: string;
  delivery: Delivery;
  status: 'ready' | 'waiting' | 'missing' | 'conflict' | 'failed' | 'removed';
  detail?: string;
}
export interface LifecycleStatus {
  targetsVerified: boolean;
  targetStatus: 'ready' | 'attention-required' | 'not-verified';
  strategy: Pick<LifecycleState, 'mode' | 'explicit' | 'excluded'>;
  content: { directory: string; available: boolean; cliVersion: string };
  targets: LifecycleTargetStatus[];
  migration?: {
    completed: boolean;
    pending: number;
    rebind: SkillAgent[];
    notice: string;
    pendingTargets: Array<{ name: SkillAgent; directory: string }>;
  };
}
export interface LifecycleSyncOptions {
  homeDir?: string;
  agents?: SkillAgent[];
  directory?: string;
  reactivate?: boolean;
  acknowledgeMigration?: boolean;
}
export interface LifecycleRemoveOptions {
  homeDir?: string;
  agents?: SkillAgent[];
}
const STATE_FILE = 'skills-targets.json';
function emptyState(): LifecycleState {
  return { version: 2, mode: 'default', explicit: [], excluded: [], targets: {} };
}
function unique<T>(values: readonly T[]): T[] {
  return [...new Set(values)];
}
function isSkillAgent(value: string): value is SkillAgent {
  return (supportedSkillAgents as readonly string[]).includes(value);
}
function assertAgentList(agents: readonly string[]): asserts agents is SkillAgent[] {
  if (!agents.every(isSkillAgent))
    throw new Error('Unknown Agent target. Choose: ' + supportedSkillAgents.join(', '));
}
function stateFile(paths: SkillsLifecyclePaths): string {
  return path.join(paths.configDir, STATE_FILE);
}
function contentRoot(paths: SkillsLifecyclePaths): string {
  return path.join(paths.dataDir, 'skills', 'cli');
}
function legacyContentRoot(paths: SkillsLifecyclePaths): string {
  return path.join(paths.dataDir, 'skills', 'current');
}

function isManagedManifest(value: unknown): value is ManagedSkillManifest {
  if (value === null || typeof value !== 'object') return false;
  const candidate = value as Partial<ManagedSkillManifest>;
  return (
    candidate.protocolVersion === '1' &&
    typeof candidate.cliVersion === 'string' &&
    candidate.files !== null &&
    typeof candidate.files === 'object' &&
    Object.entries(candidate.files).every(([relative, hash]) => {
      const segments = relative.split('/');
      return (
        !path.posix.isAbsolute(relative) &&
        !relative.includes('\\') &&
        segments.length >= 2 &&
        segments[0]?.startsWith('hithink-finance-') === true &&
        segments.every((segment) => segment !== '' && segment !== '.' && segment !== '..') &&
        typeof hash === 'string' &&
        /^[a-f\d]{64}$/iu.test(hash)
      );
    })
  );
}

function clientRoot(agent: SkillAgent, homeDir: string): string {
  switch (agent) {
    case 'universal':
      return path.join(homeDir, '.agents');
    case 'opencode':
      return process.platform === 'win32'
        ? path.join(process.env.APPDATA ?? path.join(homeDir, 'AppData', 'Roaming'), 'opencode')
        : path.join(homeDir, '.config', 'opencode');
    case 'codex':
      return path.join(homeDir, '.codex');
    case 'claude-code':
      return path.join(homeDir, '.claude');
    case 'cursor':
      return path.join(homeDir, '.cursor');
    case 'gemini-cli':
      return path.join(homeDir, '.gemini');
    case 'github-copilot':
      return path.join(homeDir, '.copilot');
    case 'trae':
      return path.join(homeDir, '.trae');
    case 'trae-cn':
      return path.join(homeDir, '.trae-cn');
    case 'workbuddy':
      return path.join(homeDir, '.workbuddy');
    case 'qclaw':
      return path.join(homeDir, '.qclaw');
    case 'dsh': {
      const configured = process.env.DSH_HOME;
      if (configured === undefined || configured.trim().length === 0)
        return path.join(homeDir, '.dsh');
      if (configured === '~' || configured.startsWith('~/') || configured.startsWith('~\\'))
        return path.join(homeDir, configured.slice(2));
      return path.resolve(configured);
    }
  }
}

function defaultSkillsRoot(agent: SkillAgent, homeDir: string): string {
  return path.join(clientRoot(agent, homeDir), 'skills');
}

async function directoryExists(directory: string): Promise<boolean> {
  try {
    return (await stat(directory)).isDirectory();
  } catch (error) {
    if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return false;
    throw error;
  }
}

async function verifyContent(root: string, manifest: ManagedSkillManifest): Promise<void> {
  for (const [relative, expected] of Object.entries(manifest.files)) {
    const content = await readFile(path.join(root, ...relative.split('/')));
    const actual = createHash('sha256')
      .update(content.toString('utf8').replaceAll('\r\n', '\n'))
      .digest('hex');
    if (actual !== expected)
      throw new Error(`Skills content does not match the bundled manifest: ${relative}`);
  }
}

async function assertNoSymbolicLinks(root: string, relatives: Iterable<string>): Promise<void> {
  const candidates = new Set([root]);
  for (const relative of relatives) {
    let candidate = root;
    for (const segment of relative.split('/')) {
      candidate = path.join(candidate, segment);
      candidates.add(candidate);
    }
  }
  for (const candidate of candidates) {
    try {
      if ((await lstat(candidate)).isSymbolicLink())
        throw new Error(`Refusing to manage Skills through a symbolic link: ${candidate}`);
    } catch (error) {
      if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) continue;
      throw error;
    }
  }
}

async function assertTargetPathNotLinked(directory: string, trustedRoot: string): Promise<void> {
  const relative = path.relative(trustedRoot, directory);
  if (relative === '..' || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative))
    throw new Error(`Skills target is outside its trusted root: ${directory}`);
  let candidate = trustedRoot;
  for (const segment of relative.split(path.sep).filter(Boolean)) {
    candidate = path.join(candidate, segment);
    try {
      if ((await lstat(candidate)).isSymbolicLink())
        throw new Error(`Refusing to manage Skills through a symbolic link: ${candidate}`);
    } catch (error) {
      if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) continue;
      throw error;
    }
  }
}

async function linkOwnership(
  destination: string,
  source: string,
): Promise<'owned' | 'missing' | 'conflict'> {
  try {
    const info = await lstat(destination);
    if (!info.isSymbolicLink()) return 'conflict';
    const resolved = path.resolve(path.dirname(destination), await readlink(destination));
    return path.normalize(resolved) === path.normalize(source) ? 'owned' : 'conflict';
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return 'missing';
    throw error;
  }
}

async function publishContent(
  packageRoot: string,
  paths: SkillsLifecyclePaths,
  manifest: ManagedSkillManifest,
): Promise<void> {
  const container = path.dirname(contentRoot(paths));
  const current = contentRoot(paths);
  const next = path.join(container, `.next-${process.pid}-${randomUUID()}`);
  const previous = path.join(container, `.previous-${process.pid}-${randomUUID()}`);
  await mkdir(container, { recursive: true });
  await cp(path.join(packageRoot, 'skills'), next, { recursive: true, force: false });
  try {
    await verifyContent(next, manifest);
    const hadCurrent = await directoryExists(current);
    if (hadCurrent) await rename(current, previous);
    try {
      await rename(next, current);
    } catch (error) {
      if (hadCurrent) await rename(previous, current).catch(() => undefined);
      throw error;
    }
    await verifyContent(current, manifest);
    await rm(previous, { recursive: true, force: true });
  } catch (error) {
    await rm(next, { recursive: true, force: true }).catch(() => undefined);
    throw error;
  }
}

async function removeOwnedLink(destination: string, source: string): Promise<boolean> {
  const ownership = await linkOwnership(destination, source);
  if (ownership === 'owned') {
    await unlink(destination).catch((error: unknown) => {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
    });
  }
  return ownership !== 'conflict';
}

async function removeEmptyLegacyDirectories(
  directory: string,
  manifest: ManagedSkillManifest,
): Promise<void> {
  const directories = new Set<string>();
  for (const relative of Object.keys(manifest.files)) {
    let parent = path.posix.dirname(relative);
    while (parent !== '.') {
      directories.add(parent);
      parent = path.posix.dirname(parent);
    }
  }
  for (const relative of [...directories].sort((left, right) => right.length - left.length))
    await rmdir(path.join(directory, ...relative.split('/'))).catch((error: unknown) => {
      if (!['ENOENT', 'ENOTEMPTY', 'EEXIST'].includes((error as NodeJS.ErrnoException).code ?? ''))
        throw error;
    });
}

function validInstallation(value: unknown): value is InstalledTarget {
  if (value === null || typeof value !== 'object') return false;
  const entry = value as Partial<InstalledTarget>;
  return (
    typeof entry.directory === 'string' &&
    path.isAbsolute(entry.directory) &&
    (entry.delivery === 'link' || entry.delivery === 'copy') &&
    isManagedManifest(entry.manifest)
  );
}
function validRecord(value: unknown): value is TargetRecord {
  if (value === null || typeof value !== 'object') return false;
  const record = value as Partial<TargetRecord>;
  return (
    (record.delivery === 'link' || record.delivery === 'copy') &&
    (record.directory === undefined ||
      (typeof record.directory === 'string' && path.isAbsolute(record.directory))) &&
    (record.manifest === undefined || isManagedManifest(record.manifest)) &&
    (record.installations === undefined ||
      (Array.isArray(record.installations) && record.installations.every(validInstallation)))
  );
}
function parseState(value: unknown): LifecycleState | LegacyState {
  if (value === null || typeof value !== 'object') throw new Error('Invalid Skills target state.');
  const state = value as LifecycleState | LegacyState;
  if (
    (state.version !== 1 && state.version !== 2) ||
    !(state.version === 1 ? ['auto', 'specified', 'disabled'] : ['default', 'disabled']).includes(
      state.mode,
    ) ||
    !Array.isArray(state.explicit) ||
    !state.explicit.every(isSkillAgent) ||
    !Array.isArray(state.excluded) ||
    !state.excluded.every(isSkillAgent) ||
    state.targets === null ||
    typeof state.targets !== 'object' ||
    !Object.entries(state.targets).every(
      ([agent, record]) => isSkillAgent(agent) && validRecord(record),
    )
  ) {
    throw new Error('Invalid Skills target state; existing content is preserved.');
  }
  if (state.version === 2 && state.migration !== undefined) {
    const migration = state.migration;
    if (
      !Array.isArray(migration.pending) ||
      !migration.pending.every(
        (entry) =>
          validInstallation(entry) &&
          isSkillAgent(entry.name) &&
          (entry.manifestFile === undefined || typeof entry.manifestFile === 'string'),
      ) ||
      !Array.isArray(migration.rebind) ||
      !migration.rebind.every(isSkillAgent) ||
      typeof migration.completed !== 'boolean' ||
      typeof migration.notified !== 'boolean'
    ) {
      throw new Error('Invalid Skills migration state.');
    }
  }
  return state;
}
async function readState(paths: SkillsLifecyclePaths): Promise<LifecycleState | LegacyState> {
  try {
    return parseState(JSON.parse(await readFile(stateFile(paths), 'utf8')));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return emptyState();
    throw error;
  }
}
async function writeState(paths: SkillsLifecyclePaths, state: LifecycleState): Promise<void> {
  await writeJsonAtomic(stateFile(paths), state);
}
function installations(record: TargetRecord, directory: string): InstalledTarget[] {
  return (
    record.installations ??
    (record.manifest === undefined
      ? []
      : [{ directory, delivery: record.delivery, manifest: record.manifest }])
  );
}
async function readManifest(packageRoot: string): Promise<ManagedSkillManifest> {
  const manifest: unknown = JSON.parse(
    await readFile(path.join(packageRoot, 'skills', 'manifest.json'), 'utf8'),
  );
  if (!isManagedManifest(manifest)) throw new Error('Bundled Skills manifest is invalid.');
  return manifest;
}
function selected(state: LifecycleState): SkillAgent[] {
  return state.mode === 'disabled'
    ? []
    : unique([...defaultSkillAgents, ...state.explicit]).filter(
        (agent) => !state.excluded.includes(agent),
      );
}
function targetDirectory(state: LifecycleState, agent: SkillAgent, homeDir: string): string {
  return state.targets[agent]?.directory ?? defaultSkillsRoot(agent, homeDir);
}
function targetTrustedRoot(
  agent: SkillAgent,
  directory: string,
  homeDir: string,
  configuredDirectory: string | undefined,
): string {
  const dshOverride =
    agent === 'dsh' && path.relative(path.join(homeDir, '.dsh', 'skills'), directory) !== '';
  return configuredDirectory !== undefined || dshOverride ? path.parse(directory).root : homeDir;
}
function validateSyncOptions(options: LifecycleSyncOptions): void {
  const agents = options.agents ?? [];
  assertAgentList(agents);
  if (
    options.directory !== undefined &&
    (agents.length !== 1 || !path.isAbsolute(options.directory))
  )
    throw new Error('--directory requires exactly one named Agent and an absolute path.');
}
function applySyncOptions(
  state: LifecycleState,
  options: LifecycleSyncOptions,
  homeDir: string,
): void {
  const agents = options.agents ?? [];
  if (options.reactivate === true || agents.length > 0) {
    if (state.mode === 'disabled' && agents.length === 0) state.excluded = [];
    state.mode = 'default';
  }
  state.explicit = unique([...state.explicit, ...agents]);
  if (state.migration !== undefined)
    state.migration.rebind = state.migration.rebind.filter((agent) => !agents.includes(agent));
  state.excluded = state.excluded.filter((agent) => !agents.includes(agent));
  for (const agent of agents)
    state.targets[agent] = {
      ...(state.targets[agent] ?? { delivery: 'link' }),
      directory:
        options.directory ?? state.targets[agent]?.directory ?? defaultSkillsRoot(agent, homeDir),
      delivery: 'link',
    };
}
function upgradedLegacyState(previous: LegacyState, homeDir: string): LifecycleState {
  return {
    ...emptyState(),
    mode: previous.mode === 'disabled' ? 'disabled' : 'default',
    excluded: previous.excluded,
    migration: {
      pending: Object.entries(previous.targets).flatMap(([name, record]) =>
        installations(
          record!,
          record!.directory ?? defaultSkillsRoot(name as SkillAgent, homeDir),
        ).map((entry) => ({ ...entry, name: name as SkillAgent })),
      ),
      rebind: unique([
        ...previous.explicit,
        ...(Object.keys(previous.targets) as SkillAgent[]),
      ]).filter((agent) => !defaultSkillAgents.includes(agent)),
      completed: false,
      notified: false,
    },
  };
}
async function dedicatedLegacyTarget(
  name: 'workbuddy' | 'qclaw',
  homeDir: string,
): Promise<LegacyTarget | undefined> {
  const directory = defaultSkillsRoot(name, homeDir);
  const manifestFile = path.join(
    clientRoot(name, homeDir),
    '.hithink-finance-cli-skills-manifest.json',
  );
  await assertTargetPathNotLinked(directory, homeDir);
  let manifest: unknown;
  try {
    manifest = JSON.parse(await readFile(manifestFile, 'utf8'));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
    throw error;
  }
  if (!isManagedManifest(manifest))
    throw new Error('Invalid legacy Skills ownership manifest: ' + manifestFile);
  return { name, directory, delivery: 'copy', manifest, manifestFile };
}
async function prepareMigration(
  previous: LifecycleState | LegacyState,
  paths: SkillsLifecyclePaths,
  homeDir: string,
): Promise<LifecycleState> {
  const state = previous.version === 2 ? previous : upgradedLegacyState(previous, homeDir);
  if (state.migration?.completed !== true) {
    for (const name of ['workbuddy', 'qclaw'] as const) {
      const entry = await dedicatedLegacyTarget(name, homeDir);
      if (entry === undefined) continue;
      state.migration ??= { pending: [], rebind: [], completed: false, notified: false };
      if (
        !state.migration.pending.some(
          (pending) => path.relative(pending.directory, entry.directory) === '',
        )
      )
        state.migration.pending.push(entry);
      if (!defaultSkillAgents.includes(name))
        state.migration.rebind = unique([...state.migration.rebind, name]);
    }
  }
  await writeState(paths, state);
  return state;
}

async function verifyTarget(
  directory: string,
  source: string,
  manifest: ManagedSkillManifest,
): Promise<void> {
  for (const name of unique(Object.keys(manifest.files).map((file) => file.split('/')[0]!))) {
    await lstat(path.join(directory, name));
    if ((await linkOwnership(path.join(directory, name), path.join(source, name))) !== 'owned')
      throw new Error('Expected a managed directory link: ' + path.join(directory, name));
  }
  await verifyContent(directory, manifest);
}
interface TargetSyncResult {
  status: LifecycleTargetStatus;
  residual?: ManagedSkillManifest;
}
async function rollbackLinks(
  names: string[],
  directory: string,
  source: string,
  trustedRoot: string,
): Promise<string[]> {
  const remaining: string[] = [];
  names.reverse();
  for (const name of names) {
    try {
      await assertTargetPathNotLinked(directory, trustedRoot);
      if (!(await removeOwnedLink(path.join(directory, name), path.join(source, name))))
        remaining.push(name);
    } catch {
      remaining.push(name);
    }
  }
  return remaining;
}
async function planLinks(
  directory: string,
  source: string,
  manifest: ManagedSkillManifest,
): Promise<{ missing: string[]; conflict?: string }> {
  const missing: string[] = [];
  for (const name of unique(Object.keys(manifest.files).map((file) => file.split('/')[0]!))) {
    const ownership = await linkOwnership(path.join(directory, name), path.join(source, name));
    if (ownership === 'conflict') return { missing, conflict: path.join(directory, name) };
    if (ownership === 'missing') missing.push(name);
  }
  return { missing };
}
async function syncTarget(
  agent: SkillAgent,
  directory: string,
  source: string,
  manifest: ManagedSkillManifest,
  homeDir: string,
  custom: boolean,
): Promise<TargetSyncResult> {
  const status = { name: agent, directory, delivery: 'link' as const };
  const trustedRoot = targetTrustedRoot(agent, directory, homeDir, custom ? directory : undefined);
  const created: string[] = [];
  try {
    await assertTargetPathNotLinked(directory, trustedRoot);
    const plan = await planLinks(directory, source, manifest);
    if (plan.conflict !== undefined)
      return {
        status: {
          ...status,
          status: 'conflict',
          detail: 'User-owned path exists: ' + plan.conflict,
        },
      };
    await mkdir(directory, { recursive: true });
    await assertTargetPathNotLinked(directory, trustedRoot);
    for (const name of plan.missing) {
      await symlink(
        path.join(source, name),
        path.join(directory, name),
        process.platform === 'win32' ? 'junction' : 'dir',
      );
      created.push(name);
    }
    await verifyTarget(directory, source, manifest);
    return { status: { ...status, status: 'ready' } };
  } catch (error) {
    const remaining = await rollbackLinks(created, directory, source, trustedRoot);
    let detail = error instanceof Error ? error.message : String(error);
    if (remaining.length > 0)
      detail += ' Could not roll back managed links: ' + remaining.join(', ');
    return {
      status: { ...status, status: 'failed', detail },
      ...(remaining.length === 0
        ? {}
        : {
            residual: {
              ...manifest,
              files: Object.fromEntries(
                Object.entries(manifest.files).filter(([file]) =>
                  remaining.includes(file.split('/')[0]!),
                ),
              ),
            },
          }),
    };
  }
}
function rememberTarget(
  state: LifecycleState,
  agent: SkillAgent,
  directory: string,
  record: TargetRecord,
  result: TargetSyncResult,
  manifest: ManagedSkillManifest,
): void {
  if (result.status.status !== 'ready' && result.residual === undefined) return;
  const known = installations(state.targets[agent] ?? record, directory);
  const previous = known.find(
    (entry) => path.relative(entry.directory, result.status.directory) === '',
  );
  const owned =
    result.residual === undefined
      ? manifest
      : {
          ...manifest,
          files: { ...previous?.manifest.files, ...result.residual.files },
        };
  state.targets[agent] = {
    directory,
    delivery: 'link',
    installations: [
      ...known.filter((entry) => path.relative(entry.directory, result.status.directory) !== ''),
      { directory: result.status.directory, delivery: 'link', manifest: owned },
    ],
  };
}
async function syncBoundAgent(
  agent: SkillAgent,
  state: LifecycleState,
  paths: SkillsLifecyclePaths,
  homeDir: string,
  manifest: ManagedSkillManifest,
): Promise<LifecycleTargetStatus[]> {
  const record = state.targets[agent] ?? { delivery: 'link' as const };
  const directory = targetDirectory(state, agent, homeDir);
  const known = installations(record, directory);
  const targets: LifecycleTargetStatus[] = [];
  for (const destination of unique([...known.map((entry) => entry.directory), directory])) {
    const result = await syncTarget(
      agent,
      destination,
      contentRoot(paths),
      manifest,
      homeDir,
      record.directory !== undefined || known.some((entry) => entry.directory === destination),
    );
    targets.push(result.status);
    rememberTarget(state, agent, directory, record, result, manifest);
  }
  return targets;
}
async function verifyLegacyCopy(entry: InstalledTarget): Promise<void> {
  await assertNoSymbolicLinks(entry.directory, Object.keys(entry.manifest.files));
  for (const [relative, expected] of Object.entries(entry.manifest.files)) {
    try {
      const bytes = await readFile(path.join(entry.directory, ...relative.split('/')));
      const normalized = createHash('sha256')
        .update(bytes.toString('utf8').replaceAll('\r\n', '\n'))
        .digest('hex');
      const original = createHash('sha256').update(bytes).digest('hex');
      if (normalized !== expected && original !== expected)
        throw new Error('CLI-managed copy was modified; existing content is preserved.');
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
    }
  }
}
async function removeLinkedInstallation(entry: InstalledTarget, source: string): Promise<void> {
  const names = unique(Object.keys(entry.manifest.files).map((file) => file.split('/')[0]!));
  for (const name of names)
    if (
      (await linkOwnership(path.join(entry.directory, name), path.join(source, name))) ===
      'conflict'
    )
      throw new Error('User-owned path exists: ' + path.join(entry.directory, name));
  for (const name of names)
    await removeOwnedLink(path.join(entry.directory, name), path.join(source, name));
}
async function removeOwnedInstallation(
  entry: InstalledTarget,
  source: string,
  trustedRoot: string,
): Promise<void> {
  await assertTargetPathNotLinked(entry.directory, trustedRoot);
  if (entry.delivery === 'link') await removeLinkedInstallation(entry, source);
  else {
    await verifyLegacyCopy(entry);
    await removeManagedSkills(entry.directory, entry.manifest);
    await removeEmptyLegacyDirectories(entry.directory, entry.manifest);
  }
}
async function cleanupLegacyEntry(
  entry: LegacyTarget,
  paths: SkillsLifecyclePaths,
  homeDir: string,
): Promise<void> {
  if (entry.manifestFile !== undefined) {
    const expected = path.join(
      clientRoot(entry.name, homeDir),
      '.hithink-finance-cli-skills-manifest.json',
    );
    if (path.relative(expected, entry.manifestFile) !== '')
      throw new Error('Invalid legacy manifest path.');
    await assertNoSymbolicLinks(path.dirname(expected), [path.basename(expected)]);
  }
  await removeOwnedInstallation(
    entry,
    legacyContentRoot(paths),
    targetTrustedRoot(entry.name, entry.directory, homeDir, entry.directory),
  );
  if (entry.manifestFile !== undefined) await rm(entry.manifestFile, { force: true });
}
async function cleanupLegacySource(paths: SkillsLifecyclePaths): Promise<void> {
  const source = legacyContentRoot(paths);
  await assertNoSymbolicLinks(source, ['manifest.json']);
  let manifest: unknown;
  try {
    manifest = JSON.parse(await readFile(path.join(source, 'manifest.json'), 'utf8'));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return;
    throw error;
  }
  if (!isManagedManifest(manifest)) throw new Error('Invalid legacy shared content manifest.');
  await removeOwnedInstallation(
    { directory: source, delivery: 'copy', manifest },
    source,
    paths.dataDir,
  );
  await rm(path.join(source, 'manifest.json'), { force: true });
  await rmdir(source).catch((error: unknown) => {
    if (!['ENOENT', 'ENOTEMPTY', 'EEXIST'].includes((error as NodeJS.ErrnoException).code ?? ''))
      throw error;
  });
}
function failedTarget(
  entry: Pick<LifecycleTargetStatus, 'name' | 'directory' | 'delivery'>,
  error: unknown,
): LifecycleTargetStatus {
  return {
    ...entry,
    status: 'conflict',
    detail: error instanceof Error ? error.message : String(error),
  };
}
async function finishMigration(
  state: LifecycleState,
  paths: SkillsLifecyclePaths,
  homeDir: string,
  agents?: SkillAgent[],
): Promise<LifecycleTargetStatus[]> {
  const migration = state.migration;
  if (migration === undefined || migration.completed) return [];
  const failures: LifecycleTargetStatus[] = [];
  const pending: LegacyTarget[] = [];
  for (const entry of migration.pending) {
    if (agents !== undefined && !agents.includes(entry.name)) {
      pending.push(entry);
      continue;
    }
    try {
      await cleanupLegacyEntry(entry, paths, homeDir);
    } catch (error) {
      pending.push(entry);
      failures.push(failedTarget(entry, error));
    }
  }
  migration.pending = pending;
  if (pending.length > 0) return failures;
  try {
    await cleanupLegacySource(paths);
  } catch (error) {
    failures.push(
      failedTarget(
        { name: 'universal', directory: legacyContentRoot(paths), delivery: 'copy' },
        error,
      ),
    );
  }
  migration.completed = failures.length === 0;
  return failures;
}

export async function syncLifecycleSkills(
  packageRoot: string,
  paths: SkillsLifecyclePaths,
  options: LifecycleSyncOptions = {},
): Promise<{
  targets: LifecycleTargetStatus[];
  failures: LifecycleTargetStatus[];
  rebind?: SkillAgent[];
}> {
  validateSyncOptions(options);
  const homeDir = options.homeDir ?? os.homedir();
  const manifest = await readManifest(packageRoot);
  // Validate the package before changing any installed state or legacy binding.
  await verifyContent(path.join(packageRoot, 'skills'), manifest);
  await mkdir(paths.stateDir, { recursive: true });
  return withExclusiveDataLock(
    path.join(paths.stateDir, 'skills-sync.lock'),
    { command: 'skills.sync', cliVersion: manifest.cliVersion },
    async () => {
      const state = await prepareMigration(await readState(paths), paths, homeDir);
      applySyncOptions(state, options, homeDir);
      const agents = selected(state);
      const targets: LifecycleTargetStatus[] = [];
      if (agents.length > 0) await publishContent(packageRoot, paths, manifest);
      for (const agent of agents)
        targets.push(...(await syncBoundAgent(agent, state, paths, homeDir, manifest)));
      const failures = targets.filter((target) => target.status !== 'ready');
      if (failures.length === 0) failures.push(...(await finishMigration(state, paths, homeDir)));
      let rebind: SkillAgent[] | undefined;
      if (state.migration?.completed === true && !state.migration.notified) {
        rebind = state.migration.rebind;
        if (options.acknowledgeMigration !== false) state.migration.notified = true;
      }
      await writeState(paths, state);
      return { targets, failures, ...(rebind === undefined ? {} : { rebind }) };
    },
  );
}
function directoryHasOtherBinding(
  state: LifecycleState,
  agents: SkillAgent[],
  directory: string,
  homeDir: string,
): boolean {
  return Object.entries(state.targets).some(
    ([other, target]) =>
      !agents.includes(other as SkillAgent) &&
      !state.excluded.includes(other as SkillAgent) &&
      installations(target!, targetDirectory(state, other as SkillAgent, homeDir)).some(
        (entry) => path.relative(entry.directory, directory) === '',
      ),
  );
}
async function removeBoundAgent(
  state: LifecycleState,
  agent: SkillAgent,
  agents: SkillAgent[],
  paths: SkillsLifecyclePaths,
  homeDir: string,
): Promise<LifecycleTargetStatus[]> {
  const record = state.targets[agent];
  const retained: InstalledTarget[] = [];
  const failures: LifecycleTargetStatus[] = [];
  const entries =
    record === undefined ? [] : installations(record, targetDirectory(state, agent, homeDir));
  for (const entry of entries) {
    try {
      if (!directoryHasOtherBinding(state, agents, entry.directory, homeDir))
        await removeOwnedInstallation(
          entry,
          contentRoot(paths),
          targetTrustedRoot(agent, entry.directory, homeDir, record?.directory),
        );
    } catch (error) {
      retained.push(entry);
      failures.push(
        failedTarget({ name: agent, directory: entry.directory, delivery: entry.delivery }, error),
      );
    }
  }
  if (retained.length > 0) state.targets[agent] = { ...record!, installations: retained };
  else {
    state.excluded = unique([...state.excluded, agent]);
    state.explicit = state.explicit.filter((item) => item !== agent);
    if (state.migration !== undefined)
      state.migration.rebind = state.migration.rebind.filter((item) => item !== agent);
    delete state.targets[agent];
  }
  return failures;
}
export async function removeLifecycleSkills(
  packageRoot: string,
  paths: SkillsLifecyclePaths,
  options: LifecycleRemoveOptions = {},
): Promise<{ removed: SkillAgent[]; failures: LifecycleTargetStatus[] }> {
  const manifest = await readManifest(packageRoot);
  const homeDir = options.homeDir ?? os.homedir();
  assertAgentList(options.agents ?? []);
  await mkdir(paths.stateDir, { recursive: true });
  return withExclusiveDataLock(
    path.join(paths.stateDir, 'skills-sync.lock'),
    { command: 'skills.remove', cliVersion: manifest.cliVersion },
    async () => {
      const state = await prepareMigration(await readState(paths), paths, homeDir);
      const agents =
        options.agents ??
        unique([...selected(state), ...(Object.keys(state.targets) as SkillAgent[])]);
      const failures: LifecycleTargetStatus[] = [];
      const removed: SkillAgent[] = [];
      for (const agent of agents) {
        const result = await removeBoundAgent(state, agent, agents, paths, homeDir);
        failures.push(...result);
        if (result.length === 0) removed.push(agent);
      }
      if (options.agents === undefined) {
        state.mode = 'disabled';
      }
      failures.push(...(await finishMigration(state, paths, homeDir, options.agents)));
      await writeState(paths, state);
      return {
        removed: removed.filter((agent) => !failures.some((failure) => failure.name === agent)),
        failures,
      };
    },
  );
}

function migrationStatus(migration: Migration): NonNullable<LifecycleStatus['migration']> {
  return {
    completed: migration.completed,
    pending: migration.pending.length,
    rebind: migration.rebind,
    notice: migration.completed
      ? 'Old Skills migrated. Default links: ~/.agents/skills and ~/.workbuddy/skills. Bind other Agents with hithink-finance skills sync --agent <name>.'
      : 'Legacy Skill cleanup needs attention. Preserve modified files, resolve the pending targets, then run hithink-finance skills sync --repair.',
    pendingTargets: migration.pending.map(({ name, directory }) => ({ name, directory })),
  };
}
function legacyLifecycleStatus(
  previous: LegacyState,
  homeDir: string,
  content: string,
  available: boolean,
  manifest: ManagedSkillManifest,
): LifecycleStatus {
  return {
    targetsVerified: false,
    targetStatus: 'attention-required',
    strategy: {
      mode: previous.mode === 'disabled' ? 'disabled' : 'default',
      explicit: [],
      excluded: previous.excluded,
    },
    content: { directory: content, available, cliVersion: manifest.cliVersion },
    targets: [],
    migration: {
      completed: false,
      pending: Object.keys(previous.targets).length,
      rebind: previous.explicit,
      notice:
        'Run hithink-finance skills sync --repair to migrate the old Skills and then bind your Agent.',
      pendingTargets: Object.entries(previous.targets).map(([name, target]) => ({
        name: name as SkillAgent,
        directory: target!.directory ?? defaultSkillsRoot(name as SkillAgent, homeDir),
      })),
    },
  };
}
async function boundTargetStatus(
  state: LifecycleState,
  name: SkillAgent,
  homeDir: string,
  content: string,
  manifest: ManagedSkillManifest,
): Promise<LifecycleTargetStatus[]> {
  const record = state.targets[name];
  const directory = targetDirectory(state, name, homeDir);
  if (state.excluded.includes(name))
    return [{ name, directory, delivery: 'link', status: 'removed' }];
  const entries = record === undefined ? [] : installations(record, directory);
  if (entries.length === 0)
    return [
      {
        name,
        directory,
        delivery: 'link',
        status: 'waiting',
        detail: 'Run hithink-finance skills sync.',
      },
    ];
  const targets: LifecycleTargetStatus[] = [];
  for (const entry of entries) {
    try {
      await assertTargetPathNotLinked(
        entry.directory,
        targetTrustedRoot(name, entry.directory, homeDir, record?.directory),
      );
      await verifyTarget(entry.directory, content, manifest);
      targets.push({ name, directory: entry.directory, delivery: 'link', status: 'ready' });
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error);
      targets.push({
        name,
        directory: entry.directory,
        delivery: 'link',
        status: (error as NodeJS.ErrnoException).code === 'ENOENT' ? 'missing' : 'conflict',
        detail,
      });
    }
  }
  return targets;
}
export async function readSkillsLifecycleStatus(
  packageRoot: string,
  paths: SkillsLifecyclePaths,
  homeDir = os.homedir(),
): Promise<LifecycleStatus> {
  const previous = await readState(paths);
  const manifest = await readManifest(packageRoot);
  const content = contentRoot(paths);
  const available = await directoryExists(content);
  if (previous.version === 1)
    return legacyLifecycleStatus(previous, homeDir, content, available, manifest);
  const state = previous;
  const targets: LifecycleTargetStatus[] = [];
  for (const name of unique([
    ...selected(state),
    ...(Object.keys(state.targets) as SkillAgent[]),
    ...state.excluded,
  ]))
    targets.push(...(await boundTargetStatus(state, name, homeDir, content, manifest)));
  const active = targets.filter((target) => target.status !== 'removed');
  const targetsVerified =
    active.length > 0 &&
    active.every((target) => target.status === 'ready') &&
    state.migration?.completed !== false;
  let targetStatus: LifecycleStatus['targetStatus'] = 'not-verified';
  if (active.length > 0) targetStatus = targetsVerified ? 'ready' : 'attention-required';
  return {
    targetsVerified,
    targetStatus,
    strategy: { mode: state.mode, explicit: state.explicit, excluded: state.excluded },
    content: { directory: content, available, cliVersion: manifest.cliVersion },
    targets,
    ...(state.migration === undefined ? {} : { migration: migrationStatus(state.migration) }),
  };
}
