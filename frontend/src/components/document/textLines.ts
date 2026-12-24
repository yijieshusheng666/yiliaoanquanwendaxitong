// 后端 Python 偏移按 Unicode 码点计数，String.slice 使用 UTF-16 码元。
function toSliceRange(raw: string, start: number | null, end: number | null) {
  if (start == null || end == null || !Number.isInteger(start) || !Number.isInteger(end) ||
      start < 0 || end <= start || end > raw.length) return null
  let count = 0
  let from = 0
  let offset = 0
  for (const char of raw) {
    if (count === start) from = offset
    offset += char.length
    if (++count === end) return { from, to: offset }
  }
  return null
}

export function textLines(raw: string, start: number | null, end: number | null) {
  const range = toSliceRange(raw, start, end)
  // 与 str.splitlines() 一致，保留分隔符长度以按未经改写的原文切片。
  const parts = raw.split(/(\r\n|[\r\n\v\f\u001c-\u001e\u0085\u2028\u2029])/)
  const lines = []
  let offset = 0
  for (let i = 0; i < parts.length; i += 2) {
    const text = parts[i]
    if (!text && i === parts.length - 1) break
    const from = range ? Math.max(0, range.from - offset) : 0
    const to = range ? Math.min(text.length, range.to - offset) : 0
    const active = from < to
    lines.push({
      no: lines.length + 1,
      before: active ? text.slice(0, from) : text,
      mark: active ? text.slice(from, to) : '',
      after: active ? text.slice(to) : '',
      active,
    })
    offset += text.length + (parts[i + 1]?.length || 0)
  }
  return lines
}
