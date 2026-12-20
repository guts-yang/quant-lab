/**
 * 远程能力命令注册模块
 *
 * 负责将 {@link RemoteCapabilityDescriptor} 动态注册为 Commander.js 命令。
 * 核心职责：
 * 1. 将能力描述符中的 options 映射为 CLI 选项（通过 {@link addDescriptorOption}）
 * 2. 处理多源股票代码输入（--thscodes、--codes-file、--codes-stdin）
 * 3. 实现 market.history 命令的本地优先回退逻辑（local-first fallback）
 * 4. 非 market.history 命令直接走远程 Fuyao API 查询
 * 5. 根据 {@link chooseSource} 的 source-policy 路由请求到本地 DuckDB 或远程 API
 *
 * 注册时按照 command group 名称（market / financials / index / special / symbol）
 * 过滤能力列表后批量注册子命令。
 */

import { InvalidArgumentError, Option, type Command } from 'commander';
import type { CliContext } from '../cli/context.js';
import { localizeText } from '../cli/i18n.js';
import {
  stockAdjustment,
  stockBatchHistoryInput,
  stockHistoryInput,
  type RemoteCapabilityDescriptor,
} from '../contracts/remote-capabilities.js';
import { successEnvelope } from '../contracts/envelope.js';
import { CliError, throwIfCancelled } from '../contracts/errors.js';
import { executeRemoteQuery } from '../application/use-cases/remote-query.js';
import type { GlobalAuthProvider } from '../infrastructure/credentials/global-provider.js';
import { FuyaoClient } from '../infrastructure/fuyao/client.js';
import { renderResult } from '../output/renderer.js';
import { chooseSource, type DataSource } from '../application/source-policy.js';
import { openDatabase } from '../infrastructure/duckdb/connection.js';
import {
  completeLocalHistory,
  fillUnadjustedBatchHistory,
  readLocalHistory,
  type DailyHistoryRequest,
} from '../application/use-cases/market-history.js';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { readStdin } from '../infrastructure/filesystem/stdin.js';
import { writeDataFile, type DataFileFormat } from '../output/files.js';
import { dataRows } from '../output/records.js';
import { remoteOutputOptions } from '../contracts/output-options.js';

function missingLocalHistory(): CliError {
  return new CliError({
    code: 'DATA_INITIALIZATION_REQUIRED',
    category: 'local-data',
    message:
      'Local history does not cover the requested symbols, trading dates, and adjustment mode.',
    hint: 'Sync the local database or select remote. Local adjusted prices require verified adjustment coverage.',
    retryable: false,
    exitCode: 5,
  });
}

/**
 * 远程命令注册所需的依赖项集合
 *
 * 由 CLI 启动时组装，传递给各个命令组注册函数。
 */
export interface RemoteCommandDependencies {
  /** API Key 认证提供者，用于解析和获取有效的 API Key */
  authProvider: GlobalAuthProvider;
  /** Fuyao API 的基础 URL */
  baseUrl: string;
  /** 默认的本地 DuckDB 数据库文件路径 */
  defaultDbPath: string;
}

/**
 * 安全整数解析器，用于 Commander Option.argParser
 *
 * 将用户输入的字符串转换为安全整数，若无法转换则抛出 {@link InvalidArgumentError}。
 *
 * @param value - 用户输入的字符串值
 * @returns 解析后的安全整数
 * @throws {InvalidArgumentError} 如果值不是安全整数
 */
function integer(value: string): number {
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed)) throw new InvalidArgumentError('expected a safe integer');
  return parsed;
}

function number(value: string): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) throw new InvalidArgumentError('expected a finite number');
  return parsed;
}

function boolean(value: string): boolean {
  if (value === 'true') return true;
  if (value === 'false') return false;
  throw new InvalidArgumentError('expected true or false');
}

/**
 * 将单个能力描述符的 option 注册到 Commander 命令上
 *
 * 根据 {@link RemoteCapabilityDescriptor} 中定义的 option 类型：
 * - `integer` 类型绑定 {@link integer} 解析器
 * - `--thscodes` 选项支持逗号拼接多次传入的值
 * - 有预设选项时添加 `.choices()` 约束
 * - 有默认值时设置 `.default()`
 * - 必填选项标记为 `.makeOptionMandatory()`
 *
 * @param command - 目标 Commander 命令实例
 * @param descriptor - 能力描述符中的单个 option 定义
 */
