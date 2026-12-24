import { onBeforeUnmount, onMounted, watch, type Ref, type WatchSource } from 'vue'

/** 用阅读区内的实际位置定位，包含内边距、缩放和行内换行，不滚动外层聊天页。 */
export function revealHighlights(container: HTMLElement, selector: string) {
  const marks = container.querySelectorAll<HTMLElement>(selector)
  if (!marks.length) {
    container.scrollTop = container.scrollLeft = 0
    return
  }

  const viewport = container.getBoundingClientRect()
  const first = marks[0].getClientRects()[0]
  if (!first) return
  let left = first.left
  let right = first.right
  let top = first.top
  let bottom = first.bottom
  for (const mark of marks) {
    const box = mark.getBoundingClientRect()
    left = Math.min(left, box.left)
    right = Math.max(right, box.right)
    top = Math.min(top, box.top)
    bottom = Math.max(bottom, box.bottom)
  }
  const { clientWidth, clientHeight } = container

  // 整段放得下时保留上下文，放不下时优先露出引用开头。
  if (left < viewport.left || right > viewport.left + clientWidth) {
    const room = clientWidth - (right - left)
    const x = room < 0 ? first.left - 12 : left - Math.min(12, room / 2)
    container.scrollLeft += x - viewport.left
  }
  if (top < viewport.top || bottom > viewport.top + clientHeight) {
    const room = clientHeight - (bottom - top)
    const y = room < 0 ? first.top - 12 : top - Math.min(clientHeight / 3, room / 2)
    container.scrollTop += y - viewport.top
  }
}

export function useRevealHighlights(
  container: Ref<HTMLElement | undefined>,
  selector: string,
  sources: WatchSource[],
) {
  const reveal = () => {
    if (container.value) revealHighlights(container.value, selector)
  }
  let observer: ResizeObserver | undefined
  onMounted(() => {
    reveal()
    if (container.value && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(reveal)
      observer.observe(container.value)
    }
  })
  onBeforeUnmount(() => observer?.disconnect())
  watch(sources, reveal, { flush: 'post' })
}
