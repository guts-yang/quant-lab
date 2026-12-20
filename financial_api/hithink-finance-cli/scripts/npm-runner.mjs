import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { realpathSync, statSync } from 'node:fs';
import path from 'node:path';

export function resolveNpmCli(execPath, npmExecPath) {
  if (npmExecPath) {
    assert(path.isAbsolute(npmExecPath), 'npm_execpath must be an absolute npm CLI path.');
    const entry = realpathSync(npmExecPath);
    assert(statSync(entry).isFile(), 'npm_execpath must point to the npm CLI file.');
    if (path.basename(entry) === 'npm-cli.js') return entry;
  }
  const bin = path.dirname(realpathSync(execPath));
  const candidates = [
    path.join(bin, 'node_modules', 'npm', 'bin', 'npm-cli.js'),
    path.resolve(bin, '..', 'lib', 'node_modules', 'npm', 'bin', 'npm-cli.js'),
    path.resolve(bin, '..', 'share', 'nodejs', 'npm', 'bin', 'npm-cli.js'),
  ];
  const selected = candidates.find((file) => statSync(file, { throwIfNoEntry: false })?.isFile());
  assert(selected, 'Cannot locate npm in this Node installation. Set an absolute npm_execpath.');
  return realpathSync(selected);
}

export function runNpm(args, options = {}) {
  const npmCli = resolveNpmCli(process.execPath, process.env.npm_execpath);
  return execFileSync(process.execPath, [npmCli, ...args], { ...options, shell: false });
}
