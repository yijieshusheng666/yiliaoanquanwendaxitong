import assert from 'node:assert/strict'
import test from 'node:test'
import { textLines } from '../src/components/document/textLines.ts'
import { revealHighlights } from '../src/utils/revealHighlights.ts'

test('TXT 原文按 Python 码点和换行规则定位，保留前后文', () => {
  const lines = textLines('𠮷\r\n甲\r乙\u2028前𠀀文\n后尾\n', 8, 12)
  assert.equal(lines.length, 5)
  assert.deepEqual(lines.filter(line => line.active), [
    { no: 4, before: '前', mark: '𠀀文', after: '', active: true },
    { no: 5, before: '', mark: '后', after: '尾', active: true },
  ])
})

test('范围为空、越界或不可用时不标记相邻文本', () => {
  for (const [from, to] of [[null, null], [0, 0], [1, 0], [-1, 1], [0, 3]]) {
    const [line] = textLines('𠮷字', from, to)
    assert.equal(line.active, false)
    assert.equal(line.before, '𠮷字')
  }
})

function reader(...rects) {
  return {
    clientWidth: 300, clientHeight: 400, scrollLeft: 0, scrollTop: 100,
    getBoundingClientRect: () => ({ left: 800, top: 150 }),
    querySelectorAll: () => rects.map(rect => ({
      getClientRects: () => [rect],
      getBoundingClientRect: () => rect,
    })),
  }
}

test('放大后引用比阅读区更宽、更高，仍可看到第一行的开头', () => {
  const area = reader(
    { left: 870, right: 1400, top: 800, bottom: 820 },
    { left: 840, right: 1350, top: 1280, bottom: 1300 },
  )
  revealHighlights(area, '.pdf-highlight')
  assert.equal(area.scrollLeft, 70 - 12)
  assert.equal(area.scrollTop, 100 + 650 - 12)
})

test('第一行可见但末行被截时滚动到整段可见，已经可见则不移动', () => {
  const area = reader(
    { left: 820, right: 1040, top: 540, bottom: 550 },
    { left: 820, right: 1040, top: 560, bottom: 580 },
  )
  revealHighlights(area, '.txt-mark')
  assert.ok(area.scrollTop >= 130 && area.scrollTop <= 490)
  const visible = reader({ left: 820, right: 1040, top: 300, bottom: 440 })
  revealHighlights(visible, '.txt-mark')
  assert.equal(visible.scrollTop, 100)
  assert.equal(visible.scrollLeft, 0)
})
