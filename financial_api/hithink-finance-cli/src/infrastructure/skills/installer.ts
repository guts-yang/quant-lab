/**
 * Deliver the bundled CLI Skill through the persistent link lifecycle.
 */
import { createPlatformPaths } from '../filesystem/platform-paths.js';
import {
  supportedSkillAgents,
  removeLifecycleSkills,
  syncLifecycleSkills,
  type LifecycleSyncOptions,
  type SkillAgent,
} from './lifecycle.js';

export async function syncSkills(
  packageRoot: string,
  signal?: AbortSignal,
  options: Omit<LifecycleSyncOptions, 'homeDir'> = {},
): Promise<{ code: number; targets: string[]; backupCount: number }> {
  if (signal?.aborted) return { code: 1, targets: [], backupCount: 0 };
  try {
    const lifecycle = await syncLifecycleSkills(packageRoot, createPlatformPaths(), {
      ...environmentSkillSelection(process.env),
      ...options,
      acknowledgeMigration: process.env.npm_lifecycle_event !== 'postinstall',
      ...(options.reactivate === undefined && process.env.HITHINK_FINANCE_SKILLS_INSTALL === '1'
        ? { reactivate: false }
        : {}),
    });
    for (const failure of lifecycle.failures)
      process.stderr.write(
        'hithink-finance: ' +
          failure.name +
          ' (' +
          failure.directory +
          '): ' +
          failure.detail +
          '\n',
      );
    if (lifecycle.rebind !== undefined)
      process.stderr.write(
        'hithink-finance: Skills migrated to one CLI Skill. Default links: ~/.agents/skills and ~/.workbuddy/skills. Bind other Agents again with `hithink-finance skills sync --agent <name>`.\n',
      );
    return {
      code: lifecycle.failures.length === 0 ? 0 : 1,
      targets: lifecycle.targets.map((target) => target.name),
      backupCount: 0,
    };
  } catch (error) {
    process.stderr.write(
      'hithink-finance: Skill synchronization failed: ' +
        (error instanceof Error ? error.message : String(error)) +
        '\n',
    );
    return { code: 1, targets: [], backupCount: 0 };
  }
}
export async function removeSkills(
  packageRoot: string,
  signal?: AbortSignal,
  agents?: SkillAgent[],
): Promise<{ code: number; targets: string[] }> {
  if (signal?.aborted) return { code: 1, targets: [] };
  try {
    const lifecycle = await removeLifecycleSkills(
      packageRoot,
      createPlatformPaths(),
      agents === undefined ? {} : { agents },
    );
    for (const failure of lifecycle.failures)
      process.stderr.write('hithink-finance: ' + failure.directory + ': ' + failure.detail + '\n');
    return { code: lifecycle.failures.length === 0 ? 0 : 1, targets: lifecycle.removed };
  } catch (error) {
    process.stderr.write(
      'hithink-finance: Skill removal failed: ' +
        (error instanceof Error ? error.message : String(error)) +
        '\n',
    );
    return { code: 1, targets: [] };
  }
}
export function environmentSkillSelection(
  env: NodeJS.ProcessEnv,
): Pick<LifecycleSyncOptions, 'agents'> {
  const raw = env.HITHINK_FINANCE_SKILLS_AGENTS;
  if (raw === undefined) return {};
  const values = raw.split(',').map((value) => value.trim());
  if (
    values.includes('') ||
    !values.every((value) => (supportedSkillAgents as readonly string[]).includes(value))
  )
    throw new Error(
      'HITHINK_FINANCE_SKILLS_AGENTS must contain named Agent targets: ' +
        supportedSkillAgents.join(', '),
    );
  return { agents: [...new Set(values)] as SkillAgent[] };
}
