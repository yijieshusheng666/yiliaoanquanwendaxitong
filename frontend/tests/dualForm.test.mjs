import { test } from 'node:test'
import assert from 'node:assert/strict'
import { renderDualForm } from '../src/utils/dualForm.ts'

test('两种模式均保留短引言、章节与原始引用，禁忌标题不等于风险结论', () => {
  const answer = '需核对剂型。\n## 禁忌\n资料中未说明。\n## 用法\n请补充规格[1]。'
  for (const form of Object.values(renderDualForm(answer))) {
    assert.equal(form.risk_level, '')
    assert.equal(form.blocks[0].text, '需核对剂型。')
    const body = form.blocks.map(b => b.text).join('')
    assert.equal(body.split('资料中未说明').length, 2)
    assert.match(body, /请补充规格\[1\]/)
  }
})

test('显式结论优先，单标题不泄漏 Markdown，快速模式不重复禁忌', () => {
  const { lay } = renderDualForm('## 禁忌\n甲资料\n## 结论\n乙资料')
  assert.equal(lay.blocks[0].text, '乙资料')
  assert.equal(lay.blocks.filter(b => b.text.includes('甲资料')).length, 1)
  const single = renderDualForm('## 结论\n需核实[1]。')
  assert.equal(single.lay.blocks[0].text, '需核实[1]。')
  assert.equal(single.pro.blocks[0].text, '【结论】需核实[1]。')
})
