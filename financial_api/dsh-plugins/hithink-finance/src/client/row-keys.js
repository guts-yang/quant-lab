// @author panhaonan@myhexin.com
export function keyedRows(rows, identify = JSON.stringify) {
  const occurrences = new Map();
  return rows.map((row) => {
    const identity = identify(row);
    const occurrence = occurrences.get(identity) ?? 0;
    occurrences.set(identity, occurrence + 1);
    return { row, key: JSON.stringify([identity, occurrence]) };
  });
}
