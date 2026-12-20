import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { runNpm } from './npm-runner.mjs';

const options = { stdio: 'inherit' };
runNpm(['run', 'verify'], options);

const scratch = mkdtempSync(join(tmpdir(), 'finance-release-preflight-'));
try {
  runNpm(['run', 'verify:release-package'], {
    ...options,
    env: { ...process.env, TMPDIR: scratch, TEMP: scratch, TMP: scratch },
  });
} finally {
  rmSync(scratch, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
}