function addDescriptorOption(
  command: Command,
  descriptor: RemoteCapabilityDescriptor['options'][number],
  context: CliContext,
): void {
  const option = new Option(
    descriptor.flags,
    localizeText(context.language, descriptor.description),
  );
  if (descriptor.type === 'integer') option.argParser(integer);
  if (descriptor.type === 'number') option.argParser(number);
  if (descriptor.type === 'boolean' && descriptor.flags.includes('<')) option.argParser(boolean);
  // --thscodes 支持多次传入并自动逗号拼接
  if (descriptor.flags.startsWith('--thscodes '))
    option.argParser((value: string, previous: string | undefined) =>
      previous === undefined ? value : `${previous},${value}`,
    );
  if (descriptor.choices !== undefined) option.choices([...descriptor.choices]);
  if (descriptor.defaultValue !== undefined) option.default(descriptor.defaultValue);
  if (descriptor.required === true) option.makeOptionMandatory();
  command.addOption(option);
}

/**
 * 合并多个来源的股票代码并去重
 *
 * 支持三种输入来源：
 * 1. `--thscodes` CLI 选项（直接传入的代码，可能含逗号分隔）
 * 2. `--codes-file` 文件中的代码（文件内容，可能含换行或逗号分隔）
 * 3. `--codes-stdin` 标准输入中的代码
 *
 * 所有来源的代码会按空白字符和逗号分割、去除首尾空格、过滤空值后，
 * 去重并重新用逗号拼接为单个字符串。
 *
 * @param inputs - 多个来源的原始代码字符串，可能为 undefined
 * @returns 去重后逗号拼接的代码字符串，如果所有输入都为空则返回 undefined
 */
function normalizedCodes(...inputs: Array<string | undefined>): string | undefined {
  const codes = inputs
    .flatMap((input) => input?.split(/[\s,]+/u) ?? [])
    .map((code) => code.trim())
    .filter(Boolean);
  return codes.length === 0 ? undefined : [...new Set(codes)].join(',');
}

/**
 * Merge code inputs without normalizing them so capability-specific schemas can
 * enforce raw-token limits and reject empty tokens before deduplication.
 */
function rawCodes(...inputs: Array<string | undefined>): string | undefined {
  const supplied = inputs.filter((input): input is string => input !== undefined);
  if (supplied.length === 0) return undefined;
  return supplied.flatMap((input) => input.replace(/\r\n?/gu, '\n').split(/[,\n]/u)).join(',');
}

function codeFileTokens(input: string | undefined): string | undefined {
  return input
    ?.split(/\r?\n/u)
    .filter((line) => line.trim().length > 0)
    .join(',');
}

interface RemoteCommandOptions {
  thscodes?: string;
  codesFile?: string;
  codesStdin?: boolean;
  output?: string;
  fileFormat: DataFileFormat;
}

interface RemoteGlobals {
  profile?: string;
  apiKey?: string;
  apiKeyStdin?: boolean;
  source?: DataSource;
  db?: string;
}

interface RemoteResult {
  source: 'local' | 'mixed' | 'remote';
  data: unknown;
  requestId?: string;
}
type RemoteQuery = (input: Record<string, unknown>) => ReturnType<typeof executeRemoteQuery>;

async function availableHistory(
  filename: string,
  request: DailyHistoryRequest,
  requested: DataSource,
  signal: AbortSignal,
): Promise<Awaited<ReturnType<typeof readLocalHistory>>> {
  if (request.adjust !== 'none' && requested !== 'local') return undefined;
  try {
    const database = await openDatabase(filename, { readOnly: true });
    try {
      return await readLocalHistory(database.connection, request, signal);
    } finally {
      database.close();
    }
  } catch {
    throwIfCancelled(signal);
    return undefined;
  }
}

