/** Render an individual data cell; CSV can project object keys before encoding. */
export function cellText(value: unknown, project?: (object: object) => unknown): string {
  switch (typeof value) {
    case 'string':
      return value;
    case 'object':
      if (value === null) return 'null';
      return JSON.stringify(project ? project(value) : value);
    case 'undefined':
      return 'undefined';
    case 'boolean':
    case 'number':
    case 'bigint':
    case 'symbol':
    case 'function':
      return String(value);
  }
}
