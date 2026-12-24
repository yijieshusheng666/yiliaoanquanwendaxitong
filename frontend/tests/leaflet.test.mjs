import { test } from 'node:test'
import assert from 'node:assert/strict'
import { findLeafletMatch, parseLeaflet } from '../src/utils/leaflet.ts'

test('说明书保留规格和相邻章节，兼容 PDF 断行及 TXT 同行标题', () => {
  const rows = parseLeaflet('说明书\n【规格】规格示例\r\n【注意事项】\n示例内\n容。\f【禁忌】其他内容')
  assert.deepEqual(rows.map(s => s.title), ['说明书信息', '规格', '注意事项', '禁忌'])
  assert.equal(findLeafletMatch(rows, '注意事项', '示例内容。'), 2)
  assert.equal(findLeafletMatch(rows, '禁忌', '示例内容。'), -1)
})

test('旧摘录与新版原文不一致时不标注命中，未分章正文仍可阅读', () => {
  const rows = parseLeaflet('部分文字')
  assert.equal(rows[0].text, '部分文字')
  assert.equal(findLeafletMatch(rows, '注意事项', '旧版内容'), -1)
  assert.deepEqual(parseLeaflet('  '), [])
})