async function completeHistory(
  request: DailyHistoryRequest,
  local: NonNullable<Awaited<ReturnType<typeof readLocalHistory>>>,
  batchStock: boolean,
  requested: DataSource,
  input: Record<string, unknown>,
  queryRemote: RemoteQuery,
): Promise<RemoteResult | undefined> {
  const data = completeLocalHistory(request, local, batchStock);
  if (data) return { data, source: 'local' };
  if (requested === 'auto' && batchStock)
    return fillUnadjustedBatchHistory(request, local, (gap) =>
      queryRemote({ ...input, ...gap, thscodes: gap.thscodes.join(',') }),
    );
  return undefined;
}

function localQueryKind(capability: RemoteCapabilityDescriptor) {
  const [group, command] = capability.command;
  if (group === 'financials') return 'financials';
  if (group === 'index') return 'index';
  if (group === 'special') return 'special';
  if (command === 'calendar') return 'calendar';
  return 'snapshot';
}

async function localHistoryResult(
  capability: RemoteCapabilityDescriptor,
  input: Record<string, unknown>,
  requested: DataSource,
  filename: string,
  signal: AbortSignal,
  queryRemote: RemoteQuery,
): Promise<RemoteResult | undefined> {
  if (requested === 'remote') return undefined;
  const dailyStock = capability.id === 'market.history';
  const batchStock = capability.id === 'market.history-batch';
  if (!dailyStock && !(batchStock && input.interval === '1d')) {
    if (requested === 'local')
      chooseSource(
        { kind: localQueryKind(capability), requested },
        { exists: false, coversWindow: false },
      );
    return undefined;
  }
  const parsed = dailyStock ? stockHistoryInput.parse(input) : stockBatchHistoryInput.parse(input);
  const request: DailyHistoryRequest = {
    thscodes: 'thscode' in parsed ? [parsed.thscode] : parsed.thscodes.split(','),
    startMs: parsed.startMs,
    endMs: parsed.endMs,
    adjust: stockAdjustment.parse(parsed.adjust),
  };
  const local = await availableHistory(filename, request, requested, signal);
  let result: RemoteResult | undefined;
  if (local)
    result = await completeHistory(request, local, batchStock, requested, input, queryRemote);
  if (!result && requested === 'local') throw missingLocalHistory();
  return result;
}

function resultCount(data: unknown): number | undefined {
  if (Array.isArray(data)) return data.length;
  if (data !== null && typeof data === 'object' && 'item' in data && Array.isArray(data.item))
    return data.item.length;
  return undefined;
}

