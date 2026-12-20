import { expect, test } from 'vitest';
import { buildResultContracts, shiftHeadings } from '../../scripts/skill-result-contracts.mjs';

const entries = [
  { id: 'GET /first', output: 'docs/api/example.md', section_anchor: 'first' },
  { id: 'GET /second', output: 'docs/api/example.md', section_anchor: 'second' },
];
const capabilities = entries.map((entry, index) => ({
  id: 'sample.' + index,
  method: 'GET',
  endpoint: entry.id.slice(4),
}));
const source = `# Example

[业务导航](README.md)
- [First](#first)：\`GET /first\`
- 数值单位为元，缺值为 null。

<a id="first"></a>
## First

保留原始顺序。

### 请求参数

| 参数 | 类型 |
| --- | --- |
| limit | integer |

窗口最长一年。

### 请求示例

\`\`\`bash
curl https://example.com
# a shell comment
\`\`\`

### 响应示例

\`\`\`json
{"code":0,"message":"success","data":{"item":[{"amount":null}]}}
\`\`\`

### 返回字段

同 [Second](#second--响应字段)；继续读 [Second](#second)。

<a id="second"></a>
## Second

### 响应示例

\`\`\`json
{"code":0,"data":{"item":[]}}
\`\`\`

<a id="second--响应字段"></a>
### 响应字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| amount | number | 金额，元；null 表示未披露，零保持为零。 |
`;
function build(text = source, pages = entries, commands = capabilities) {
  return buildResultContracts(
    pages,
    commands,
    new Map([['docs/api/example.md', text]]),
    (capability: { id: string }) => capability.id + '.md',
  );
}

test('embeds shared fields, module semantics and CLI business data without HTTP requests', () => {
  const result = build().get('sample.0')!;
  expect(result).toContain('金额，元；null 表示未披露，零保持为零。');
  expect(result).toContain('数值单位为元，缺值为 null。');
  expect(result).toContain('保留原始顺序。');
  expect(result).toContain('窗口最长一年。');
  expect(result).toContain('[Second](sample.1.md)');
  const json = result.match(/```json\n([\s\S]*?)\n```/u)![1]!;
  expect(JSON.parse(json)).toEqual({ item: [{ amount: null }] });
  expect(result).not.toMatch(/curl|\| limit|业务导航|GET \/|code.*0/u);
  expect(shiftHeadings('## Heading\n```bash\n# comment\n```', 1)).toBe(
    '### Heading\n```bash\n# comment\n```',
  );
});

test('keeps single-page result headings and unwraps all response examples', () => {
  const page = [{ ...entries[0]!, section_anchor: '' }];
  const result = build(source.slice(source.indexOf('<a id="second">')), page, [
    capabilities[0]!,
  ]).get('sample.0')!;
  expect(result).toContain('响应字段');
  expect(result).toContain('"item": []');
});

test.each([
  [
    'missing endpoint',
    source,
    [{ ...entries[0]!, id: 'GET /missing' }],
    /Missing result contract/u,
  ],
  [
    'missing anchor',
    source,
    [{ ...entries[0]!, section_anchor: 'missing' }],
    /Missing result contract anchor/u,
  ],
  [
    'incomplete result',
    source.replaceAll('返回字段', 'Other').replaceAll('响应字段', 'Other'),
    entries,
    /Incomplete result contract/u,
  ],
  ['invalid JSON', source.replace('"amount":null', '"amount":invalid'), entries, /JSON/u],
  [
    'missing shared fields',
    source.replace('id="second--响应字段"', 'id="gone"'),
    entries,
    /Missing shared result fields/u,
  ],
  [
    'unresolved dependency',
    source.replace('](#second)。', '](missing.md)。'),
    entries,
    /Unresolved result contract link/u,
  ],
  [
    'external contract',
    source.replace('](#second)。', '](https://example.com/contract)。'),
    entries,
    /External contract dependency/u,
  ],
])('fails generation on %s', (_name, text, pages, error) => {
  expect(() => build(text, pages, [capabilities[0]!])).toThrow(error);
});

test('rejects missing source files and accepts the two explicit dynamic contracts', () => {
  expect(() => buildResultContracts(entries, capabilities, new Map(), () => '')).toThrow(
    'Missing result contract file',
  );
  expect(buildResultContracts([], [{ id: 'fund.indicators-line' }], new Map(), () => '').size).toBe(
    0,
  );
});

test('adapts inherited single-record paths to batch groups without rewriting the batch example', () => {
  const text = source
    .replace(
      '- 数值单位为元，缺值为 null。',
      '- 数值单位为元，缺值为 null。data.timestamp 为结果时间。',
    )
    .replace('| amount | number |', '`data.item[]` 字段：\n\n| amount | number |');
  const commands = [{ ...capabilities[0]!, id: 'sample.0-batch' }, capabilities[1]!];
  const result = build(text, entries, commands).get('sample.0-batch')!;
  expect(result).toContain('data.item[].timestamp');
  expect(result).toContain('`data.item[].item[]`');
  expect(JSON.parse(result.match(/```json\n([\s\S]*?)\n```/u)![1]!)).toEqual({
    item: [{ amount: null }],
  });
});
