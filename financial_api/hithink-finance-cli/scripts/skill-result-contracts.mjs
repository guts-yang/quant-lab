import path from 'node:path';

// Contract headings inside examples are data, not Markdown structure.
export function shiftHeadings(text, offset) {
  let fenced = false;
  return text
    .split('\n')
    .map((line) => {
      if (line.startsWith('```')) fenced = !fenced;
      return !fenced ? line.replace(/^(#{1,5}) /u, '$1' + '#'.repeat(offset) + ' ') : line;
    })
    .join('\n');
}

function sections(text) {
  const output = [{ title: '', level: 0, body: [] }];
  let fenced = false;
  for (const line of text.split('\n')) {
    if (line.startsWith('```')) fenced = !fenced;
    const heading = !fenced && /^(#{1,6}) (.+)$/u.exec(line);
    if (heading) output.push({ title: heading[2], level: heading[1].length, body: [] });
    else output.at(-1).body.push(line);
  }
  return output;
}

function endpointSection(entry, entries, source) {
  if (!entry.section_anchor) return { prefix: '', body: source };
  const marker = '<a id="' + entry.section_anchor + '">';
  const start = source.indexOf(marker);
  if (start < 0) throw new Error('Missing result contract anchor: ' + entry.id);
  const boundaries = entries
    .filter((item) => item.output === entry.output && item.section_anchor)
    .map((item) => source.indexOf('<a id="' + item.section_anchor + '">'))
    .filter((index) => index >= 0);
  const end = Math.min(source.length, ...boundaries.filter((index) => index > start));
  return { prefix: source.slice(0, Math.min(...boundaries)), body: source.slice(start, end) };
}

function withoutRequestTables(text) {
  const output = [];
  let skipTable = false;
  for (const line of text.split('\n')) {
    if (/^\|\s*参数\s*\|/u.test(line)) skipTable = true;
    if (!line.startsWith('|')) skipTable = false;
    if (skipTable || line.startsWith('**共有请求参数**')) continue;
    // These describe the HTTP envelope. The CLI envelope is documented at the entrypoint.
    if (/^\|\s*`?(?:code|message|request_id)`?\s*\|/u.test(line)) continue;
    const clauses = line
      .split(/(?<=[；。])/u)
      .filter((clause) => !/ApiResponse|HTTP 状态码|统一响应信封/u.test(clause));
    output.push(clauses.join('').replace(/^-\s*$/u, ''));
  }
  return output.join('\n');
}

function cleanContract(text, prefix = false) {
  const parts = sections(text.replaceAll(/<a id="[^"]+"><\/a>/gu, ''));
  const output = [];
  let requestExampleLevel;
  for (const [index, part] of parts.entries()) {
    if (requestExampleLevel && part.level > requestExampleLevel) continue;
    requestExampleLevel = undefined;
    if (part.title === '请求示例') {
      requestExampleLevel = part.level;
      continue;
    }
    let body = withoutRequestTables(part.body.join('\n'))
      .replaceAll(/^\[业务导航\]\([^\n]+\)\s*$/gmu, '')
      .replaceAll(/^- \[[^\n]+\]\(#[^\n]+\)：`(?:GET|POST) [^\n]+`\s*$/gmu, '')
      .replaceAll(/```text\n(?:GET|POST) \/api\/[^`]+```/gu, '')
      .replaceAll(/```bash\n[\s\S]*?\n```/gu, '')
      .replaceAll(/通用[^。\n]*(?:参见|遵循)[^。\n]*(?:API|总览)[^。\n]*。?/gu, '')
      .replaceAll(/```json\n([\s\S]*?)\n```/gu, (_match, json) => {
        const parsed = JSON.parse(json);
        const data =
          Object.hasOwn(parsed, 'code') && Object.hasOwn(parsed, 'data') ? parsed.data : parsed;
        return '```json\n' + JSON.stringify(data, null, 2) + '\n```';
      });
    if (!body.trim()) continue;
    const title = part.title === '响应示例' ? '业务数据示例（CLI data）' : part.title;
    const isPageTitle = index === 1 && part.level <= 2;
    const header =
      !part.title || isPageTitle || part.title === '请求参数' ? '' : '### ' + title + '\n\n';
    if (prefix) body = body.replaceAll(/^三个接口入参契约[^\n]*\n?/gmu, '');
    output.push(header + body.trim());
  }
  return output.filter(Boolean).join('\n\n');
}

function fieldBlock(source, anchor) {
  const marker = '<a id="' + anchor + '">';
  const start = source.indexOf(marker);
  if (start < 0) throw new Error('Missing shared result fields: ' + anchor);
  const parts = sections(source.slice(start).replaceAll(/<a id="[^"]+"><\/a>/gu, ''));
  const first = parts.findIndex((part) => part.title);
  const level = parts[first].level;
  const end = parts.findIndex((part, index) => index > first && part.level <= level);
  return parts
    .slice(first, end < 0 ? parts.length : end)
    .map((part) => '### ' + part.title + '\n\n' + part.body.join('\n'))
    .join('\n\n');
}

function groupedRecordPaths(text, capability) {
  if (!capability.id.endsWith('-batch')) return text;
  return text
    .replaceAll(/data\.(timestamp|item(?:\[\])?)/gu, (_match, field) =>
      field === 'timestamp' ? 'data.item[].timestamp' : 'data.item[].item' + field.slice(4),
    )
    .replaceAll(
      '取响应中最大的 `period_end_ms`',
      '取该组记录中最大的 `period_end_ms`，合法空组为 `null`',
    );
}

export function buildResultContracts(entries, capabilities, sources, referenceLink) {
  const endpoints = new Map(entries.map((entry) => [entry.id, entry]));
  const routed = capabilities.flatMap((capability) => {
    const entry = endpoints.get(capability.method + ' ' + capability.endpoint);
    if (!entry) {
      if (!['fund.indicators-line', 'fund.indicators-table'].includes(capability.id))
        throw new Error('Missing result contract: ' + capability.id);
      return [];
    }
    return [{ entry, capability }];
  });
  const output = new Map();
  for (const { entry, capability } of routed) {
    const source = sources.get(entry.output);
    if (source === undefined) throw new Error('Missing result contract file: ' + entry.output);
    const selected = endpointSection(entry, entries, source);
    if (
      !/^#{2,3} (?:返回字段|响应字段)/mu.test(selected.body) ||
      !selected.body.includes('```json')
    )
      throw new Error('Incomplete result contract: ' + capability.id);
    const inherited = new Map();
    function localLinks(text, currentFile) {
      return text.replaceAll(/\[([^[\]\n]+)\]\(([^()\n]+)\)/gu, (_match, label, href) => {
        if (/^https?:/u.test(href)) throw new Error('External contract dependency: ' + href);
        const [file, rawAnchor = ''] = href.split('#');
        if (file.endsWith('README.md')) return label;
        const targetFile = file
          ? path.posix.normalize(path.posix.join(path.posix.dirname(currentFile), file))
          : currentFile;
        const anchor = decodeURIComponent(rawAnchor);
        if (/返回字段|响应字段|return-fields/u.test(anchor)) {
          const key = targetFile + '#' + anchor;
          if (!inherited.has(key)) {
            inherited.set(key, '');
            const shared = sources.get(targetFile);
            if (shared === undefined)
              throw new Error('Missing shared contract file: ' + targetFile);
            inherited.set(
              key,
              localLinks(
                groupedRecordPaths(cleanContract(fieldBlock(shared, anchor)), capability),
                targetFile,
              ),
            );
          }
          return label;
        }
        const target = routed
          .filter(
            (item) =>
              item.entry.output === targetFile &&
              (!anchor || anchor.startsWith(item.entry.section_anchor)),
          )
          .sort(
            (left, right) => right.entry.section_anchor.length - left.entry.section_anchor.length,
          )[0];
        if (!target)
          throw new Error('Unresolved result contract link: ' + currentFile + ': ' + href);
        return '[' + label + '](' + referenceLink(target.capability) + ')';
      });
    }
    const content = localLinks(
      [
        groupedRecordPaths(cleanContract(selected.prefix, true), capability),
        cleanContract(selected.body),
      ]
        .filter(Boolean)
        .join('\n\n'),
      entry.output,
    );
    output.set(capability.id, [content, ...inherited.values()].filter(Boolean).join('\n\n'));
  }
  return output;
}