async function readCapabilityInput(
  leaf: Command,
  capability: RemoteCapabilityDescriptor,
  context: CliContext,
) {
  const raw = leaf.opts<RemoteCommandOptions>();
  if (leaf.getOptionValueSource('fileFormat') === 'cli' && raw.output === undefined)
    throw new CliError({
      code: 'CLI_BAD_ARGUMENT',
      category: 'validation',
      message: '--file-format requires --output.',
      hint: 'Pass --output <path> or omit --file-format.',
      retryable: false,
      exitCode: 2,
    });
  const stdinGlobals = leaf.optsWithGlobals<{ apiKeyStdin?: boolean }>();
  // 检查 stdin 用途冲突：--codes-stdin 和 --api-key-stdin 不能同时使用
  if (raw.codesStdin === true && stdinGlobals.apiKeyStdin === true)
    throw new CliError({
      code: 'CLI_CONFLICTING_ARGUMENTS',
      category: 'validation',
      message: '--codes-stdin and --api-key-stdin cannot be used together.',
      hint: 'Store the key with `auth login --api-key-stdin`, then pipe codes.',
      retryable: false,
      exitCode: 2,
    });
  // 检查代码输入方式冲突：文件输入和标准输入不能同时使用
  if (raw.codesFile !== undefined && raw.codesStdin === true)
    throw new CliError({
      code: 'CLI_CONFLICTING_ARGUMENTS',
      category: 'validation',
      message: '--codes-file and --codes-stdin cannot be used together.',
      hint: 'Choose one batch-code input method.',
      retryable: false,
      exitCode: 2,
    });
  // 读取文件中的代码
  const fileCodes =
    raw.codesFile === undefined
      ? undefined
      : await readFile(path.resolve(context.cwd ?? process.cwd(), raw.codesFile), 'utf8');
  // 读取标准输入的代码
  const stdinCodes =
    raw.codesStdin === true
      ? await readStdin(context.stdin ?? process.stdin, {
          signal: context.signal,
          maxBytes: 1024 * 1024,
        })
      : undefined;
  const schemaInput: Record<string, unknown> = { ...raw };
  delete schemaInput.codesFile;
  delete schemaInput.codesStdin;
  delete schemaInput.output;
  delete schemaInput.fileFormat;
  // 合并所有来源的股票代码并去重
  const combinedCodes =
    capability.id.endsWith('-batch') ||
    [
      'fund.nav-snapshot',
      'fund.returns',
      'fund.drawdowns',
      'valuation.snapshot',
      'special.anomaly-stock',
      'special.auction-opportunities',
    ].includes(capability.id)
      ? rawCodes(raw.thscodes, codeFileTokens(fileCodes), codeFileTokens(stdinCodes))
      : normalizedCodes(raw.thscodes, fileCodes, stdinCodes);
  if (combinedCodes !== undefined) schemaInput.thscodes = combinedCodes;
  const parsed = capability.inputSchema.safeParse(schemaInput);
  if (!parsed.success) {
    throw new CliError({
      code: 'CLI_BAD_ARGUMENT',
      category: 'validation',
      message: parsed.error.issues.map((issue) => issue.message).join('; '),
      hint: `Run \`hithink-finance ${capability.command.join(' ')} --help\` and correct the arguments.`,
      retryable: false,
      exitCode: 2,
    });
  }
  return { raw, parsed };
}

async function explicitKey(
  globals: RemoteGlobals,
  context: CliContext,
): Promise<string | undefined> {
  if (globals.apiKeyStdin !== true) return globals.apiKey;
  return (
    await readStdin(context.stdin ?? process.stdin, {
      signal: context.signal,
      maxBytes: 16 * 1024,
    })
  ).trim();
}

async function renderRemoteResult(
  capability: RemoteCapabilityDescriptor,
  input: Record<string, unknown>,
  raw: RemoteCommandOptions,
  result: RemoteResult,
  context: CliContext,
): Promise<void> {
  const dailyStock = capability.id === 'market.history';
  const batchStock = capability.id === 'market.history-batch';
  const count = resultCount(result.data);
  const meta = {
    source: result.source,
    ...(dailyStock || batchStock ? { adjust: stockAdjustment.parse(input.adjust) } : {}),
    requestId: result.requestId ?? context.requestId,
    ...(count === undefined ? {} : { count }),
  };
  const envelope = successEnvelope(capability.id, result.data, meta);
  if (raw.output !== undefined) {
    const outputPath = await writeDataFile(
      path.resolve(context.cwd ?? process.cwd(), raw.output),
      envelope,
      raw.fileFormat,
      context.signal,
    );
    await renderResult(
      successEnvelope(
        capability.id,
        {
          path: outputPath,
          format: raw.fileFormat,
          count: count ?? dataRows(result.data).length,
        },
        meta,
      ),
      context,
    );
    return;
  }
  await renderResult(envelope, context);
}

