import { randomUUID } from 'node:crypto';
import { expect, test, vi } from 'vitest';
import { convertLegacyDocument } from '../../src/infrastructure/credentials/legacy-document.js';
import type { CredentialStore } from '../../src/infrastructure/credentials/keyring.js';

test('normalizes loose legacy metadata to its persisted JSON representation', async () => {
  const keyring: CredentialStore = {
    get: vi.fn(async () => undefined),
    set: vi.fn(async () => undefined),
    delete: vi.fn(async () => false),
    listAccounts: vi.fn(async () => []),
  };
  const input = {
    schema_version: 1,
    environment: 'test',
    backend: 'file',
    key_id: randomUUID(),
    credentials: {
      'api-key': { session_id: randomUUID(), secret: { api_key: randomUUID() } },
    },
    extension: { at: new Date('2026-01-01T00:00:00Z'), omitted: undefined },
  };
  const result = await convertLegacyDocument(input, keyring);
  expect(result).toMatchObject({
    schema_version: 2,
    backend: 'file',
    extension: { at: '2026-01-01T00:00:00.000Z' },
  });
  expect(result).not.toHaveProperty('extension.omitted');
  expect(result).not.toHaveProperty('key_id');
  expect(input.extension.at).toBeInstanceOf(Date);
  expect(keyring.get).not.toHaveBeenCalled();
});
