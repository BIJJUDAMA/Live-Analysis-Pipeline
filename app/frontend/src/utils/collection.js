export function dedupeByKey(items, key) {
  const seen = new Set();
  const output = [];
  for (const item of items) {
    const value = item?.[key];
    if (!value || seen.has(value)) continue;
    seen.add(value);
    output.push(item);
  }
  return output;
}

export function groupChunksBySpeaker(chunks, limit = 120) {
  const grouped = [];
  for (const chunk of chunks) {
    const prev = grouped[grouped.length - 1];
    if (prev && prev.speaker === chunk.speaker) {
      prev.text = `${prev.text} ${chunk.text}`;
    } else {
      grouped.push({ ...chunk });
    }
  }
  return grouped.slice(-limit);
}