/**
 * 注册一个远程能力命令组
 *
 * 这是远程命令注册的核心入口。工作流程：
 *
 * 1. 创建 `program <groupName>` 命令组
 * 2. 遍历每个 {@link RemoteCapabilityDescriptor}，为其创建子命令（leaf command）
 * 3. 将描述符中的 options 通过 {@link addDescriptorOption} 映射为 CLI 选项
 * 4. 若能力支持多个股票代码，额外添加 `--codes-file` 和 `--codes-stdin` 选项
 * 5. 为每个子命令绑定 action 处理函数
 *
 * ### 多源股票代码输入处理
 * action 内部首先检查三种代码输入来源的冲突：
 * - `--codes-stdin` 与 `--api-key-stdin` 不能同时使用（stdin 只能用于一种用途）
 * - `--codes-file` 与 `--codes-stdin` 不能同时使用
 * 然后通过 {@link normalizedCodes} 合并所有代码来源。
 *
 * ### market.history 本地优先回退逻辑
 * 对于 `market.history` 命令，action 中实现特殊的 local-first 流程：
 * 1. 检查本地 DuckDB 是否存在
 * 2. 若存在，查询数据库中已有数据的时间覆盖范围
 * 3. 如果本地数据完全覆盖用户请求的时间窗口，直接从本地查询并返回
 * 4. 如果本地数据不完整，则回退到远程 Fuyao API
 * 5. 如果本地数据库不存在，记入 source-policy 但不影响路由（由 chooseSource 决定）
 *
 * ### 其他命令的 source 路由决策树
 * 对于非 market.history 命令：
 * - 如果用户显式指定 `--source=local`，调用 {@link chooseSource} 进行本地健康检查
 *   - 根据 capability.command[0] 推断 kind（financials / index / special / calendar / snapshot）
 *   - 如果本地不可用，chooseSource 会抛出 CliError
 * - 默认 `auto` 或显式 `remote` 则直接走 Fuyao API 远程查询
 *
 * ### 远程查询流程
 * 通过 {@link dependencies.authProvider} 解析 API Key 后，
 * 使用 {@link FuyaoClient} 调用 {@link executeRemoteQuery} 执行查询，
 * 最后通过 {@link renderResult} 渲染结果。
 *
 * @param program - Commander 根程序实例
 * @param groupName - 命令组名称（如 'market'、'financials'）
 * @param capabilities - 该组的能力描述符列表
 * @param context - CLI 上下文
 * @param dependencies - 远程命令所需依赖项
 */
export function registerRemoteCapabilityGroup(
  program: Command,
  groupName: string,
  capabilities: readonly RemoteCapabilityDescriptor[],
  context: CliContext,
  dependencies: RemoteCommandDependencies,
): void {
  const group = program
    .command(groupName)
    .description(localizeText(context.language, `${groupName} remote data commands`));
  for (const capability of capabilities) {
    const leaf = group
      .command(capability.command[1])
      .description(localizeText(context.language, capability.description));
    for (const option of capability.options) {
      // Alternative code sources are merged before inputSchema validates the required list.
      const batchInput =
        option.flags.startsWith('--thscodes ') && capability.id !== 'valuation.snapshot';
      addDescriptorOption(leaf, batchInput ? { ...option, required: false } : option, context);
    }
    for (const option of remoteOutputOptions) addDescriptorOption(leaf, option, context);
    // 检查该能力是否接受多个股票代码作为输入
    const acceptsMultipleCodes = capability.options.some((option) =>
      option.flags.startsWith('--thscodes '),
    );
    if (acceptsMultipleCodes) {
      // 为支持批量代码的能力添加文件和标准输入两种额外输入方式
      leaf.option(
        '--codes-file <path>',
        localizeText(context.language, 'read thscodes from a comma/newline-delimited file'),
      );
      leaf.option('--codes-stdin', localizeText(context.language, 'read thscodes from stdin'));
    }
    leaf.action(async () => {
      const { raw, parsed } = await readCapabilityInput(leaf, capability, context);
      const globals = leaf.optsWithGlobals<RemoteGlobals>();
      const explicitApiKey = await explicitKey(globals, context);
      const requested = globals.source ?? 'auto';

      let remoteClient: FuyaoClient | undefined;
      async function queryRemote(input: Record<string, unknown>) {
        remoteClient ??= new FuyaoClient({
          baseUrl: dependencies.baseUrl,
          auth: await dependencies.authProvider.resolve(
            globals.profile ?? 'default',
            explicitApiKey,
          ),
          signal: context.signal,
        });
        return executeRemoteQuery(capability, input, remoteClient);
      }

      const historyResult = await localHistoryResult(
        capability,
        parsed.data,
        requested,
        globals.db ?? dependencies.defaultDbPath,
        context.signal,
        queryRemote,
      );
      const result = historyResult ?? {
        ...(await queryRemote(parsed.data)),
        source: 'remote' as const,
      };
      await renderRemoteResult(capability, parsed.data, raw, result, context);
    });
  }
}
